"""Prapemrosesan halaman scan/foto (BNI, Mandiri) dengan OpenCV.

Tujuan: teks hitam tetap gelap, latar berwarna (hijau-kuning, moire, bayangan) menjadi terang rata.
"""
import cv2
import numpy as np


def render_pages(pdf_path, dpi=200, max_lebar=2600):
    """PDF -> daftar gambar BGR (satu per halaman).

    Menggunakan PyMuPDF (fitz) sebagai renderer utama agar tidak bergantung pada
    binary Poppler eksternal, dengan fallback ke pdf2image jika fitz tidak tersedia.
    """
    out = []
    try:
        import pymupdf

        zoom = dpi / 72.0
        mat = pymupdf.Matrix(zoom, zoom)
        with pymupdf.open(pdf_path) as doc:
            for page in doc:
                pix = page.get_pixmap(matrix=mat, alpha=False)
                a = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
                a = cv2.cvtColor(a, cv2.COLOR_RGB2BGR)
                if a.shape[1] > max_lebar:  # halaman landscape lebar (BSI): perkecil agar OCR tetap cepat
                    f = max_lebar / a.shape[1]
                    a = cv2.resize(a, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
                out.append(a)
        return out
    except ImportError:
        pass

    from pdf2image import convert_from_path
    for p in convert_from_path(pdf_path, dpi=dpi):
        a = cv2.cvtColor(np.array(p), cv2.COLOR_RGB2BGR)
        if a.shape[1] > max_lebar:     # halaman landscape lebar (BSI): perkecil agar OCR tetap cepat
            f = max_lebar / a.shape[1]
            a = cv2.resize(a, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
        out.append(a)
    return out


def normalisasi(img_bgr):
    """Saluran maksimum (latar berwarna jadi terang, teks hitam tetap gelap) lalu
    pembagian terhadap estimasi latar (meratakan bayangan/pencahayaan). Hasil: uint8 gray."""
    g = img_bgr.max(axis=2)
    kecil = cv2.resize(g, None, fx=0.125, fy=0.125, interpolation=cv2.INTER_AREA)
    bg = cv2.medianBlur(kecil, 31)
    bg = cv2.resize(bg, (g.shape[1], g.shape[0]), interpolation=cv2.INTER_LINEAR)
    return cv2.divide(g, np.maximum(bg, 1), scale=255)


def estimasi_miring(gray, rentang=3.0, langkah=0.25):
    """Sudut kemiringan (derajat) dengan memaksimalkan variansi proyeksi horizontal."""
    kecil = cv2.resize(gray, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
    biner = (cv2.threshold(kecil, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1] > 0).astype(np.float32)
    h, w = biner.shape
    terbaik, skor_terbaik = 0.0, -1.0
    for a in np.arange(-rentang, rentang + 1e-6, langkah):
        m = cv2.getRotationMatrix2D((w / 2, h / 2), a, 1.0)
        r = cv2.warpAffine(biner, m, (w, h), flags=cv2.INTER_NEAREST)
        skor = float(np.var(r.sum(axis=1)))
        if skor > skor_terbaik:
            terbaik, skor_terbaik = a, skor
    return terbaik


def luruskan(gray, img_bgr=None, ambang=0.3):
    """Putar balik bila kemiringan > ambang derajat. Mengembalikan (gray, img_bgr, sudut)."""
    a = estimasi_miring(gray)
    if abs(a) <= ambang:
        return gray, img_bgr, 0.0
    h, w = gray.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), a, 1.0)
    g2 = cv2.warpAffine(gray, m, (w, h), flags=cv2.INTER_CUBIC, borderValue=255)
    i2 = None if img_bgr is None else cv2.warpAffine(img_bgr, m, (w, h), flags=cv2.INTER_CUBIC,
                                                      borderValue=(255, 255, 255))
    return g2, i2, a


def siapkan_halaman(img_bgr):
    """Pipeline prapemrosesan satu halaman -> (gray_normal, img_bgr_terluruskan, sudut)."""
    n = normalisasi(img_bgr)
    return luruskan(n, img_bgr)


def hapus_garis(gray, panjang=60):
    """Hapus garis tabel panjang (horizontal/vertikal) agar tidak mengganggu OCR sel."""
    inv = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]
    garis = np.zeros_like(inv)
    for k in (cv2.getStructuringElement(cv2.MORPH_RECT, (panjang, 1)),
              cv2.getStructuringElement(cv2.MORPH_RECT, (1, panjang))):
        garis = cv2.bitwise_or(garis, cv2.morphologyEx(inv, cv2.MORPH_OPEN, k))
    garis = cv2.dilate(garis, np.ones((3, 3), np.uint8))
    out = gray.copy()
    out[garis > 0] = 255
    return out
