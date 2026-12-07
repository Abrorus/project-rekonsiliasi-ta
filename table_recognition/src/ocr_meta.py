"""Metadata dokumen (norek, periode, saldo awal/akhir, total) dari teks hasil OCR, per bank."""
import re

from src.scan_parse import bulan_dari_teks, meta_bni, meta_mandiri, parse_nominal

UANG = r"\d{1,3}(?:,\d{3})*\.\d{2}"


def _uang(s):
    return parse_nominal(s, 2)


def meta_bca(atas, bawah):
    m = {}
    r = re.search(r"REKENING\W{0,4}(\d{6,})", atas, re.I)
    if r:
        m["no_rekening"] = r.group(1)
    r = re.search(r"PERIODE\W{0,4}([A-Za-z]+)\s+(\d{4})", atas, re.I)
    if r and bulan_dari_teks(r.group(1)):
        m["periode"] = (int(r.group(2)), bulan_dari_teks(r.group(1)))

    def baris(label):
        x = re.search(label + r"[^\n]*?[:;]\s*(" + UANG + r")(?:\s+(\d+))?", bawah, re.I)
        return (_uang(x.group(1)), int(x.group(2)) if x.group(2) else None) if x else (None, None)
    m["saldo_awal"], _ = baris(r"SALDO\s*AWAL")
    m["total_kredit"], m["n_kredit"] = baris(r"MUTASI\s*CR")
    m["total_debit"], m["n_debit"] = baris(r"MUTASI\s*DB")
    m["saldo_akhir"], _ = baris(r"SALDO\s*AKHIR")
    return {k: v for k, v in m.items() if v is not None}


def meta_bri(atas, bawah):
    m = {}
    r = re.search(r"Rekening\s*[:;]?\s*(\d{8,})", atas, re.I)
    if r:
        m["no_rekening"] = r.group(1)
    i = re.search(r"Closing\s*Balance|Opening\s*Balance", bawah, re.I)
    if i:
        a = re.findall(UANG, bawah[i.start():])
        if len(a) >= 4:
            m["saldo_awal"], m["total_debit"], m["total_kredit"], m["saldo_akhir"] = [_uang(x) for x in a[:4]]
    return m


def meta_bsi(atas, bawah):
    m = {}
    r = re.search(r"REKENING\s*[:;]?\s*[A-Z]{3}\s+(\d{8,})", atas, re.I) or re.search(r"REKENING\s*[:;]?\s*(\d{8,})", atas, re.I)
    if r:
        m["no_rekening"] = r.group(1)
    r = re.search(r"Total\s*Debet[^:]*[:;]\s*(" + UANG + ")", atas, re.I)
    if r:
        m["total_debit"] = _uang(r.group(1))
    r = re.search(r"Total\s*Kredit[^:]*[:;]\s*(" + UANG + ")", atas, re.I)
    if r:
        m["total_kredit"] = _uang(r.group(1))
    s = re.findall(r"Saldo\s*riil[^:\n]*[:;]\s*(" + UANG + ")", atas, re.I)   # label awal/akhir tak dipercaya: urutan
    if len(s) >= 2:
        m["saldo_awal"], m["saldo_akhir"] = _uang(s[0]), _uang(s[1])
    return m


def ambil_meta(bank, atas, bawah):
    if bank == "bca":
        return meta_bca(atas, bawah)
    if bank == "bri":
        return meta_bri(atas, bawah)
    if bank == "bsi":
        return meta_bsi(atas, bawah)
    return (meta_bni if bank == "bni" else meta_mandiri)(atas)
