"""
latih_model_coa.py
==================
LANGKAH 2 pipeline baru Pool 2: latih & uji klasifikasi sub-kategori (label CoA).

Input : data/data_riil_berlabel_coa.csv   (hasil siapkan_data_coa.py)
        data/dataset_sintesis_v1.csv      (opsional; hanya dipakai sebagai tambahan data LATIH)
Output: models/model_coa_final.pkl, data/hasil_eksperimen_coa.csv, data/hasil_cv_per_label.csv

Tiga eksperimen:
  A. 5-fold cross-validation pada seluruh data riil (BCA + Mandiri), dibandingkan dengan BASELINE
     "tebak label terbanyak berdasarkan arah CR/DB saja" -> seberapa besar kontribusi NLP?
  B. Uji lintas-bank: latih di satu bank, uji di bank lain (generalisasi ke format & kosakata baru),
     dengan dan tanpa data sintesis.
  C. Model final (SVM linear terkalibrasi -> ada skor confidence untuk threshold).

Cara jalan (dari folder src, venv aktif):
    python latih_model_coa.py
"""
import warnings
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import accuracy_score, classification_report, f1_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.svm import LinearSVC

from kamus_istilah import normalisasi_teks
from kategori_keuangan import LABEL_BELUM_PASTI, LABEL_COA, MAP_SINTESIS_KE_BARU

warnings.filterwarnings("ignore", category=UserWarning)

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"
MODELS = BASE / "models"
MODELS.mkdir(exist_ok=True)

MIN_PER_LABEL = 5       # label dengan data < 5 baris tidak dilatih (terlalu sedikit untuk dievaluasi)
RANDOM_STATE = 42
N_FOLD = 5


# ---------------------------------------------------------------------
# DATA
# ---------------------------------------------------------------------
def tambah_teks_model(df):
    """teks model = token arah (CR/DB) + teks keterangan yang sudah dinormalisasi."""
    df = df.copy()
    df["teks_model"] = "arah" + df["jenis"].str.lower() + " " + df["keterangan"].apply(normalisasi_teks)
    return df


def muat_riil():
    df = pd.read_csv(DATA / "data_riil_berlabel_coa.csv")
    n_awal = len(df)
    df = df[df["label"] != LABEL_BELUM_PASTI].copy()
    semua = tambah_teks_model(df).reset_index(drop=True)       # semua baris berlabel (utk model final)
    hitung = df["label"].value_counts()
    dibuang = hitung[hitung < MIN_PER_LABEL]
    df = df[~df["label"].isin(dibuang.index)].copy()
    print(f"Data riil: {n_awal} baris -> dipakai evaluasi {len(df)} baris "
          f"(dikeluarkan: {n_awal - len(df)} baris PERLU_REVIEW / label < {MIN_PER_LABEL} contoh)")
    if len(dibuang):
        print("   Label terlalu sedikit utk dievaluasi:", ", ".join(f"{k}({v})" for k, v in dibuang.items()))
    return tambah_teks_model(df).reset_index(drop=True), semua


