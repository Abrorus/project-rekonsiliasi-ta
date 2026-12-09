"""Mesin OCR tunggal untuk semua PDF rekening koran (digital maupun scan).

Alur per halaman: gambar -> header tabel (kata hasil OCR) -> batas kolom -> jangkar baris -> OCR per sel.
Perbedaan antar bank hanya ada di LAYOUT (data), bukan di kode.
"""
import os
import re
import shutil
import tempfile
import threading
import urllib.request
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

# Matikan OpenMP thread contention internal Tesseract pada ratusan crop sel kecil
os.environ.setdefault("OMP_THREAD_LIMIT", "1")

try:
    import tesserocr
    _HAS_TESSEROCR = True
except ImportError:
    tesserocr = None
    _HAS_TESSEROCR = False

try:
    import pytesseract
except ImportError:
    pytesseract = None

from src.scan_parse import parse_jam
from src.scan_preprocess import siapkan_halaman, hapus_garis

_BUNDLED_TESSDATA = Path(__file__).resolve().parent.parent / "tessdata"
_THREAD_LOCAL = threading.local()
_TESSDATA_DIR_CACHE = None
_TESSDATA_LOCK = threading.Lock()


def _resolve_tessdata_dir() -> str:
    """Temukan atau siapkan direktori tessdata yang memiliki eng.traineddata & ind.traineddata."""
    global _TESSDATA_DIR_CACHE
    if _TESSDATA_DIR_CACHE:
        return _TESSDATA_DIR_CACHE

    with _TESSDATA_LOCK:
        if _TESSDATA_DIR_CACHE:
            return _TESSDATA_DIR_CACHE

        candidates = [
            _BUNDLED_TESSDATA,
            Path(os.getenv("TESSDATA_PREFIX", "")) if os.getenv("TESSDATA_PREFIX") else None,
            Path("/usr/share/tesseract-ocr/5/tessdata"),
            Path("/usr/share/tesseract-ocr/4.00/tessdata"),
            Path("/usr/share/tessdata"),
            Path(r"C:\Program Files\Tesseract-OCR\tessdata"),
            Path(r"C:\Program Files (x86)\Tesseract-OCR\tessdata"),
            Path(os.getenv("LOCALAPPDATA", "")) / "Programs" / "Tesseract-OCR" / "tessdata"
            if os.getenv("LOCALAPPDATA") else None,
        ]
        for cand in candidates:
            if cand and (cand / "eng.traineddata").is_file() and (cand / "ind.traineddata").is_file():
                _TESSDATA_DIR_CACHE = str(cand.resolve()).rstrip("/\\") + os.sep
                return _TESSDATA_DIR_CACHE

        # Fallback darurat: unduh tessdata_fast ke folder temp jika file belum ada
        fallback_dir = Path(tempfile.gettempdir()) / "sirekon_tessdata"
        fallback_dir.mkdir(parents=True, exist_ok=True)
        base_url = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main"
        for lang_code in ("eng", "ind"):
            target = fallback_dir / f"{lang_code}.traineddata"
            if not target.is_file():
                urllib.request.urlretrieve(f"{base_url}/{lang_code}.traineddata", str(target))
        _TESSDATA_DIR_CACHE = str(fallback_dir.resolve()).rstrip("/\\") + os.sep
        return _TESSDATA_DIR_CACHE


# Konfigurasi fallback pytesseract jika tesserocr tidak tersedia
if pytesseract is not None:
    if not shutil.which("tesseract"):
        for _cand in (
            os.getenv("TESSERACT_CMD", ""),
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
            os.path.join(os.getenv("LOCALAPPDATA", ""), "Programs", "Tesseract-OCR", "tesseract.exe"),
        ):
            if _cand and os.path.isfile(_cand):
                pytesseract.pytesseract.tesseract_cmd = _cand
                break
    if _BUNDLED_TESSDATA.is_dir() and not os.getenv("TESSDATA_PREFIX"):
        os.environ["TESSDATA_PREFIX"] = str(_BUNDLED_TESSDATA.resolve())


