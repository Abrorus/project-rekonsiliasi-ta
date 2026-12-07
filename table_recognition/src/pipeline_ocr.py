"""Pipeline tunggal: semua PDF (digital maupun scan) dirender jadi gambar -> OCR -> parsing -> koreksi saldo.

Keluaran `process_pdf_ocr` (format results.json):
  transaksi_ocr_murni : hasil OCR + parsing tanpa koreksi saldo (angka A)
  transaksi           : hasil setelah koreksi saldo (angka B)
  koreksi             : koreksi yang diterapkan (indeks, jenis, dari, ke, pasti)
  sel_mentah          : teks mentah per sel (untuk CER level-1)
"""
import os
import re

from src.balance import koreksi_dp, total_cocok, total_footer_terpercaya, validasi_ringkasan
from src.ocr_engine import baca_halaman, kenali_bank_kata, kata, teks_halaman
from src.ocr_meta import ambil_meta
from src.scan_parse import bersihkan_keterangan, parse_jam, parse_nominal, parse_tanggal
from src.scan_preprocess import render_pages, siapkan_halaman

DESIMAL = {"bca": 2, "bri": 2, "bsi": 2, "bni": 0, "mandiri": 2}
RE_BRI = re.compile(r"(\d{2})\s*/\s*(\d{2})\s*/\s*(\d{2})\s*(\d{2})\s*:?\s*(\d{2})\s*:?\s*(\d{2})")
RE_BSI = re.compile(r"(\d{2})\s*-\s*(\d{2})\s*-\s*(\d{4})\s*(\d{2})\s*[.:]?\s*(\d{2})")
RE_TGL_BSI = re.compile(r"(\d{2})\s*-\s*(\d{2})\s*-\s*(\d{4})")
RE_JAM_BSI = re.compile(r"(?<!\d)([01]\d|2[0-3])\s*[.:]\s*([0-5]\d)(?!\d)")
RE_BCA = re.compile(r"(\d{2})\s*/\s*(\d{2})")


def _valid_tgl(d, m):
    return 1 <= d <= 31 and 1 <= m <= 12


def _parse_dt(bank, teks):
    """Teks sel tanggal -> (hari, bulan, tahun|None, jam|None) atau None bila tidak valid."""
    if bank == "bri":
        x = RE_BRI.search(teks)
        if x:
            d, mo, y, h, mi, s = map(int, x.groups())
            if _valid_tgl(d, mo) and h < 24 and mi < 60 and s < 60:
                return d, mo, 2000 + y, (h, mi, s)
    elif bank == "bsi":
        x = RE_TGL_BSI.search(teks)
        if x:
            d, mo, y = map(int, x.groups())
            if _valid_tgl(d, mo):
                j = RE_JAM_BSI.search(teks, x.end())   # jam pertama yang valid setelah tanggal
                if j:
                    return d, mo, y, (int(j.group(1)), int(j.group(2)))
                x2 = RE_BSI.search(teks)               # cadangan: jam tanpa pemisah
                if x2 and int(x2.group(4)) < 24 and int(x2.group(5)) < 60:
                    return d, mo, y, (int(x2.group(4)), int(x2.group(5)))
                return d, mo, y, None
    elif bank == "bca":
        x = RE_BCA.search(teks)
        if x and _valid_tgl(int(x.group(1)), int(x.group(2))):
            return int(x.group(1)), int(x.group(2)), None, None
    return None


def _obs(teks_list, desimal, tanda=None):
    """Hipotesis OCR -> [(nilai, suara)]. tanda: fungsi teks -> +1/-1; nilai 0 dibuang."""
    hit, urut = {}, []
    for t in teks_list:
        v = parse_nominal(re.sub(r"[A-Za-z]", "", t) if tanda else t, desimal)
        if v is None:
            continue
        v = abs(v) * tanda(t) if tanda else v
        if v == 0:
            continue
        if v not in hit:
            hit[v] = 0
            urut.append(v)
        hit[v] += 1
    return [(v, hit[v]) for v in urut]