def muat_sintesis_label_baru():
    """Contoh sintesis berpola mutasi bank Indonesia untuk 18 label granular baru Avolut (3 Des 2026)."""
    contoh = [
        # 1. Perpajakan (PPh & PPN)
        ("PPH21", "DB", "BYR PAJAK PPH 21 KARYAWAN MPN G3"),
        ("PPH21", "DB", "SETORAN PPH PASAL 21 MASA JANUARI DJP"),
        ("PPH21", "DB", "PEMBAYARAN PPH21 EMPLOYEE TAX PAYABLE"),
        ("PPH21", "DB", "TRSF PPH 21 GAJI KARYAWAN BULAN FEB"),
        ("PPH21", "DB", "MPN PAJAK PENGHASILAN PPH 21 KANTOR"),
        ("PPH21", "DB", "WITHHOLDING TAX ART 21 PPH 21"),

        ("PPH15", "DB", "BYR PAJAK PPH 15 PELAYARAN MPN G3"),
        ("PPH15", "DB", "SETORAN PPH PASAL 15 MASA MARET DJP"),
        ("PPH15", "DB", "PEMBAYARAN PPH15 WITHHOLDING TAX ART 15"),
        ("PPH15", "DB", "TRSF PPH 15 JASA PENGANGKUTAN"),
        ("PPH15", "DB", "MPN PAJAK PPH 15 PENERIMAAN NEGARA"),
        ("PPH15", "DB", "SETOR PPH PSL 15 FINAL PELAYARAN"),

        ("PPH23", "DB", "BYR PAJAK PPH 23 JASA VENDOR MPN G3"),
        ("PPH23", "DB", "SETORAN PPH PASAL 23 MASA APRIL DJP"),
        ("PPH23", "DB", "PEMBAYARAN PPH23 WITHHOLDING TAX ART 23"),
        ("PPH23", "DB", "TRSF PPH 23 POTONGAN JASA KONSULTAN"),
        ("PPH23", "DB", "MPN PAJAK PPH 23 ATAS JASA SEWA"),
        ("PPH23", "DB", "SETOR PPH PSL 23 JASA TEKNIK"),

        ("PPH26", "DB", "BYR PAJAK PPH 26 LUAR NEGERI MPN G3"),
        ("PPH26", "DB", "SETORAN PPH PASAL 26 MASA MEI DJP"),
        ("PPH26", "DB", "PEMBAYARAN PPH26 WITHHOLDING TAX ART 26"),
        ("PPH26", "DB", "TRSF PPH 26 JASA SUBKONTRAKTOR ASING"),
        ("PPH26", "DB", "MPN PAJAK PPH 26 ROYALTI LUAR NEGERI"),
        ("PPH26", "DB", "SETOR PPH PSL 26 WAJIB PAJAK LUAR NEGERI"),

        ("PPH4_2", "DB", "BYR PAJAK PPH 4(2) FINAL SEWA GEDUNG MPN"),
        ("PPH4_2", "DB", "SETORAN PPH PASAL 4 AYAT 2 FINAL DJP"),
        ("PPH4_2", "DB", "PEMBAYARAN PPH FINAL SEWA KANTOR"),
        ("PPH4_2", "DB", "TRSF PPH4_2 WITHHOLDING TAX ART 4(2)"),
        ("PPH4_2", "DB", "MPN PAJAK PPH 4 2 JASA KONSTRUKSI"),
        ("PPH4_2", "DB", "SETOR PPH FINAL 4(2) SEWA TANAH BANGUNAN"),

        ("PPH29", "DB", "BYR PAJAK PPH 29 KURANG BAYAR TAHUNAN MPN"),
        ("PPH29", "DB", "SETORAN PPH PASAL 29 SPT TAHUNAN BADAN"),
        ("PPH29", "DB", "PEMBAYARAN PPH29 WITHHOLDING TAX ART 29"),
        ("PPH29", "DB", "TRSF PPH 29 PAJAK BADAN KURANG BAYAR"),
        ("PPH29", "DB", "MPN PAJAK PPH 29 PENERIMAAN NEGARA"),
        ("PPH29", "DB", "SETOR PPH PSL 29 SPT TAHUNAN"),

        ("PPNM", "DB", "BYR PPN MASUKAN PEMBELIAN BARANG VENDOR"),
        ("PPNM", "DB", "PEMBAYARAN PPNM PREPAID TAX VAT IN LOCAL"),
        ("PPNM", "DB", "TRSF PPN IN FAKTUR PAJAK MASUKAN"),
        ("PPNM", "DB", "PPN MASUKAN ATAS INVOICE SUPPLIER"),
        ("PPNM", "DB", "PAJAK PPN M MASUKAN LOKAL"),
        ("PPNM", "DB", "BYR PPNM VAT IN PEMBELIAN MATERIAL"),

        ("PPNK", "DB", "BYR PPN KELUARAN MASA JANUARI MPN G3"),
        ("PPNK", "DB", "SETORAN PPNK TAX PAYABLE VAT OUT DJP"),
        ("PPNK", "DB", "PEMBAYARAN PPN OUT FAKTUR PAJAK KELUARAN"),
        ("PPNK", "DB", "TRSF PPN KELUARAN KURANG BAYAR BULANAN"),
        ("PPNK", "DB", "MPN PAJAK PPN K KELUARAN NEGARA"),
        ("PPNK", "DB", "SETOR PPNK VAT OUT PENJUALAN"),

        # 2. BPJS
        ("BPJSKES", "DB", "BYR BPJS KESEHATAN KARYAWAN BULAN JAN"),
        ("BPJSKES", "DB", "BPJS KS CTA JAN25 SANTOSA JAYA"),
        ("BPJSKES", "DB", "PEMBAYARAN BPJSKES IURAN KESEHATAN"),
        ("BPJSKES", "DB", "TRSF BPJS KES KANTOR SURABAYA"),
        ("BPJSKES", "DB", "VA BPJS KESEHATAN BADAN USAHA"),
        ("BPJSKES", "DB", "AUTODEBET BPJS KS KARYAWAN"),

        ("BPJSKET", "DB", "BYR BPJS KETENAGAKERJAAN KARYAWAN JAN"),
        ("BPJSKET", "DB", "BPJS TK JHT JKK JKM BULAN FEB"),
        ("BPJSKET", "DB", "PEMBAYARAN BPJSKET IURAN TENAGA KERJA"),
        ("BPJSKET", "DB", "TRSF BPJSTK JAMSOSTEK KARYAWAN"),
        ("BPJSKET", "DB", "PJSTK KANTOR PUSAT BULAN MARET"),
        ("BPJSKET", "DB", "VA BPJS KETENAGAKERJAAN BPU"),

        # 3. Biaya Bank & Materai
        ("ADM", "DB", "BIAYA ADM BULANAN REKENING GIRO"),
        ("ADM", "DB", "BIAYA ADMINISTRASI BANK MANDIRI"),
        ("ADM", "DB", "ADM BANK BULAN JANUARI"),
        ("ADM", "DB", "BANK ADMINISTRATION FEE MONTHLY"),
        ("ADM", "DB", "POTONGAN BIAYA ADM REKENING BCA"),
        ("ADM", "DB", "BIAYA ADM TRANSFER BULANAN"),

        ("MTR", "DB", "BIAYA MATERAI REKENING KORAN"),
        ("MTR", "DB", "BEA MATERAI ELEKTRONIK E-METERAI"),
        ("MTR", "DB", "STAMP DUTY FEE BANK"),
        ("MTR", "DB", "PEMBELIAN MATERAI 10000 DOKUMEN"),
        ("MTR", "DB", "BIAYA MTR SURAT KUASA BANK"),
        ("MTR", "DB", "POTONGAN BEA METERAI TRANSAKSI"),

        ("BUNGA", "CR", "BUNGA GIRO BULANAN BANK"),
        ("BUNGA", "CR", "JASA GIRO REKENING PERUSAHAAN"),
        ("BUNGA", "DB", "BIAYA BUNGA BANK PINJAMAN"),
        ("BUNGA", "DB", "BANK INTEREST EXPENSE MONTHLY"),
        ("BUNGA", "CR", "BUNGA DEPOSITO DAN GIRO"),
        ("BUNGA", "DB", "BEBAN BUNGA FASILITAS KREDIT BANK"),

        ("SALDO_MIN", "DB", "BIAYA SALDO MINIMUM REKENING"),
        ("SALDO_MIN", "DB", "DENDA SALDO MIN DIBAWAH KETENTUAN"),
        ("SALDO_MIN", "DB", "MINIMUM BALANCE FEE BANK"),
        ("SALDO_MIN", "DB", "POTONGAN BIAYA SALDO MINIMUM GIRO"),
        ("SALDO_MIN", "DB", "PENALTI SALDO MINIMUM BULANAN"),
        ("SALDO_MIN", "DB", "CHARGE MINIMUM BALANCE REKENING"),

        ("TOLAKAN", "DB", "BIAYA TOLAKAN KLIRING CEK GIRO"),
        ("TOLAKAN", "CR", "RETUR TOLAKAN KLIRING TRANSFER"),
        ("TOLAKAN", "DB", "TOLAKAN SKNBI REKENING TIDAK AKTIF"),
        ("TOLAKAN", "CR", "PENGEMBALIAN DANA TOLAKAN TRANSFER"),
        ("TOLAKAN", "DB", "REJECT KLIRING BIAYA TOLAK WARKAT"),
        ("TOLAKAN", "CR", "KOREKSI TOLAKAN BIFAST GAGAL"),

        # 4. Sewa & Cold Storage
        ("SEWA_CS", "DB", "BYR SEWA COLD STORAGE BULAN JANUARI"),
        ("SEWA_CS", "DB", "PEMBAYARAN SEWA CS GUDANG PENDINGIN"),
        ("SEWA_CS", "DB", "COLD STORAGE RENT MONTHLY INVOICE"),
        ("SEWA_CS", "DB", "TRSF SEWA RUANG COLD STORAGE SBY"),
        ("SEWA_CS", "DB", "TAGIHAN SEWA COLD STORAGE PERIODE FEB"),
        ("SEWA_CS", "DB", "BIAYA SEWA CS PENYIMPANAN BEKU"),

        ("COLD_STORAGE", "DB", "BIAYA OPERASIONAL COLD STORAGE"),
        ("COLD_STORAGE", "DB", "COLD STORAGE EXPENSE HANDLING BONGKAR"),
        ("COLD_STORAGE", "DB", "PEMBAYARAN BIAYA COLD STORAGE SUHU BEKU"),
        ("COLD_STORAGE", "DB", "TRSF COLD STORAGE LISTRIK DAN CHILLER"),
        ("COLD_STORAGE", "DB", "TAGIHAN COLD STORAGE EXPENSE HARIAN"),
        ("COLD_STORAGE", "DB", "BEBAN PENYIMPANAN COLD STORAGE"),

        ("JASA_SEWA", "DB", "BYR JASA SEWA KENDARAAN OPERASIONAL"),
        ("JASA_SEWA", "DB", "PEMBAYARAN GENERAL RENTAL SERVICE"),
        ("JASA_SEWA", "DB", "TRSF JASA SEWA ALAT BERAT FORKLIFT"),
        ("JASA_SEWA", "DB", "TAGIHAN JASA SEWA GENSET DAN PERALATAN"),
        ("JASA_SEWA", "DB", "INVOICE RENTAL SERVICE BULANAN"),
        ("JASA_SEWA", "DB", "BIAYA JASA SEWA CONTAINER DAN PALLET"),
    ]
    df = pd.DataFrame(contoh, columns=["label", "jenis", "keterangan"])
    df["bank"] = "sintesis_avolut"
    return tambah_teks_model(df[["keterangan", "jenis", "label", "bank"]]).reset_index(drop=True)


