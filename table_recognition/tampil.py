"""Tampilan ringkas hasil evaluasi SiRekon (membaca evaluasi.json, results.json, transaksi.json).

Contoh:
  python tampil.py output\\dev --judul "DATA PENGEMBANGAN"
  python tampil.py output\\uji --judul "DATA UJI"
  python tampil.py output\\dev --bandingkan output\\uji
"""
import argparse
import json
import os
import sys

from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

KOLOM = ("waktu_transaksi", "debit", "kredit", "saldo")
NAMA_KOLOM = {"waktu_transaksi": "Waktu", "debit": "Debit", "kredit": "Kredit", "saldo": "Saldo"}


def _muat(folder, nama, wajib=False):
    path = os.path.join(folder, nama)
    if not os.path.exists(path):
        if wajib:
            sys.exit(f"Berkas tidak ditemukan: {path}")
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _warna(v):
    return "green" if v >= 0.95 else "yellow" if v >= 0.85 else "red"


def _skor(v, lebar=5):
    return Text(f"{v:.{lebar - 2}f}".rjust(lebar + 1), style=_warna(v))


def _status(s):
    return Text(s, style="green" if s == "OK" else "yellow")


def _persen(v):
    return f"{v:.3f}"


def tabel_per_file(ev, status):
    t = Table(title="Hasil per file", box=box.ROUNDED, header_style="bold cyan")
    for kol, rata in (("File", "left"), ("Bank", "left"), ("Status", "left"), ("Pred", "right"),
                      ("GT", "right"), ("P", "right"), ("R", "right"), ("F1", "right"), ("CER ket", "right")):
        t.add_column(kol, justify=rata)
    for nama, r in sorted(ev["per_file"].items()):
        t.add_row(nama, (r.get("bank_terdeteksi") or "-"), _status(status.get(nama, r.get("status_pipeline", "-"))),
                  str(r["n_prediksi"]), str(r["n_gt"]), _persen(r["precision"]), _persen(r["recall"]),
                  _skor(r["f1"], 5), _persen(r["cer_keterangan"]))
    return t


def tabel_per_bank(ev):
    t = Table(title="Ringkasan per bank", box=box.ROUNDED, header_style="bold cyan")
    for kol, rata in (("Bank", "left"), ("File", "right"), ("TP", "right"), ("FP", "right"), ("FN", "right"),
                      ("P", "right"), ("R", "right"), ("F1", "right"), ("CER ket", "right")):
        t.add_column(kol, justify=rata)

    def baris(nama, r, tebal=False):
        t.add_row(nama.upper(), str(r["n_file"]), str(r["tp"]), str(r["fp"]), str(r["fn"]),
                  _persen(r["precision"]), _persen(r["recall"]), _skor(r["f1"], 5), _persen(r["cer_keterangan"]),
                  style="bold" if tebal else None)

    for b, r in sorted(ev["per_bank"].items()):
        baris(b, r)
    t.add_section()
    baris("TOTAL", ev["total"], tebal=True)
    return t


def tabel_akurasi_kolom(ev):
    if "akurasi_kolom" not in ev["total"]:
        return None
    t = Table(title="Akurasi per kolom", box=box.ROUNDED, header_style="bold cyan")
    t.add_column("Bank")
    for k in KOLOM:
        t.add_column(NAMA_KOLOM[k], justify="right")
    for b, r in sorted(ev["per_bank"].items()):
        t.add_row(b.upper(), *[_skor(r["akurasi_kolom"][k], 5) for k in KOLOM])
    t.add_section()
    t.add_row("TOTAL", *[_skor(ev["total"]["akurasi_kolom"][k], 5) for k in KOLOM], style="bold")
    return t


def tabel_ocr_murni(ev):
    om = ev.get("ocr_murni")
    if not om:
        return None
    t = Table(title="OCR murni (A) vs setelah koreksi saldo (B)", box=box.ROUNDED, header_style="bold cyan")
    for kol, rata in (("Bank", "left"), ("F1 A", "right"), ("F1 B", "right"), ("Selisih", "right")):
        t.add_column(kol, justify=rata)
    for b, a in sorted(om["per_bank"].items()):
        f_b = ev["per_bank"][b]["f1"]
        t.add_row(b.upper(), _skor(a["f1"], 5), _skor(f_b, 5), f"{f_b - a['f1']:+.3f}")
    return t