def is_ocr_available() -> bool:
    """Cek apakah engine OCR (tesserocr in-memory atau tesseract CLI) siap digunakan."""
    if _HAS_TESSEROCR:
        return True
    if pytesseract is not None:
        cmd = getattr(pytesseract.pytesseract, "tesseract_cmd", "tesseract")
        return bool(shutil.which(cmd) or os.path.isfile(cmd))
    return False


def _get_tess_api(lang: str):
    apis = getattr(_THREAD_LOCAL, "apis", None)
    if apis is None:
        apis = {}
        _THREAD_LOCAL.apis = apis
    api = apis.get(lang)
    if api is None:
        api = tesserocr.PyTessBaseAPI(path=_resolve_tessdata_dir(), lang=lang)
        apis[lang] = api
    return api


def _ocr_text(img: np.ndarray, lang: str, psm: int = 6, wl: str | None = None) -> str:
    if _HAS_TESSEROCR:
        api = _get_tess_api(lang)
        api.SetPageSegMode(psm)
        wl_clean = wl.replace(" ", "") if wl else ""
        api.SetVariable("tessedit_char_whitelist", wl_clean)
        try:
            api.SetImage(Image.fromarray(img))
            return api.GetUTF8Text()
        finally:
            if wl_clean:
                api.SetVariable("tessedit_char_whitelist", "")
    cfg = f"--psm {psm} {_wl_cfg(wl)}".strip()
    return pytesseract.image_to_string(img, lang=lang, config=cfg)

LANG = "ind+eng"
WL_ANGKA = "0123456789.,"
WL_NOMINAL = "0123456789+-.,"
WL_WAKTU = "0123456789: WIB"
RE_TGL_ID = re.compile(r"[A-Za-z]{3,9}\.?\s*\d{4}\b")
RE_JAM = re.compile(r"\d{1,2}\s*:?\s*\d{2}\s*:?\s*\d{2}|WIB|WI8")


def _k(t):
    """Normalisasi token: huruf kecil tanpa tanda baca."""
    return re.sub(r"[^a-z0-9]", "", t.lower())


def _stop_bca(w):
    for i, x in enumerate(w):
        if _k(x["t"]).startswith("bersambung"):
            return x["y"]
        if _k(x["t"]) == "awal" and i + 1 < len(w) and w[i + 1]["t"].startswith(":"):
            return x["y"]
    return None


def _stop_bri(w):
    """Batas bawah tabel BRI: ringkasan 'Saldo Awal' (halaman akhir) atau teks kaki halaman."""
    ys = [x["y"] - 5 for x in w if _k(x["t"]) == "awal"]
    ys += [x["y"] - 10 for x in w if _k(x["t"]).startswith(("mafir", "created"))]
    return min(ys) if ys else None


