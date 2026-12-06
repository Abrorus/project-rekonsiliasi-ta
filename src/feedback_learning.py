"""
feedback_learning.py
====================
Mekanisme pembelajaran berkelanjutan (Active Learning / Feedback Loop) untuk Modul NLP Pool 2.

Sesuai arahan Pak Deptha & dosen pembimbing:
  - Setiap koreksi dari pengguna (BAIK yang semula confidence >= 0,72 / OTOMATIS maupun < 0,72 / PERLU_REVIEW_MANUAL)
    dicatat secara permanen ke tabel Supabase `nlp_feedback` (dengan fallback otomatis ke
    `data/feedback_koreksi.csv` jika berjalan offline / tanpa kredensial Supabase).
  - Saat latih_ulang_dengan_feedback() dijalankan:
      1. Koreksi manusia menimpa (override) label lama untuk pola teks yang sama pada dataset dasar
         agar model tidak bingung oleh label lama yang salah.
      2. Koreksi manusia diberi penguatan bobot (BOBOT_FEEDBACK) saat pelatihan ulang LinearSVC
         terkalibrasi sehingga hyperplane bergeser bukan hanya untuk teks persis sama, tetapi juga
         untuk transaksi SERUPA melalui fitur TF-IDF kata + karakter n-gram.
      3. Model final (models/model_coa_final.pkl) diperbarui agar prediksi berikutnya
         langsung menggunakan pengetahuan baru.

Pemakaian dari kode Python / FastAPI (Mario):
    from src.feedback_learning import catat_koreksi, latih_ulang_dengan_feedback
"""
from datetime import datetime
import logging
import warnings

import joblib
import pandas as pd

from kamus_istilah import normalisasi_teks
from kategori_keuangan import LABEL_COA, resolve_label_nlp
from latih_model_coa import DATA, MIN_PER_LABEL, MODELS, buat_model, muat_riil, muat_sintesis

warnings.filterwarnings("ignore", category=UserWarning)
logger = logging.getLogger(__name__)

TABLE_FEEDBACK = "nlp_feedback"
FILE_FEEDBACK = DATA / "feedback_koreksi.csv"
KOLOM_FEEDBACK = [
    "timestamp", "keterangan", "jenis", "teks_model",
    "label_lama", "label_baru", "confidence_lama", "status_lama",
]
BOBOT_FEEDBACK = 3  # penguatan sampel koreksi manusia agar segera mempengaruhi hyperplane SVM


def _get_supabase_client():
    """Ambil koneksi Supabase jika .env terkonfigurasi; kembalikan (None, None) jika offline."""
    try:
        try:
            from api.db import get_supabase, CLIENT_ID
        except ImportError:
            from src.api.db import get_supabase, CLIENT_ID
        return get_supabase(), CLIENT_ID
    except Exception:
        return None, None


def _buat_teks_model(keterangan, jenis):
    return f"arah{str(jenis).lower()} " + normalisasi_teks(str(keterangan))


def _muat_feedback_csv():
    if not FILE_FEEDBACK.exists():
        return pd.DataFrame(columns=KOLOM_FEEDBACK)
    df = pd.read_csv(FILE_FEEDBACK)
    for k in KOLOM_FEEDBACK:
        if k not in df.columns:
            df[k] = ""
    return df[KOLOM_FEEDBACK]


def muat_feedback(gunakan_supabase=True):
    """
    Memuat riwayat koreksi NLP.
    Prioritas 1: tabel Supabase `nlp_feedback` (persisten untuk deployment Azure/cloud).
    Prioritas 2: fallback ke file lokal `data/feedback_koreksi.csv` jika offline.
    """
    if gunakan_supabase:
        sb, client_id = _get_supabase_client()
        if sb is not None:
            try:
                res = (
                    sb.table(TABLE_FEEDBACK)
                    .select("*")
                    .eq("client_id", client_id)
                    .order("created_at")
                    .execute()
                )
                rows = res.data or []
                if not rows:
                    return pd.DataFrame(columns=KOLOM_FEEDBACK)
                normalized = []
                for r in rows:
                    normalized.append({
                        "timestamp": str(r.get("created_at") or ""),
                        "keterangan": str(r.get("keterangan") or ""),
                        "jenis": str(r.get("jenis") or "DB"),
                        "teks_model": str(r.get("teks_model") or ""),
                        "label_lama": str(r.get("label_lama") or ""),
                        "label_baru": str(r.get("label_baru") or ""),
                        "confidence_lama": float(r.get("confidence_lama") or 0.0),
                        "status_lama": str(r.get("status_lama") or ""),
                    })
                return pd.DataFrame(normalized, columns=KOLOM_FEEDBACK)
            except Exception as e:
                logger.warning(f"Baca {TABLE_FEEDBACK} dari Supabase gagal, fallback CSV: {e}")

    return _muat_feedback_csv()


def peta_memori_koreksi():
    """
    Mengembalikan dict {teks_model: label_baru} dari koreksi terbaru.
    Jika teks yang sama dikoreksi lebih dari sekali, koreksi PALING BARU yang berlaku.
    """
    fb = muat_feedback()
    if fb.empty:
        return {}
    return dict(zip(fb["teks_model"], fb["label_baru"]))