def tabel_review(hasil, ev):
    t = Table(title="Perlu ditinjau / dilewati", box=box.ROUNDED, header_style="bold cyan")
    t.add_column("File")
    t.add_column("Keterangan", overflow="fold")
    ada = False
    for h in hasil or []:
        if h.get("status") != "OK":
            alasan = "; ".join((h.get("masalah") or []) + (h.get("catatan") or [])) or "-"
            t.add_row(os.path.splitext(h["file"])[0], Text(f"{h['status']}: {alasan}", style="yellow"))
            ada = True
    for nama, alasan in sorted(ev.get("dilewati", {}).items()):
        t.add_row(nama, Text(f"DILEWATI (tidak dinilai): {alasan}", style="red"))
        ada = True
    return t if ada else None


def ringkas_dedup(hasil, unik):
    if hasil is None or unik is None:
        return None
    ok = [h for h in hasil if h.get("status") == "OK"]
    masuk = sum(len(h.get("transaksi") or []) for h in ok)
    return f"{len(ok)} file OK menghasilkan {masuk} transaksi; setelah dedup {len(unik)} unik ({masuk - len(unik)} duplikat dibuang)."


def tampil_satu(con, folder, judul):
    ev = _muat(folder, "evaluasi.json", wajib=True)
    hasil = _muat(folder, "results.json")
    unik = _muat(folder, "transaksi.json")
    status = {os.path.splitext(h["file"])[0]: h["status"] for h in hasil or []}
    n_ok = sum(1 for s in status.values() if s == "OK")
    info = f"File diproses: {len(status) or ev['total']['n_file']}   Dinilai: {ev['total']['n_file']}   OK: {n_ok}   Perlu review: {len(status) - n_ok}"
    con.print(Panel(Text(info), title=f"[bold]{judul}[/bold]", subtitle=folder, box=box.DOUBLE))
    con.print(tabel_per_file(ev, status))
    con.print(tabel_per_bank(ev))
    ak = tabel_akurasi_kolom(ev)
    if ak:
        con.print(ak)
    om = tabel_ocr_murni(ev)
    if om:
        con.print(om)
    rv = tabel_review(hasil, ev)
    if rv:
        con.print(rv)
    d = ringkas_dedup(hasil, unik)
    if d:
        con.print(Panel(d, title="Dedup", box=box.ROUNDED))


def tampil_banding(con, dir_a, dir_b, nama_a="Pengembangan", nama_b="Uji"):
    a, b = _muat(dir_a, "evaluasi.json", True), _muat(dir_b, "evaluasi.json", True)
    t = Table(title=f"F1 per bank: {nama_a} vs {nama_b}", box=box.ROUNDED, header_style="bold cyan")
    t.add_column("Bank")
    for n in (nama_a, nama_b):
        t.add_column(f"File {n}", justify="right")
        t.add_column(f"F1 {n}", justify="right")
    t.add_column("Selisih", justify="right")
    bank = sorted(set(a["per_bank"]) | set(b["per_bank"]))

    def sel(ra, rb):
        row = []
        for r in (ra, rb):
            row += [str(r["n_file"]), _skor(r["f1"], 5)] if r else ["-", "-"]
        row.append(f"{rb['f1'] - ra['f1']:+.3f}" if ra and rb else "-")
        return row

    for bk in bank:
        t.add_row(bk.upper(), *sel(a["per_bank"].get(bk), b["per_bank"].get(bk)))
    t.add_section()
    t.add_row("TOTAL", *sel(a["total"], b["total"]), style="bold")
    con.print(t)
    if "akurasi_kolom" in a["total"] and "akurasi_kolom" in b["total"]:
        t2 = Table(title="Akurasi per kolom (total)", box=box.ROUNDED, header_style="bold cyan")
        t2.add_column("Kolom")
        t2.add_column(nama_a, justify="right")
        t2.add_column(nama_b, justify="right")
        t2.add_column("Selisih", justify="right")
        for k in KOLOM:
            va, vb = a["total"]["akurasi_kolom"][k], b["total"]["akurasi_kolom"][k]
            t2.add_row(NAMA_KOLOM[k], _skor(va, 5), _skor(vb, 5), f"{vb - va:+.3f}")
        con.print(t2)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Tampilan hasil evaluasi SiRekon")
    ap.add_argument("folder", help="Folder output yang berisi evaluasi.json (hasil main.py --evaluate)")
    ap.add_argument("--judul", default="HASIL EVALUASI", help="Judul panel")
    ap.add_argument("--bandingkan", metavar="FOLDER2", help="Folder output kedua; tampilkan perbandingan F1 per bank")
    args = ap.parse_args()
    con = Console()
    if args.bandingkan:
        tampil_banding(con, args.folder, args.bandingkan)
    else:
        tampil_satu(con, args.folder, args.judul)


if __name__ == "__main__":
    main()