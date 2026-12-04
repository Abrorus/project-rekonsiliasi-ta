# Kamus Istilah & Singkatan Perbankan Indonesia
# Ini masih versi awal (v0.1) — nanti diupdate kalau Avolut kasih data riil

KAMUS_SINGKATAN = {
    "TRF": "Transfer",
    "TRSFR": "Transfer",
    "BI-FAST": "Transfer BI-FAST",
    "RTGS": "Transfer RTGS",
    "KLR": "Kliring",
    "BYR": "Bayar",
    "PMBYRN": "Pembayaran",
    "PMBYRAN": "Pembayaran",
    "ADM": "Biaya Administrasi",
    "BSNN": "Bensin/BBM Operasional",
    "OPR": "Operasional",
    "GJ": "Gaji",
    "LSTRK": "Listrik",
    "TLP": "Telepon/Internet",
    "SW": "Setor Warkat",
    "KRD": "Kredit",
    "DB": "Debit",
    "INV": "Invoice",
    "PO": "Purchase Order",
    "VND": "Vendor",
    "CUST": "Customer",
}

CONTOH_VENDOR = [
    "PT Sinar Jaya", "CV Maju Bersama", "PT Anugerah Sentosa",
    "Toko Berkah", "PT Cipta Karya", "CV Sumber Rejeki",
    "PT Karya Mandiri", "UD Sejahtera", "PT Global Teknindo",
]

CONTOH_CUSTOMER = [
    "PT Nusantara Digital", "CV Prima Solusi", "PT Delta Teknologi",
    "Bapak Andi Wijaya", "Ibu Siti Rahayu", "PT Cahaya Abadi",
]


# =====================================================================
# TAMBAHAN v0.2  -  istilah dari data riil (rekening koran BCA 2023 & Mandiri dummy 2025)
# Dipakai oleh latih_model_coa.py. Kunci HARUS huruf kecil.
# Tanda (?) = tebakan dari konteks, WAJIB dikonfirmasi ke Pak Depta / staf keuangan.
# =====================================================================
import re

KAMUS_RIIL = {
    # singkatan -> bentuk baku (boleh lebih dari satu kata)
    "payroll": "gaji", "gj": "gaji",
    "lmbr": "lembur",
    "ks": "kesehatan",                      # "BPJS KS" = BPJS Kesehatan
    "bpjstk": "bpjs tk", "pjstk": "bpjs tk",
    "rembes": "reimburse",
    "rturn": "return", "retur": "return",
    "ln": "loan", "qln": "loan",            # (?) "LN interco", "Rturn LN" -> loan antar perusahaan
    "intrco": "interco",
    "pcash": "petty cash", "pecash": "petty cash",
    "tup": "topup",
    "srgm": "seragam",
    "smbangan": "sumbangan",
    "bensin": "bbm", "bsnn": "bbm",
    "byr": "bayar", "pmbyrn": "pembayaran", "pemby": "pembayaran",
    "inv": "invoice", "aym": "ayam",
    "lstrk": "listrik", "tlp": "telepon", "adm": "administrasi",
    "ope": "operasional", "opr": "operasional",
    # istilah khas BNI, BRI, BSI
    "nisbah": "bunga", "bagihasil": "bunga",
    "briva": "pembayaran", "autodebet": "bayar",
    # istilah baru konfirmasi Avolut (3 Des 2026): materai, BPJS, tolakan, sewa cold storage
    "mtr": "materai", "meterai": "materai", "stamp": "materai",
    "bpjskes": "bpjskesehatan", "bpjsket": "bpjsketenagakerjaan",
    "tolak": "tolakan", "reject": "tolakan", "kliring": "tolakan",
    "ppnm": "ppnmasukan", "ppnk": "ppnkeluaran",
}

# kata yang dibuang karena tidak menentukan kategori (boilerplate bank, bulan, kode lokasi)
STOPWORDS_RIIL = set("""
trsf trf transfer banking via mcm inhousetrf fee ke dari kbb switching bifast bi fast inc gl
cenaidja bmriidja bninidja bbijidja brinidja bsmdidja rtgs llg ref no ppu tanggal tgl
bni bnidirect echannel bri cms brinet bsi bsinet syariah ovb ibank
pt cv ud toko bapak ibu px
jan feb mar apr mei jun jul agu agt ags sep okt nov des
januari februari maret juni juli agustus september oktober november desember
lekko
jakarta jkt bali sby surabaya jombang jember jmber ssr bbg mbs cta ces def airmas
""".split())
# catatan: 'lekko' = artefak anonimisasi di file dummy; kode lokasi/cabang (ssr, bbg, mbs, ...) = tebakan (?)


# Pola frasa bernomor/majemuk yang harus dibakukan SEBELUM angka dihapus
_POLA_PRA_ANGKA = [
    (re.compile(r"\bpph\s*(?:pasal|psl|art\.?)?\s*21\b"), " pphduasatu "),
    (re.compile(r"\bpph\s*(?:pasal|psl|art\.?)?\s*15\b"), " pphlimabelas "),
    (re.compile(r"\bpph\s*(?:pasal|psl|art\.?)?\s*23\b"), " pphduatiga "),
    (re.compile(r"\bpph\s*(?:pasal|psl|art\.?)?\s*26\b"), " pphduaenam "),
    (re.compile(r"\bpph\s*(?:pasal|psl|art\.?)?\s*4\s*[\(_\s-]*2\)?"), " pphempatdua "),
    (re.compile(r"\bpph\s*final\b"), " pphempatdua "),
    (re.compile(r"\bpph\s*(?:pasal|psl|art\.?)?\s*29\b"), " pphduasembilan "),
    (re.compile(r"\bppn\s*(?:masukan|in|m)\b"), " ppnmasukan "),
    (re.compile(r"\bppn\s*(?:keluaran|out|k)\b"), " ppnkeluaran "),
    (re.compile(r"\bbpjs\s*(?:kesehatan|kes|ks)\b"), " bpjskesehatan "),
    (re.compile(r"\bbpjs\s*(?:ketenagakerjaan|ket|tk)\b"), " bpjsketenagakerjaan "),
    (re.compile(r"\b(?:bpjstk|pjstk|jamsostek)\b"), " bpjsketenagakerjaan "),
    (re.compile(r"\bsewa\s*(?:cold\s*storage|cs)\b"), " sewacoldstorage "),
    (re.compile(r"\bcold\s*storage\s*rent\b"), " sewacoldstorage "),
    (re.compile(r"\bcold\s*storage\b"), " coldstorage "),
    (re.compile(r"\bjasa\s*sewa\b"), " jasasewa "),
    (re.compile(r"\bsaldo\s*min(?:imum)?\b"), " saldominimum "),
    (re.compile(r"\bminimum\s*balance\b"), " saldominimum "),
]


def normalisasi_teks(teks):
    """Rapikan teks keterangan transaksi untuk model: huruf kecil, pertahankan kode pasal pajak & frasa spesifik,
    buang angka/simbol non-informatif, ganti singkatan memakai KAMUS_RIIL, buang stopword."""
    t = str(teks).lower()
    for pola, ganti in _POLA_PRA_ANGKA:
        t = pola.sub(ganti, t)
    t = re.sub(r"\d+", " ", t)          # angka (tanggal, nominal, nomor referensi) tidak informatif
    t = re.sub(r"[^a-z\s]", " ", t)
    hasil = []
    for tok in t.split():
        for kata in KAMUS_RIIL.get(tok, tok).split():
            if kata not in STOPWORDS_RIIL and len(kata) > 1:
                hasil.append(kata)
    return " ".join(hasil)