LAYOUT = {
    "bca": dict(
        id=dict(ada={"tanggal", "keterangan", "mutasi", "saldo"}, larang={"nominal", "rincian", "uraian"}),
        header=[("tg", "tanggal"), ("ket", "keterangan"), ("cbg", "cbg"), ("mut", "mutasi"), ("sd", "saldo")],
        wajib=["tg", "ket", "mut", "sd"], anchor_re=re.compile(r"\d{2}\s*/\s*\d{2}"),
        align="top", baris2_jam=False, bounds="gap", tgwin=2.2, anchor_x=(-60, 40), stop=_stop_bca,
        angka={"mut": "0123456789.,DB ", "sd": WL_ANGKA}, teks=["ket"], desimal=2),
    "bri": dict(
        id=dict(ada={"uraian", "teller", "debet", "kredit", "saldo"}, larang=set()),
        header=[("tg", "tanggal"), ("ket", "uraian"), ("tel", "teller"), ("deb", "debet"),
                ("kre", "kredit"), ("sd", "saldo")],
        wajib=["tg", "ket", "deb", "kre", "sd"], anchor_re=re.compile(r"\d{2}\s*/\s*\d{2}\s*/\s*\d{2}"),
        align="top", baris2_jam=False, bounds="gap", anchor_x=(-30, 260), stop=_stop_bri,
        angka={"deb": WL_ANGKA, "kre": WL_ANGKA, "sd": WL_ANGKA}, teks=["ket"], desimal=2),
    "bsi": dict(
        id=dict(ada={"waktu", "deskripsi", "pengirim", "penerima", "riil"}, larang=set()),
        header=[("tg", "waktu"), ("ref", "noreferensi"), ("ket", "deskripsi"), ("deb", "debet"),
                ("kre", "kredit"), ("sd", "saldo"), ("kode", "kode")],
        wajib=["tg", "ket", "deb", "kre", "sd", "kode"], anchor_re=re.compile(r"\d{2}\s*-\s*\d{2}\s*-\s*\d{4}"),
        align="center", baris2_jam=False, dua_baris=True, bounds="kiri", anchor_x=(-20, 90), stop=None, hapus_garis=True,
        angka={"deb": "0123456789.,-", "kre": WL_ANGKA, "sd": WL_ANGKA}, teks=["ket"], desimal=2),
    "bni": dict(
        id=dict(ada={"rincian", "transaksi", "nominal", "saldo"}, larang={"keterangan"}),
        header=[("tg", "tanggal"), ("ket", "rincian"), ("nom", "nominal"), ("sd", "saldo")],
        wajib=["ket", "nom"], anchor_re=RE_TGL_ID, align="center", baris2_jam=True, bounds="manual",
        anchor_x=None, stop=None, angka={"nom": WL_NOMINAL, "sd": WL_ANGKA}, teks=["ket"], desimal=0),
    "mandiri": dict(
        id=dict(ada={"keterangan", "nominal", "saldo", "no", "tanggal"}, larang={"cbg", "mutasi", "teller", "rincian"}),
        header=[("no", "no"), ("tg", "tanggal"), ("ket", "keterangan"), ("nom", "nominal"), ("sd", "saldo")],
        wajib=["ket", "nom"], anchor_re=RE_TGL_ID, align="center", baris2_jam=True, bounds="manual",
        anchor_x=None, stop=None, angka={"nom": WL_NOMINAL, "sd": WL_ANGKA, "no": "0123456789"},
        teks=["ket"], desimal=2),
}


# ------------------------------------------------------------------ kata & garis
def _wl_cfg(wl):
    """Argumen whitelist tanpa spasi/kutip (aman untuk shlex di Windows)."""
    return f"-c tessedit_char_whitelist={wl.replace(' ', '')}" if wl else ""


def kata(gray, psm=6, lang=LANG):
    if _HAS_TESSEROCR:
        api = _get_tess_api(lang)
        api.SetPageSegMode(psm)
        api.SetVariable("tessedit_char_whitelist", "")
        api.SetImage(Image.fromarray(gray))
        tsv = api.GetTSVText(0)
        out = []
        for line in tsv.splitlines():
            parts = line.split("\t", 11)
            if len(parts) == 12 and parts[11].strip():
                out.append(dict(
                    t=parts[11],
                    x=int(parts[6]),
                    y=int(parts[7]),
                    w=int(parts[8]),
                    h=int(parts[9]),
                    c=float(parts[10]),
                ))
        return out

    d = pytesseract.image_to_data(gray, lang=lang, config=f"--psm {psm}",
                                  output_type=pytesseract.Output.DICT)
    out = []
    for i, t in enumerate(d["text"]):
        if t.strip():
            out.append(dict(t=t, x=d["left"][i], y=d["top"][i], w=d["width"][i], h=d["height"][i],
                            c=float(d["conf"][i])))
    return out


def kenali_bank_kata(words):
    """Bank dari kombinasi nama kolom. Tepat satu layout yang cocok, selain itu None."""
    ada = {_k(x["t"]) for x in words}
    cocok = [b for b, L in LAYOUT.items() if L["id"]["ada"] <= ada and not (L["id"]["larang"] & ada)]
    return cocok[0] if len(cocok) == 1 else None


def _runs(ink, offset, gabung, minimal):
    runs, s = [], None
    for i, v in enumerate(ink):
        if v and s is None:
            s = i
        if not v and s is not None:
            runs.append((s, i))
            s = None
    if s is not None:
        runs.append((s, len(ink)))
    m = []
    for r in runs:
        if m and r[0] - m[-1][1] < gabung:
            m[-1] = (m[-1][0], r[1])
        else:
            m.append(r)
    return [(a + offset, b + offset) for a, b in m if b - a >= minimal]