def muat_sintesis():
    bagian = [muat_sintesis_label_baru()]
    f = DATA / "dataset_sintesis_v1.csv"
    if f.exists():
        s = pd.read_csv(f)
        s["label"] = s["kategori"].map(MAP_SINTESIS_KE_BARU)
        s["jenis"] = s["jenis"].map({"cash_in": "CR", "cash_out": "DB"})
        s["bank"] = "sintesis"
        s = s.dropna(subset=["label", "jenis"])
        bagian.append(tambah_teks_model(s[["keterangan", "jenis", "label", "bank"]]).reset_index(drop=True))
    return pd.concat(bagian, ignore_index=True)


# ---------------------------------------------------------------------
# MODEL
# ---------------------------------------------------------------------
def buat_fitur(mode):
    kata = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)
    if mode == "kata":
        return kata
    # kata + potongan huruf: tahan terhadap singkatan/typo ("bpjstkfeb", "PJSTK", "lmbr")
    huruf = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True, min_df=2)
    return FeatureUnion([("kata", kata), ("huruf", huruf)])


def buat_model(mode, kalibrasi=False):
    svm = LinearSVC(C=1.0, class_weight="balanced", max_iter=5000, random_state=RANDOM_STATE)
    if kalibrasi:
        svm = CalibratedClassifierCV(svm, cv=3)
    return Pipeline([("fitur", buat_fitur(mode)), ("svm", svm)])


