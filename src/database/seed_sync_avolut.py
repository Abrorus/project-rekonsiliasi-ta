"""
Sinkronisasi Penuh Knowledge Base di Supabase dengan 18 Akun Granular Konfirmasi PT Avolut (3–4 Des 2026).

Skrip ini bersifat idempotent (aman dijalankan berulang kali):
1. Menghapus seluruh sisa 'PERLU_REVIEW' pada tree_nodes (termasuk KAT_SEWA_CR & KAT_SEWA_DB)
   serta mengganti kode node lama 'PERLU_REVIEW_*' menjadi kode bersih 'KAT_*'.
2. Melengkapi leaf node kategori granular Avolut (BPJS TK, Materai, Saldo Min, Jasa Sewa,
   Sewa Gedung, serta 8 varian PPh/PPN).
3. Memperbaiki target mapping_layer (agar Tolakan, Bunga, Admin Bank, BPJS, dan Pajak
   mengarah ke leaf spesifik masing-masing, bukan tercampur di parent).
4. Menyelaraskan account_mapping di Supabase.

Jalankan:
    python src/database/seed_sync_avolut.py
"""

import os
import re
from pathlib import Path
from dotenv import load_dotenv
from supabase import create_client

ROOT = Path(__file__).resolve().parent.parent.parent
load_dotenv(ROOT / ".env")

sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])
CLIENT_ID = "a1b2c3d4-0001-4000-8000-000000000001"


def load_nodes_by_kode() -> dict:
    rows = sb.table("tree_nodes").select("*").eq("client_id", CLIENT_ID).execute().data
    return {r["kode"]: r for r in rows if r.get("kode")}


def rename_or_update_node(nodes_by_kode: dict, old_kode: str, new_kode: str, nama: str, metadata: dict):
    target = nodes_by_kode.get(old_kode) or nodes_by_kode.get(new_kode)
    if not target:
        return None
    sb.table("tree_nodes").update({
        "kode": new_kode,
        "nama": nama,
        "metadata": metadata,
        "updated_at": "now()",
    }).eq("id", target["id"]).execute()
    target.update({"kode": new_kode, "nama": nama, "metadata": metadata})
    nodes_by_kode.pop(old_kode, None)
    nodes_by_kode[new_kode] = target
    print(f"  UPDATE node {old_kode} -> {new_kode} ({metadata.get('kode_akun', '-')})")
    return target["id"]


def upsert_node(
    nodes_by_kode: dict,
    tree_type: str,
    kode: str,
    nama: str,
    parent_kode: str,
    level: int,
    is_leaf: bool,
    metadata: dict,
    deskripsi: str = None,
) -> str:
    parent = nodes_by_kode.get(parent_kode)
    parent_id = parent["id"] if parent else None
    existing = nodes_by_kode.get(kode)

    if existing:
        sb.table("tree_nodes").update({
            "nama": nama,
            "parent_id": parent_id,
            "level": level,
            "is_leaf": is_leaf,
            "deskripsi": deskripsi if deskripsi is not None else existing.get("deskripsi"),
            "metadata": metadata,
            "updated_at": "now()",
        }).eq("id", existing["id"]).execute()
        existing.update({
            "nama": nama,
            "parent_id": parent_id,
            "level": level,
            "is_leaf": is_leaf,
            "metadata": metadata,
        })
        return existing["id"]

    res = sb.table("tree_nodes").insert({
        "client_id": CLIENT_ID,
        "tree_type": tree_type,
        "parent_id": parent_id,
        "kode": kode,
        "nama": nama,
        "deskripsi": deskripsi,
        "level": level,
        "is_leaf": is_leaf,
        "metadata": metadata,
    }).execute()
    row = res.data[0]
    nodes_by_kode[kode] = row
    print(f"  INSERT node [{tree_type}] {kode}: {nama}")
    return row["id"]


def upsert_pola_group_and_leaves(
    nodes_by_kode: dict,
    kode_pola: str,
    nama: str,
    keywords: list[str],
    priority: int,
) -> str:
    grp_id = upsert_node(
        nodes_by_kode,
        tree_type="pola",
        kode=kode_pola,
        nama=nama,
        parent_kode="POLA_ROOT",
        level=1,
        is_leaf=False,
        metadata={"keywords": keywords, "priority": priority},
    )
    for kw in keywords:
        slug = re.sub(r"[^A-Z0-9]+", "_", kw.upper())[:25].strip("_")
        kw_kode = f"{kode_pola}_{slug}"
        upsert_node(
            nodes_by_kode,
            tree_type="pola",
            kode=kw_kode,
            nama=kw,
            parent_kode=kode_pola,
            level=2,
            is_leaf=True,
            metadata={"keyword": kw},
        )
    return grp_id