def _nilai(r, bank, tahun, bulan):
    d = DESIMAL[bank]
    v = dict(keterangan=bersihkan_keterangan(r.get("keterangan", "")), jam_kandidat=[], awal=False)
    if bank in ("bni", "mandiri"):
        hari, bln, thn = parse_tanggal(r["tanggal"], tahun)
        v.update(hari=hari, bulan=bln or bulan, tahun=thn or tahun)
        v["jam_kandidat"] = [j for j in (parse_jam(t) for t in (r.get("waktu_obs") or [r["waktu"]])) if j]
        v["nominal_obs"] = _obs(r.get("nom_obs") or [r["nom"]], d)
        v["saldo_obs"] = _obs(r.get("sd_obs") or [r["sd"]], d)
    else:
        cand = [c for c in (_parse_dt(bank, t) for t in (r.get("tanggal_obs") or [r["tanggal"]])) if c]
        if cand:
            v["hari"], v["bulan"], v["tahun"] = cand[0][0], cand[0][1], cand[0][2] or tahun
            v["jam_kandidat"] = [c[3] for c in cand if c[3] and c[:2] == cand[0][:2]]
        else:
            v["hari"], v["bulan"], v["tahun"] = None, bulan, tahun
        v["saldo_obs"] = _obs(r.get("sd_obs") or [r["sd"]], d)
        if bank == "bca":
            v["nominal_obs"] = _obs(r.get("mut_obs") or [r["mut"]], d, tanda=lambda t: -1 if "D" in t.upper() else 1)
            v["awal"] = "AWAL" in r.get("keterangan", "").upper()
        else:
            neg = [(-x, s) for x, s in _obs(r.get("deb_obs") or [r["deb"]], d)]
            pos = _obs(r.get("kre_obs") or [r["kre"]], d)
            v["nominal_obs"] = neg + pos
    v["nominal"] = v["nominal_obs"][0][0] if v["nominal_obs"] else None
    v["saldo"] = v["saldo_obs"][0][0] if v["saldo_obs"] else None
    v["jam"] = None
    return v


def _pilih_jam(v, prev):
    kand = v["jam_kandidat"]
    if not kand:
        return None
    if prev and prev[0] == (v["tahun"], v["bulan"], v["hari"]):
        for j in kand:
            if j >= prev[1]:
                return j
    return kand[0]


def _waktu_iso(v, hari_prev):
    hari = v["hari"] if v["hari"] is not None else hari_prev
    if hari is None or v["bulan"] is None or v["tahun"] is None:
        return None
    s = f"{v['tahun']:04d}-{v['bulan']:02d}-{hari:02d}"
    if v["jam"]:
        s += "T" + ":".join(f"{x:02d}" for x in v["jam"])
    return s


def _ke_record(v, nominal, saldo, waktu, bank, norek, nama):
    nominal = 0.0 if nominal is None else nominal
    return {"bank": bank.upper(), "no_rekening": norek, "source_file": nama,
            "waktu_transaksi": waktu, "keterangan": v["keterangan"],
            "debit": round(-nominal, 2) if nominal < 0 else 0.0,
            "kredit": round(nominal, 2) if nominal > 0 else 0.0,
            "saldo": None if saldo is None else round(saldo, 2)}