def _pecah_ganda(runs, tinggi_satu=18):
    out = []
    for a, b in runs:
        if b - a >= 1.7 * tinggi_satu:
            mid = (a + b) // 2
            out += [(a, mid), (mid, b)]
        else:
            out.append((a, b))
    return out


def garis_teks(gray, x0, x1, y0, y1, pecah=True):
    reg = gray[max(0, int(y0)):int(y1), max(0, int(x0)):int(x1)]
    if reg.size == 0:
        return []
    b = cv2.threshold(reg, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]
    ink = (b > 0).sum(axis=1) > max(2, 0.012 * (x1 - x0))
    r = _runs(ink, max(0, int(y0)), gabung=5, minimal=12)
    return _pecah_ganda(r) if pecah else r


def ocr_potong(gray, x0, x1, y0, y1, psm=6, wl=None, skala=3.0, lang=LANG, biner=False):
    c = gray[max(0, int(y0)):int(y1), max(0, int(x0)):int(x1)]
    if c.size == 0:
        return ""
    c = cv2.resize(c, None, fx=skala, fy=skala, interpolation=cv2.INTER_CUBIC)
    if biner:
        c = cv2.threshold(c, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1]
    c = cv2.copyMakeBorder(c, 15, 15, 15, 15, cv2.BORDER_CONSTANT, value=255)
    return " ".join(_ocr_text(c, lang=lang, psm=psm, wl=wl).split())


def _jam_valid(t):
    m = re.search(r"(\d{2}):(\d{2}):(\d{2})", t)
    return bool(m) and int(m.group(1)) < 24 and int(m.group(2)) < 60 and int(m.group(3)) < 60


VARIAN = [(2.0, "bin"), (3.0, "bin"), (2.0, "g")]


def _hasil_varian(c0, wl, varian, psm=7):
    """OCR satu garis pada tiap varian (skala, mode: bin=Otsu, ada=adaptif, g=abu-abu); satu string per varian."""
    out = []
    for sk, mode in varian:
        c = cv2.resize(c0, None, fx=sk, fy=sk, interpolation=cv2.INTER_CUBIC)
        if mode == "bin":
            c = cv2.threshold(c, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1]
        elif mode == "ada":
            c = cv2.adaptiveThreshold(c, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 15)
        c = cv2.copyMakeBorder(c, 15, 15, 15, 15, cv2.BORDER_CONSTANT, value=255)
        try:
            t = "".join(_ocr_text(c, lang="eng", psm=psm, wl=wl).split())
        except Exception:
            t = ""
        out.append(t)
    return out


def ocr_multi(gray, x0, x1, y0, y1, wl, varian=VARIAN, psm=7):
    """Hasil OCR satu garis dari beberapa varian (skala/binarisasi); string kosong dibuang, duplikat digabung."""
    c0 = gray[max(0, int(y0)):int(y1), max(0, int(x0)):int(x1)]
    out = []
    if c0.size == 0:
        return out
    for t in _hasil_varian(c0, wl, varian, psm):
        if t and t not in out:
            out.append(t)
    return out


VARIAN_JAM = [(2.0, "bin"), (3.0, "bin"), (4.0, "bin"), (2.0, "g"), (3.0, "g"), (4.0, "g"), (3.0, "ada")]


def ocr_waktu_multi(gray, x0, x1, y0, y1):
    """Jam dari 7 varian OCR, diurutkan menurut suara terbanyak (seri: varian lebih awal); jam valid dahulu."""
    c0 = gray[max(0, int(y0)):int(y1), max(0, int(x0)):int(x1)]
    if c0.size == 0:
        return []
    mentah = _hasil_varian(c0, WL_WAKTU, VARIAN_JAM)
    suara, wakil = {}, {}
    for t in mentah:
        j = parse_jam(t)
        if j is not None:
            suara[j] = suara.get(j, 0) + 1
            wakil.setdefault(j, t)
    valid = [wakil[j] for j in sorted(suara, key=lambda k: -suara[k])]
    sisa = [t for t in mentah if t and parse_jam(t) is None and t not in valid]
    return valid + list(dict.fromkeys(sisa))