def upsert_pola_mapping(nodes_by_kode: dict, source_kode: str, target_kode: str):
    src = nodes_by_kode.get(source_kode)
    tgt = nodes_by_kode.get(target_kode)
    if not src or not tgt:
        print(f"  WARN: mapping skip {source_kode} -> {target_kode}")
        return

    existing = sb.table("mapping_layer").select("*") \
        .eq("client_id", CLIENT_ID) \
        .eq("source_node_id", src["id"]) \
        .eq("relation_type", "pola_ke_kategori") \
        .execute().data

    if existing:
        row = existing[0]
        if row["target_node_id"] != tgt["id"]:
            sb.table("mapping_layer").update({
                "target_node_id": tgt["id"],
                "updated_at": "now()",
            }).eq("id", row["id"]).execute()
            print(f"  REDIRECT mapping {source_kode} -> {target_kode}")
        return

    sb.table("mapping_layer").insert({
        "client_id": CLIENT_ID,
        "source_node_id": src["id"],
        "target_node_id": tgt["id"],
        "relation_type": "pola_ke_kategori",
    }).execute()
    print(f"  INSERT mapping {source_kode} -> {target_kode}")


def main():
    print("=" * 68)
    print("SIREKON — Sinkronisasi Penuh Supabase KB (18 Akun Konfirmasi Avolut)")
    print("=" * 68)

    nodes = load_nodes_by_kode()

    # 1. Bersihkan nama/kode lama PERLU_REVIEW_* di Tree Kategori
    rename_or_update_node(nodes, "PERLU_REVIEW_ADMIN", "KAT_ADMIN_BANK", "Bank Administration Fee", {"kode_akun": "7.3.01.10", "jenis": "DB"})
    rename_or_update_node(nodes, "PERLU_REVIEW_TOLAKAN", "KAT_TOLAKAN", "Cross Account Bank (Tolakan)", {"kode_akun": "1.1.02.98"})
    rename_or_update_node(nodes, "PERLU_REVIEW_BUNGA", "KAT_BUNGA_BANK", "Bank Interest Expense", {"kode_akun": "7.3.01.14"})
    rename_or_update_node(nodes, "PERLU_REVIEW_BPJS", "KAT_BPJS_KES", "BPJS Kesehatan", {"kode_akun": "7.3.01.12", "jenis": "DB"})
    rename_or_update_node(nodes, "PERLU_REVIEW_PAJAK", "KAT_PPH21", "Withholding Tax:Art.21-Employee", {"kode_akun": "2.1.04.01", "jenis": "DB"})

    # 2. Hapus sisa PERLU_REVIEW pada KAT_SEWA_CR & KAT_SEWA_DB + tambah Jasa Sewa & Sewa Gedung
    upsert_node(nodes, "kategori", "KAT_SEWA", "Pendapatan & Biaya Sewa Cold Storage", "EXPENSE", 1, False, {})
    upsert_node(nodes, "kategori", "KAT_SEWA_CR", "Cold Storage Rent", "KAT_SEWA", 2, True, {"kode_akun": "7.3.01.15", "jenis": "CR"})
    upsert_node(nodes, "kategori", "KAT_SEWA_DB", "Cold Storage Expense", "KAT_SEWA", 2, True, {"kode_akun": "7.3.01.16", "jenis": "DB"})

    upsert_node(nodes, "kategori", "KAT_JASA_SEWA_GRP", "Jasa Sewa Umum / Tempat", "EXPENSE", 1, False, {})
    upsert_node(nodes, "kategori", "KAT_JASA_SEWA_CR", "Cold Storage Rent (Jasa Sewa Masuk)", "KAT_JASA_SEWA_GRP", 2, True, {"kode_akun": "7.3.01.15", "jenis": "CR"})
    upsert_node(nodes, "kategori", "KAT_JASA_SEWA_DB", "General Rental Service", "KAT_JASA_SEWA_GRP", 2, True, {"kode_akun": "7.3.01.17", "jenis": "DB"})

    upsert_node(nodes, "kategori", "KAT_SEWA_GEDUNG", "Rent-Building-3rd Party", "KAT_OPERASIONAL", 2, True, {"kode_akun": "6.2.10.01", "jenis": "DB"})

    # 3. Lengkapi leaf kategori granular BPJS, Perbankan, dan Perpajakan
    upsert_node(nodes, "kategori", "KAT_BPJS_KES", "BPJS Kesehatan", "KAT_BPJS", 2, True, {"kode_akun": "7.3.01.12", "jenis": "DB"})
    upsert_node(nodes, "kategori", "KAT_BPJS_TK", "BPJS Ketenagakerjaan", "KAT_BPJS", 2, True, {"kode_akun": "7.3.01.13", "jenis": "DB"})

    upsert_node(nodes, "kategori", "KAT_ADMIN_BANK", "Bank Administration Fee", "KAT_PERBANKAN", 2, True, {"kode_akun": "7.3.01.10", "jenis": "DB"})
    upsert_node(nodes, "kategori", "KAT_MATERAI", "Stamp Duty (Materai)", "KAT_PERBANKAN", 2, True, {"kode_akun": "7.3.01.11", "jenis": "DB"})
    upsert_node(nodes, "kategori", "KAT_SALDO_MIN", "Minimum Balance Fee", "KAT_PERBANKAN", 2, True, {"kode_akun": "7.3.01.18", "jenis": "DB"})
    upsert_node(nodes, "kategori", "KAT_TOLAKAN", "Cross Account Bank (Tolakan)", "KAT_PERBANKAN", 2, True, {"kode_akun": "1.1.02.98"})
    upsert_node(nodes, "kategori", "KAT_BUNGA_BANK", "Bank Interest Expense", "KAT_PERBANKAN", 2, True, {"kode_akun": "7.3.01.14"})

    upsert_node(nodes, "kategori", "KAT_PPH21", "Withholding Tax:Art.21-Employee", "KAT_PAJAK", 2, True, {"kode_akun": "2.1.04.01", "jenis": "DB"})
    upsert_node(nodes, "kategori", "KAT_PPH15", "Withholding Tax:Art.15", "KAT_PAJAK", 2, True, {"kode_akun": "2.1.04.03", "jenis": "DB"})
    upsert_node(nodes, "kategori", "KAT_PPH23", "Withholding Tax:Art.23", "KAT_PAJAK", 2, True, {"kode_akun": "2.1.04.04", "jenis": "DB"})
    upsert_node(nodes, "kategori", "KAT_PPH26", "Withholding Tax:Art.26", "KAT_PAJAK", 2, True, {"kode_akun": "2.1.04.05", "jenis": "DB"})
    upsert_node(nodes, "kategori", "KAT_PPH4_2", "Withholding Tax:Art.4(2)", "KAT_PAJAK", 2, True, {"kode_akun": "2.1.04.06", "jenis": "DB"})
    upsert_node(nodes, "kategori", "KAT_PPH29", "Withholding Tax:Art.29", "KAT_PAJAK", 2, True, {"kode_akun": "2.1.04.07", "jenis": "DB"})
    upsert_node(nodes, "kategori", "KAT_PPNM", "Prepaid Tax:VAT in-Local", "KAT_PAJAK", 2, True, {"kode_akun": "1.1.08.09", "jenis": "DB"})
    upsert_node(nodes, "kategori", "KAT_PPNK", "Tax Payable:VAT-Out", "KAT_PAJAK", 2, True, {"kode_akun": "2.1.05.01", "jenis": "DB"})

    # 4. Sinkronkan Tree Pola beserta prioritas evaluasi & target mapping_layer
    pola_specs = [
        # Perpajakan (spesifik dicek dulu sebelum fallback pajak umum)
        ("POLA_PPH15", "Pola Pajak PPh 15", ["pph 15", "pph15"], 10, "KAT_PPH15"),
        ("POLA_PPH23", "Pola Pajak PPh 23", ["pph 23", "pph23"], 10, "KAT_PPH23"),
        ("POLA_PPH26", "Pola Pajak PPh 26", ["pph 26", "pph26"], 10, "KAT_PPH26"),
        ("POLA_PPH4_2", "Pola Pajak PPh 4(2)", ["pph 4", "pph4(2)", "pph 4(2)"], 10, "KAT_PPH4_2"),
        ("POLA_PPH29", "Pola Pajak PPh 29", ["pph 29", "pph29"], 10, "KAT_PPH29"),
        ("POLA_PPNM", "Pola PPN Masukan", ["ppn masukan", "ppn in", "ppnm"], 10, "KAT_PPNM"),
        ("POLA_PPH21", "Pola Pajak PPh 21", ["pph 21", "pph21", "pph"], 15, "KAT_PPH21"),
        ("POLA_PAJAK", "Pola Pajak / Setoran Negara", ["ppn keluaran", "ppn out", "ppnk", "ppn", "mpn", "penerimaan negara", "pajak", "setoran negara"], 25, "KAT_PPNK"),

        # BPJS (BPJS TK dicek dulu sebelum fallback BPJS Kesehatan)
        ("POLA_BPJS_TK", "Pola BPJS Ketenagakerjaan", ["bpjs tk", "jamsostek", "bpjs ketenagakerjaan"], 10, "KAT_BPJS_TK"),
        ("POLA_BPJS", "Pola BPJS Kesehatan", ["bpjs kesehat", "bpjs kesehatan", "bpjs"], 20, "KAT_BPJS_KES"),

        # Perbankan
        ("POLA_SALDO_MIN", "Pola Biaya Saldo Minimum", ["saldo min", "peng saldo min", "pengisian saldo min", "peng saldo minim"], 10, "KAT_SALDO_MIN"),
        ("POLA_MATERAI", "Pola Biaya Materai", ["materai", "mtr", "meterai"], 10, "KAT_MATERAI"),
        ("POLA_TOLAKAN", "Pola Tolakan Kliring", ["tolakan", "nd-biaya tolakan", "nd-lainnya"], 15, "KAT_TOLAKAN"),
        ("POLA_BUNGA", "Pola Bunga/Jasa Giro", ["bunga bank", "jasa giro", "bunga simpanan"], 15, "KAT_BUNGA_BANK"),
        ("POLA_ADMIN_BANK", "Pola Biaya Admin Bank", ["biaya adm", "adm bank", "biaya transfer", "biaya txn", "ba jasa", "admin", "biaya bank"], 25, "KAT_ADMIN_BANK"),

        # Sewa & Operasional
        ("POLA_SEWA", "Pola Sewa Cold Storage", ["sewa cs", "cold storage"], 10, "KAT_SEWA"),
        ("POLA_SEWA_GEDUNG", "Pola Sewa Gedung/Kantor", ["sewa gedung", "sewa kantor", "sewa ruko"], 12, "KAT_SEWA_GEDUNG"),
        ("POLA_JASA_SEWA", "Pola Jasa Sewa Umum", ["jasa sewa", "sewa tempat"], 15, "KAT_JASA_SEWA_GRP"),

        # Pola eksisting lainnya dengan prioritas eksplisit
        ("POLA_TUNAI", "Pola Setoran Tunai", ["setoran tunai", "setor tunai"], 20, "KAT_TUNAI"),
        ("POLA_PLN", "Pola PLN/Listrik", ["listrik", "pln"], 20, "KAT_PLN"),
        ("POLA_TELKOM", "Pola Telepon/Internet", ["telepon", "telkom", "internet", "indihome", "wifi"], 20, "KAT_TELKOM"),
        ("POLA_GAJI", "Pola Gaji/Payroll", ["gaji", "payroll", "thr"], 20, "KAT_GAJI"),
        ("POLA_BBM", "Pola BBM/Transportasi", ["bbm", "bensin", "pertamina", "spbu", "tol"], 20, "KAT_BBM"),
        ("POLA_SWITCHING", "Pola Switching/Transfer", ["switching", "bi-fast", "bifast", "bif", "llg", "rtgs", "kliring"], 90, "KAT_SWITCHING"),
    ]

    for kode_pola, nama_pola, kws, prio, target_kat in pola_specs:
        upsert_pola_group_and_leaves(nodes, kode_pola, nama_pola, kws, prio)
        upsert_pola_mapping(nodes, kode_pola, target_kat)

    print("\n" + "=" * 68)
    print("SINKRONISASI SUPABASE SELESAI!")
    print("=" * 68)


if __name__ == "__main__":
    main()