def skor(y_true, y_pred):
    """Macro-F1 dihitung hanya pada label yang benar-benar ada di data uji."""
    labels = sorted(set(y_true))
    return (accuracy_score(y_true, y_pred),
            f1_score(y_true, y_pred, average="macro", labels=labels, zero_division=0))


def baseline_arah(train, test):
    """Baseline: untuk tiap arah (CR/DB) tebak label yang paling sering di data latih."""
    mayoritas = train.groupby("jenis")["label"].agg(lambda x: x.value_counts().index[0])
    global_maj = train["label"].value_counts().index[0]
    return test["jenis"].map(mayoritas).fillna(global_maj).values


# ---------------------------------------------------------------------
# EKSPERIMEN
# ---------------------------------------------------------------------
def eksperimen_a(df, hasil):
    print("\n" + "=" * 72)
    print("A. 5-FOLD CROSS-VALIDATION (BCA + Mandiri digabung)")
    print("=" * 72)
    cv = StratifiedKFold(n_splits=N_FOLD, shuffle=True, random_state=RANDOM_STATE)

    base_pred = pd.Series(index=df.index, dtype=object)
    for tr, te in cv.split(df, df["label"]):
        base_pred.iloc[te] = baseline_arah(df.iloc[tr], df.iloc[te])
    a, f = skor(df["label"], base_pred)
    print(f"{'Baseline (arah CR/DB saja)':<34} acc={a:.3f}  macroF1={f:.3f}")
    hasil.append({"eksperimen": "A-CV", "metode": "baseline arah", "akurasi": a, "macro_f1": f})

    terbaik, pred_terbaik = None, None
    for mode in ["kata", "kata+huruf"]:
        model = buat_model(mode)
        pred = cross_val_predict(model, df["teks_model"], df["label"], cv=cv)
        a, f = skor(df["label"], pred)
        print(f"{'TF-IDF ' + mode + ' + SVM':<34} acc={a:.3f}  macroF1={f:.3f}")
        hasil.append({"eksperimen": "A-CV", "metode": f"TF-IDF {mode} + SVM", "akurasi": a, "macro_f1": f})
        if terbaik is None or f > terbaik[1]:
            terbaik, pred_terbaik = (mode, f), pred

    mode, _ = terbaik
    print(f"\nMode terbaik: {mode}")
    y = df["label"]
    print("\nPer bank (mode terbaik):")
    for bank, idx in df.groupby("bank").groups.items():
        a, f = skor(y.loc[idx], pred_terbaik[df.index.get_indexer(idx)])
        print(f"   {bank:<10} n={len(idx):<4} acc={a:.3f}  macroF1={f:.3f}")

    yakin = df["yakin"].values
    a, f = skor(y[yakin], pred_terbaik[yakin])
    print(f"\nHanya baris 'yakin' (aturan eksplisit)  n={int(yakin.sum())}: acc={a:.3f}  macroF1={f:.3f}")
    hasil.append({"eksperimen": "A-CV", "metode": "mode terbaik, baris yakin saja", "akurasi": a, "macro_f1": f})

    print("\nLaporan per label (mode terbaik):")
    laporan = classification_report(y, pred_terbaik, zero_division=0, output_dict=True)
    tabel = pd.DataFrame(laporan).T.loc[sorted(set(y))][["precision", "recall", "f1-score", "support"]]
    print(tabel.round(2).to_string())
    tabel.to_csv(DATA / "hasil_cv_per_label.csv")
    return mode