def garis_utama(gray, x0, x1, y0, y1):
    """Garis teks paling tebal di sel (sel satu-baris)."""
    L = garis_teks(gray, x0, x1, y0, y1)
    if not L:
        return None
    reg = gray[:, int(x0):int(x1)]

    def ink(l):
        return int((cv2.threshold(reg[l[0]:l[1]], 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1] > 0).sum())
    return max(L, key=ink)


# ------------------------------------------------------------------ header & kolom
def cari_header(gray, bank, words=None):
    """Posisi kata header tabel -> (dict kunci->kata, words) atau (None, words)."""
    L = LAYOUT[bank]
    peta = {k: tok for k, tok in L["header"]}
    ref_key = "ket"
    percobaan = [words] if words is not None else []
    for psm in (6, 4, 11, 12):
        w = percobaan.pop(0) if percobaan else kata(gray, psm)
        refs = [x for x in w if _k(x["t"]) == peta[ref_key]]
        for ref in refs:
            h = {ref_key: ref}
            for k, tok in L["header"]:
                if k == ref_key:
                    continue
                kand = [x for x in w if _k(x["t"]) == tok and abs(x["y"] - ref["y"]) < 25]
                if kand:
                    h[k] = min(kand, key=lambda x: abs(x["x"] - ref["x"]))
            if all(k in h for k in L["wajib"]):
                if bank in ("bni", "mandiri") and "sd" not in h and "nom" in h:
                    n = h["nom"]   # 'Saldo' tak terbaca: perkirakan dari jarak baku kolom Nominal-Saldo
                    h["sd"] = dict(t="Saldo", x=n["x"] + 366, y=n["y"], w=56, h=n["h"], c=0.0)
                return h, w
    return None, None


def _kolom_manual(h, bank, lebar):
    sd, nom, ket = h["sd"]["x"], h["nom"]["x"], h["ket"]["x"]
    if bank == "bni":
        tg_x = h["tg"]["x"] if h.get("tg") else ket - 421
        batas = tg_x + 0.143 * (sd + 57 - tg_x)
        x = dict(tg=(tg_x - 40, batas), ket=(batas, nom - 45))
    else:
        tg_x = h["tg"]["x"] if h.get("tg") else ket - 182
        x = dict(tg=(tg_x - 30, ket - 25), ket=(ket - 25, nom - 80))
        no_x = h["no"]["x"] if h.get("no") else tg_x - 85
        x["no"] = (no_x - 30, tg_x - 30)
    x["nom"] = (x["ket"][1], sd - 110)
    x["sd"] = (sd - 110, lebar - 5)
    return x


def _kolom_kiri(h, lebar, esc):
    """Teks rata-kiri: batas = tepi kiri header kolom berikutnya (BSI)."""
    pad = 12 * esc
    urut = [k for k, _ in LAYOUT["bsi"]["header"] if k in h]
    kiri = {k: h[k]["x"] - pad for k in urut}
    x = {}
    for i, k in enumerate(urut):
        kanan = kiri[urut[i + 1]] if i + 1 < len(urut) else lebar
        x[k] = (kiri[k], kanan)
    return x