def catat_koreksi(daftar_koreksi):
    """
    daftar_koreksi: list of dict dengan minimal key: keterangan, jenis, label_baru.
    Opsional: label_lama, confidence_lama, status_lama.
    Menyimpan ke tabel Supabase `nlp_feedback` (dan mirror/fallback ke `data/feedback_koreksi.csv`).
    Mengembalikan jumlah baris baru yang dicatat.
    """
    if not daftar_koreksi:
        return 0
    baris_baru = []
    waktu = datetime.now().isoformat(timespec="seconds")
    for item in daftar_koreksi:
        lab = resolve_label_nlp(item["label_baru"])
        jenis = str(item.get("jenis", "DB")).strip().upper()
        ket = str(item.get("keterangan", "")).strip()
        baris_baru.append({
            "timestamp": waktu,
            "keterangan": ket,
            "jenis": jenis,
            "teks_model": _buat_teks_model(ket, jenis),
            "label_lama": str(item.get("label_lama", "")),
            "label_baru": lab,
            "confidence_lama": float(item.get("confidence_lama", 0.0) or 0.0),
            "status_lama": str(item.get("status_lama", "")),
        })

    # 1. Simpan permanen ke Supabase `nlp_feedback` (sumber utama production / Azure)
    tersimpan_sb = False
    sb, client_id = _get_supabase_client()
    if sb is not None:
        try:
            rows_sb = [
                {
                    "client_id": client_id,
                    "keterangan": b["keterangan"],
                    "jenis": b["jenis"],
                    "teks_model": b["teks_model"],
                    "label_lama": b["label_lama"],
                    "label_baru": b["label_baru"],
                    "confidence_lama": b["confidence_lama"],
                    "status_lama": b["status_lama"],
                }
                for b in baris_baru
            ]
            sb.table(TABLE_FEEDBACK).insert(rows_sb).execute()
            tersimpan_sb = True
        except Exception as e:
            logger.warning(f"Simpan {TABLE_FEEDBACK} ke Supabase gagal, fallback CSV: {e}")

    # 2. Mirror / fallback ke CSV lokal
    try:
        lama = _muat_feedback_csv()
        gab = pd.concat([lama, pd.DataFrame(baris_baru)], ignore_index=True)
        FILE_FEEDBACK.parent.mkdir(parents=True, exist_ok=True)
        gab.to_csv(FILE_FEEDBACK, index=False)
    except Exception as e:
        if not tersimpan_sb:
            raise
        logger.warning(f"Mirror CSV lokal dilewati (Supabase sudah tersimpan): {e}")

    return len(baris_baru)


def latih_ulang_dengan_feedback(mode="kata+huruf", simpan=True):
    """
    Melatih ulang model SVM terkalibrasi dengan menggabungkan:
      - Data riil dasar (data_riil_berlabel_coa.csv)
      - Data sintesis untuk kelas langka (< MIN_PER_LABEL)
      - Seluruh koreksi manusia dari Supabase `nlp_feedback` / fallback CSV (override + bobot)
    Mengembalikan model terlatih.
    """
    _, semua = muat_riil()
    sint = muat_sintesis()
    fb = muat_feedback()

    latih = semua[["keterangan", "jenis", "label", "teks_model"]].copy()
    if sint is not None:
        hitung = latih["label"].value_counts()
        langka = {lbl for lbl in set(sint["label"]) if hitung.get(lbl, 0) < MIN_PER_LABEL}
        if langka:
            tambahan = sint[sint["label"].isin(langka)][["keterangan", "jenis", "label", "teks_model"]]
            latih = pd.concat([latih, tambahan], ignore_index=True)

    if not fb.empty:
        # 1. Koreksi terbaru menimpa label lama pada teks_model yang sama
        terbaru = fb.drop_duplicates(subset=["teks_model"], keep="last")
        peta_override = dict(zip(terbaru["teks_model"], terbaru["label_baru"]))
        mask_override = latih["teks_model"].isin(peta_override)
        if mask_override.any():
            latih.loc[mask_override, "label"] = latih.loc[mask_override, "teks_model"].map(peta_override)

        # 2. Tambahkan baris koreksi manusia dengan bobot BOBOT_FEEDBACK agar menggeser hyperplane
        df_fb = terbaru[["keterangan", "jenis", "label_baru", "teks_model"]].rename(
            columns={"label_baru": "label"}
        )
        latih = pd.concat([latih] + [df_fb] * BOBOT_FEEDBACK, ignore_index=True)

    # Kalibrasi cv=3 butuh minimal 3 contoh per kelas
    total = latih["label"].value_counts()
    latih = latih[~latih["label"].isin(total[total < 3].index)].reset_index(drop=True)

    model = buat_model(mode, kalibrasi=True).fit(latih["teks_model"], latih["label"])
    if simpan:
        try:
            joblib.dump(
                {
                    "model": model,
                    "mode": mode,
                    "labels": list(model.classes_),
                    "jumlah_feedback": len(fb),
                    "updated_at": datetime.now().isoformat(timespec="seconds"),
                },
                MODELS / "model_coa_final.pkl",
            )
        except OSError as e:
            logger.warning(f"Simpan model .pkl lokal dilewati: {e}")
    return model