def eksperimen_b(df, sint, mode, hasil):
    print("\n" + "=" * 72)
    print("B. UJI LINTAS-BANK (latih di satu bank, uji di bank lain)")
    print("=" * 72)
    varian = [("tanpa sintesis", None)]
    if sint is not None:
        varian.append(("dengan sintesis", sint))
    for nama_v, tambahan in varian:
        for bank_latih, bank_uji in [("bca", "mandiri"), ("mandiri", "bca")]:
            train = df[df["bank"] == bank_latih]
            test = df[df["bank"] == bank_uji]
            if tambahan is not None:
                train = pd.concat([train, tambahan], ignore_index=True)
            bisa = test["label"].isin(set(train["label"]))
            test_ok = test[bisa]
            model = buat_model(mode).fit(train["teks_model"], train["label"])
            a, f = skor(test_ok["label"], model.predict(test_ok["teks_model"]))
            ab, fb = skor(test_ok["label"], baseline_arah(train, test_ok))
            print(f"{bank_latih:>8} -> {bank_uji:<8} [{nama_v:<15}] "
                  f"uji {len(test_ok)}/{len(test)} baris (labelnya dikenal model) | "
                  f"model: acc={a:.3f} F1={f:.3f} | baseline arah: acc={ab:.3f} F1={fb:.3f}")
            hasil.append({"eksperimen": "B-lintas-bank", "metode": f"{bank_latih}->{bank_uji} ({nama_v})",
                          "akurasi": a, "macro_f1": f})