def _kolom_gap(gray, h, urut, y0, y1, lebar, tgwin=None):
    """Batas antar kolom = tengah celah putih terlebar di antara pusat dua header berurutan."""
    reg = gray[int(y0):int(y1)]
    b = (cv2.threshold(reg, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1] > 0).astype(np.uint8)
    prof = b.sum(axis=0)
    pusat = {k: h[k]["x"] + h[k]["w"] / 2 for k in urut}
    kosong = prof <= max(1, 0.002 * (y1 - y0))
    batas = []
    for a, c in zip(urut[:-1], urut[1:]):
        lo, hi = int(pusat[a]), int(pusat[c])
        if a == urut[0] and tgwin:   # batas kolom tanggal dicari dekat header-nya saja
            hi = min(hi, int(h[a]["x"] + tgwin * h[a]["w"]))
            lo = int(h[a]["x"])
        run, terbaik = None, None
        for xx in range(lo, hi + 1):
            if xx < len(kosong) and kosong[xx]:
                run = (run[0], xx) if run else (xx, xx)
            else:
                if run and (terbaik is None or run[1] - run[0] > terbaik[1] - terbaik[0]):
                    terbaik = run
                run = None
        if run and (terbaik is None or run[1] - run[0] > terbaik[1] - terbaik[0]):
            terbaik = run
        batas.append((terbaik[0] + terbaik[1]) / 2 if terbaik else (lo + hi) / 2)
    x = {}
    for i, k in enumerate(urut):
        kiri = batas[i - 1] if i > 0 else max(0, h[k]["x"] - 60)
        kanan = batas[i] if i < len(batas) else lebar - 5
        x[k] = (kiri, kanan)
    if "ket" in x:
        x["ket"] = (x["ket"][0] - 12, x["ket"][1])   # jangan potong huruf pertama
    return x


def _anchor_range(h, L, esc, lebar):
    hx = h["tg"]["x"] if h.get("tg") else h["ket"]["x"] - 180
    o0, o1 = L["anchor_x"]
    return (hx + o0 * esc, hx + h["tg"]["w"] + o1 * esc) if h.get("tg") else (hx, hx + 300 * esc)