def process_pdf_ocr(path, dpi=200):
    nama = os.path.basename(path)
    hasil = {"file": nama, "bank": None, "no_rekening": None, "status": "PERLU_REVIEW", "masalah": [],
             "tabel_bbox": [], "transaksi": [], "transaksi_ocr_murni": [], "koreksi": [], "sel_mentah": []}
    try:
        halaman = render_pages(path, dpi=dpi)
    except Exception as e:
        hasil["status"] = "GAGAL"
        hasil["masalah"].append(f"render PDF gagal: {e}")
        return hasil
    if not halaman:
        hasil["status"] = "GAGAL"
        hasil["masalah"].append("PDF tanpa halaman")
        return hasil
    gray0, _, _ = siapkan_halaman(halaman[0])
    bank = None
    for psm in (6, 4, 11):   # coba beberapa mode segmentasi sampai nama kolom cukup terbaca
        kata0 = kata(gray0, psm)
        bank = kenali_bank_kata(kata0)
        if bank:
            break
    if bank is None:
        hasil["masalah"].append("bank tidak dikenali dari header tabel")
        return hasil
    hasil["bank"] = bank.upper()

    mentah, atas, bawah, h_prev = [], "", "", None
    for i, img in enumerate(halaman):
        rows, info = baca_halaman(img, bank, h_prev, words=kata0 if i == 0 else None)
        if not info["header"]:
            hasil["masalah"].append(f"halaman {i + 1}: header tabel tidak ditemukan")
            continue
        h_prev = info.get("h") or h_prev
        hasil["tabel_bbox"].append({"page": i + 1, "bbox": None, "y_header": int(info.get("y_header", 0))})
        if i == 0:
            atas = teks_halaman(info["gray"], 0, info["y_header"] - 5)
        if i == len(halaman) - 1 and bank in ("bca", "bri"):
            yb = max([r["y"][1] for r in rows], default=info["y_header"])
            bawah = teks_halaman(info["gray"], yb - 10, None)
        mentah += rows
    if bank in ("bca", "bri") and not bawah:
        bawah = teks_halaman(gray0, int(gray0.shape[0] * 0.5), None)
    meta = ambil_meta(bank, atas, bawah)
    hasil["no_rekening"] = meta.get("no_rekening")
    hasil["meta_mentah"] = {"teks_atas": atas, "teks_bawah": bawah,
                            "meta": {k: (list(v) if isinstance(v, tuple) else v) for k, v in meta.items()}}
    tahun, bulan = meta.get("periode", (None, None))
    if hasil["no_rekening"] is None:
        hasil["masalah"].append("nomor rekening tidak terbaca")
    if bank in ("bca", "bni", "mandiri") and "periode" not in meta:
        hasil["masalah"].append("periode tidak terbaca")

    semua = [(r, _nilai(r, bank, tahun, bulan)) for r in mentah]
    if bank == "bca":   # baris SALDO AWAL bukan transaksi
        for r, v in semua:
            if v["awal"] and v["saldo"] is not None and "saldo_awal" not in meta:
                meta["saldo_awal"] = v["saldo"]
        semua = [(r, v) for r, v in semua if not v["awal"]]
    semua = [(r, v) for r, v in semua if v["nominal"] is not None or v["saldo"] is not None]
    vals = [v for _, v in semua]
    kolom = {"bca": ("tanggal", "keterangan", "mut", "sd"), "bri": ("tanggal", "keterangan", "deb", "sd"),
             "bsi": ("tanggal", "keterangan", "deb", "sd"), "bni": ("tanggal", "keterangan", "nom", "sd"),
             "mandiri": ("tanggal", "keterangan", "nom", "sd")}[bank]
    hasil["sel_mentah"] = [{"tanggal": r.get("tanggal", ""), "waktu": r.get("waktu", ""),
                            "keterangan": r.get("keterangan", ""),
                            "nominal": " ".join(filter(None, [r.get(k, "") for k in
                                                              {"bca": ["mut"], "bri": ["deb", "kre"], "bsi": ["deb", "kre"],
                                                               "bni": ["nom"], "mandiri": ["nom"]}[bank]])),
                            "saldo": r.get("sd", ""),
                            "tanggal_obs": list(r.get("tanggal_obs") or [])} for r, _ in semua]
    if not vals:
        hasil["masalah"].append("tidak ada baris transaksi terbaca")
        return hasil

    def bangun(nom_saldo):
        recs, hari_prev, prev, bt_prev = [], None, None, (None, None)
        for v, (nom, sal) in zip(vals, nom_saldo):
            if v["hari"] is not None and v["bulan"] is not None and v["tahun"] is not None:
                bt_prev = (v["tahun"], v["bulan"])
            elif v["bulan"] is None or v["tahun"] is None:   # bulan/tahun dari baris sebelumnya
                v["tahun"], v["bulan"] = bt_prev
            v["jam"] = _pilih_jam(v, prev)
            if v["jam"]:
                prev = ((v["tahun"], v["bulan"], v["hari"]), v["jam"])
            w = _waktu_iso(v, hari_prev)
            if v["hari"] is not None:
                hari_prev = v["hari"]
            recs.append(_ke_record(v, nom, sal, w, bank, hasil["no_rekening"], nama))
        return recs
    hasil["transaksi_ocr_murni"] = bangun([(v["nominal"], v["saldo"]) for v in vals])

    koreksi_in = [dict(nominal=v["nominal_obs"], saldo=v["saldo_obs"]) for v in vals]
    out, koreksi = koreksi_dp(koreksi_in, meta.get("saldo_awal"), meta.get("saldo_akhir"), desimal=DESIMAL[bank],
                              saldo_opsional=(bank == "bca"))
    tf = total_footer_terpercaya(meta)
    if tf is not None and not total_cocok(out, tf):     # footer terpercaya tidak cocok: cari rantai yang cocok
        out2, koreksi2 = koreksi_dp(koreksi_in, meta.get("saldo_awal"), meta.get("saldo_akhir"),
                                    desimal=DESIMAL[bank], saldo_opsional=(bank == "bca"), total_footer=tf)
        if total_cocok(out2, tf):
            out, koreksi = out2, koreksi2
            hasil.setdefault("catatan", []).append("rantai saldo dipilih ulang agar total debit/kredit cocok footer")
    hasil["transaksi"] = bangun([(r["nominal"], r["saldo"]) for r in out])
    hasil["koreksi"] = koreksi

    recs = hasil["transaksi"]
    tidak_pasti = [k for k in koreksi if not k["pasti"]]
    if tidak_pasti:
        hasil["masalah"].append(f"{len(tidak_pasti)} koreksi saldo tidak pasti (baris "
                                + ", ".join(str(k['indeks'] + 1) for k in tidak_pasti) + ")")
    if any(r["saldo"] is None for r in recs):
        hasil["masalah"].append("ada baris tanpa saldo yang bisa dihitung")
    else:
        cat_footer = []
        hasil["masalah"] += validasi_ringkasan(recs, meta.get("saldo_akhir"), meta.get("total_debit"),
                                               meta.get("total_kredit"), meta.get("n_debit"), meta.get("n_kredit"),
                                               saldo_awal=meta.get("saldo_awal"), catatan=cat_footer)
        if cat_footer:
            hasil.setdefault("catatan", []).extend(cat_footer)
    tgl_hilang = [i + 1 for i, (v, r) in enumerate(zip(vals, recs))
                  if r["waktu_transaksi"] is None or (bank in ("bsi", "bri") and v["hari"] is None)]
    if tgl_hilang:
        hasil["masalah"].append("ada baris dengan tanggal tidak terbaca (baris " + ", ".join(map(str, tgl_hilang)) + ")")
    if bank in ("bsi", "bri"):
        jam_hilang = [i + 1 for i, v in enumerate(vals) if v["jam"] is None and (i + 1) not in tgl_hilang]
        if jam_hilang:
            hasil["masalah"].append("jam tidak terbaca (baris " + ", ".join(map(str, jam_hilang)) + ")")
    if koreksi:
        hasil.setdefault("catatan", []).append(f"{len(koreksi)} koreksi saldo diterapkan")
    hasil["status"] = "OK" if not hasil["masalah"] else "PERLU_REVIEW"
    return hasil