def model_final(semua, sint, mode):
    print("\n" + "=" * 72)
    print("C. MODEL FINAL (data riil + sintesis HANYA untuk label langka, SVM terkalibrasi)")
    print("=" * 72)
    hitung = semua["label"].value_counts()
    latih = semua
    if sint is not None:
        # Sertakan label yang datanya < MIN_PER_LABEL DI DATA RIIL (termasuk yang masih 0 baris,
        # seperti 18 label granular baru konfirmasi Avolut 3 Des 2026)
        langka = {lbl for lbl in set(sint["label"]) if hitung.get(lbl, 0) < MIN_PER_LABEL}
        if langka:
            tambahan = sint[sint["label"].isin(langka)]
            latih = pd.concat([semua, tambahan], ignore_index=True)
            print(f"Sintesis ditambahkan untuk label langka/baru ({len(langka)} label): "
                  + ", ".join(f"{k}(+{(tambahan['label'] == k).sum()})" for k in sorted(langka) if (tambahan['label'] == k).any()))
    total = latih["label"].value_counts()
    tak_cukup = total[total < 3]            # kalibrasi probabilitas butuh >= 3 contoh per label
    if len(tak_cukup):
        print("Label TIDAK bisa dilatih (data < 3 baris, butuh sampel dari Avolut):",
              ", ".join(f"{k}({v})" for k, v in tak_cukup.items()))
    latih = latih[~latih["label"].isin(tak_cukup.index)]

    model = buat_model(mode, kalibrasi=True).fit(latih["teks_model"], latih["label"])
    joblib.dump({"model": model, "mode": mode, "labels": list(model.classes_)}, MODELS / "model_coa_final.pkl")
    print(f"Tersimpan: models/model_coa_final.pkl  ({len(model.classes_)} label)")

    contoh = [
        ("BPJS KS Jakarta Feb25", "DB"), ("payroll Bali 5Feb", "DB"), ("lembur toyib", "DB"),
        ("TRSF E-BANKING PANCA BERSAUDARA", "CR"), ("TRSF E-BANKING BAREKA LINTAS INDO", "DB"),
        ("BYR VIA E-BANKING PLN JATIM", "DB"), ("BIAYA ADM", "DB"), ("bbm megadc", "DB"),
        ("pulsa kantor jan", "DB"), ("beli kopi untuk tamu", "DB"),
    ]
    X = pd.Series([f"arah{j.lower()} " + normalisasi_teks(t) for t, j in contoh])
    proba = model.predict_proba(X)
    print("\nContoh prediksi (label | confidence):")
    for (teks, jenis), p in zip(contoh, proba):
        i = p.argmax()
        print(f"   [{jenis}] {teks:<36} -> {model.classes_[i]:<20} {p[i]:.2f}   ({LABEL_COA[model.classes_[i]]['nama']})")


def main():
    riil, riil_semua = muat_riil()
    sint = muat_sintesis()
    hasil = []
    mode = eksperimen_a(riil, hasil)
    eksperimen_b(riil, sint, mode, hasil)
    model_final(riil_semua, sint, mode)
    pd.DataFrame(hasil).to_csv(DATA / "hasil_eksperimen_coa.csv", index=False)
    print("\nRingkasan eksperimen tersimpan: data/hasil_eksperimen_coa.csv")
    print("CATATAN: label = 'label perak' (aturan otomatis), belum divalidasi staf keuangan.")


if __name__ == "__main__":
    main()