# ------------------------------------------------------------------ halaman
def baca_halaman(img_bgr, bank, h_prev=None, words=None, esc=1.0):
    """Satu halaman -> (baris mentah, info).

    Baris mentah: dict kunci kolom -> teks; kolom angka juga punya '<kunci>_obs' (daftar hipotesis);
    'y' = (atas, bawah) pita baris."""
    L = LAYOUT[bank]
    gray, _, sudut = siapkan_halaman(img_bgr)
    if L.get("hapus_garis"):
        gray = hapus_garis(gray)
    h, w = cari_header(gray, bank, words)
    if h is None:
        if h_prev is None:
            return [], dict(header=False, sudut=sudut, gray=gray, words=w)
        h, w = h_prev, None
        y_hdr = 5
    else:
        y_hdr = h["ket"]["y"] + h["ket"]["h"]
    W = gray.shape[1]
    ytop = y_hdr + (30 if bank in ("bni", "mandiri") else 10) if w is not None or h_prev is None else y_hdr
    y_end = gray.shape[0]
    if L["stop"] and w:
        ys = L["stop"]([x for x in sorted(w, key=lambda x: (x["y"], x["x"])) if x["y"] > ytop])
        if ys:
            y_end = ys
    # --- jangkar baris
    if L["bounds"] == "manual":
        ax = None
        x = _kolom_manual(h, bank, W)
        ax = x["tg"]
    elif L["bounds"] == "gap":
        x = _kolom_gap(gray, h, [k for k, _ in L["header"] if k in h], ytop, y_end, W, L.get("tgwin"))
        ax = (x["tg"][0], x["tg"][1] - 4)
    else:
        x = _kolom_kiri(h, W, esc)
        ax = x["tg"]
    garis = garis_teks(gray, ax[0], ax[1], ytop, y_end)
    kls = []
    for (a, b) in garis:
        t = ocr_potong(gray, ax[0], ax[1], a - 4, b + 4, psm=7, lang="eng", skala=2.0)
        kls.append((a, b, t))
    awal = []
    for i, (a, b, t) in enumerate(kls):
        ada_jam_berikut = (i + 1 < len(kls) and kls[i + 1][0] - b < 25 and RE_JAM.search(kls[i + 1][2])
                           and not RE_JAM.search(t))
        if L["anchor_re"].search(t) or (L["baris2_jam"] and ada_jam_berikut):
            awal.append(i)
    if not awal:
        return [], dict(header=True, sudut=sudut, h=h, gray=gray, words=w, y_header=y_hdr)
    # --- kolom
    # --- pita baris
    if L["align"] == "center":
        pusat = []
        for i in awal:
            a, b, _ = kls[i]
            if i + 1 < len(kls) and kls[i + 1][0] - b < 25 and (
                    RE_JAM.search(kls[i + 1][2]) or (L.get("dua_baris") and i + 1 not in awal)):
                b = kls[i + 1][1]
            pusat.append((a + b) / 2)
        pitch = float(np.median(np.diff(pusat))) if len(pusat) > 1 else 100.0
        pita = []
        for k in range(len(awal)):
            top = pusat[k] - pitch / 2 if k == 0 else (pusat[k - 1] + pusat[k]) / 2
            bot = pusat[k] + pitch / 2 if k + 1 == len(pusat) else (pusat[k] + pusat[k + 1]) / 2
            pita.append((max(top, ytop), bot))
    else:
        tops = [kls[i][0] for i in awal]
        pita = []
        for k, t in enumerate(tops):
            bot = tops[k + 1] - 6 if k + 1 < len(tops) else y_end
            pita.append((t - 6, bot))
        pita[-1] = (pita[-1][0], _potong_kaki(gray, x, pita[-1], tops))
    baris = []
    for k, i in enumerate(awal):
        top, bot = pita[k]
        a, b, _ = kls[i]
        r = dict(y=(int(top), int(bot)))
        if L["baris2_jam"]:
            r["tanggal"] = ocr_potong(gray, *x["tg"], a - 4, b + 4, psm=7, lang="eng")
            r["waktu"], r["waktu_obs"] = "", []
            if i + 1 < len(kls) and kls[i + 1][0] < bot and RE_JAM.search(kls[i + 1][2]):
                a2, b2, _ = kls[i + 1]
                r["waktu_obs"] = ocr_waktu_multi(gray, *x["tg"], a2 - 4, b2 + 4)
                r["waktu"] = r["waktu_obs"][0] if r["waktu_obs"] else ""
        elif bank == "bri":
            obs = ocr_multi(gray, ax[0], ax[1], a - 4, b + 4, "0123456789/: ", [(2.0, "bin"), (3.0, "g"), (3.0, "bin")])
            r["tanggal_obs"] = obs
            r["tanggal"] = obs[0] if obs else ""
        elif bank == "bsi":
            obs = []
            for sk in (2.0, 3.0):
                t = ocr_potong(gray, *x["tg"], top, bot, psm=6, wl="0123456789-. ", skala=sk, lang="eng")
                if t and t not in obs:
                    obs.append(t)
            r["tanggal_obs"] = obs
            r["tanggal"] = obs[0] if obs else ""
        else:   # bca: hanya tanggal-bulan
            r["tanggal"] = kls[i][2]
        for kk in L["teks"]:
            r[{"ket": "keterangan"}[kk]] = ocr_potong(gray, *x[kk], top, bot, psm=6)
        for kk, wl in L["angka"].items():
            g = garis_utama(gray, *x[kk], top, bot)
            obs = ocr_multi(gray, *x[kk], g[0] - 4, g[1] + 4, wl) if g else []
            r[kk] = obs[0] if obs else ""
            r[kk + "_obs"] = obs
        baris.append(r)
    return baris, dict(header=True, sudut=sudut, h=h, gray=gray, words=w, y_header=y_hdr)


def _potong_kaki(gray, x, pita, tops, faktor=1.3):
    """Batas bawah baris terakhir: berhenti di celah kosong besar (sebelum teks kaki halaman)."""
    top, bot = pita
    pitch = float(np.median(np.diff(tops))) if len(tops) > 1 else 60.0
    kiri = min(v[0] for v in x.values())
    garis = garis_teks(gray, kiri, gray.shape[1] - 5, top, bot, pecah=False)
    if not garis:
        return bot
    akhir = garis[0][1]
    for a, b in garis[1:]:
        if a - akhir > faktor * pitch:
            break
        akhir = b
    return min(bot, akhir + 8)


def teks_halaman(gray, y0=0, y1=None, psm=6, skala=1.5):
    """OCR sebagian halaman (untuk meta/ringkasan)."""
    reg = gray[int(y0):(int(y1) if y1 else None)]
    reg = cv2.resize(reg, None, fx=skala, fy=skala, interpolation=cv2.INTER_CUBIC)
    return _ocr_text(reg, lang=LANG, psm=psm)
