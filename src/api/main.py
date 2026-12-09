"""
SIREKON Backend API — FastAPI (Unified Backend)

Pipeline Integrasi:
  Upload PDF Mutasi -> Ekstraksi Tabel (Arya) -> NLP Feature/Confidence 0.72 (Abror) -> KB Engine Forward Chaining ke ERP (Mario) -> 3 Status UI (Auto Match, Suggestion, Not Found) -> Feedback Loop

Endpoints:
  POST /api/reconcile-pdf              Upload PDF mutasi & rekonsiliasi end-to-end
  POST /api/reconcile-transactions     Proses JSON transaksi (kompatibilitas frontend)
  POST /api/rekonsiliasi               Proses JSON batch transaksi (Forward Chaining ulang setelah koreksi)
  GET  /api/demo-data                  Sampel data simulasi rekonsiliasi
  GET  /api/coa                        Daftar akun Chart of Accounts (CoA) ERP untuk pencocokan manual
  GET  /api/health                     Status kesehatan sistem & kesiapan modul
  GET  /api/stats                      Statistik rekonsiliasi & coverage live
  GET  /api/transaksi                  Daftar transaksi tersimpan di database
  GET  /api/transaksi/{id}             Detail transaksi
  POST /api/transaksi/{id}/konfirmasi  Konfirmasi rekomendasi / simpan pencocokan manual (feedback loop)
  POST /api/transaksi/{id}/tolak       Tolak & koreksi rekomendasi (feedback loop)
  GET  /api/tree/{type}                Ambil hierarki tree nodes
"""

import os
import sys
import hashlib
import shutil
import tempfile
import logging
from pathlib import Path
from typing import Optional, List, Dict, Any
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent.parent
for p in (ROOT, ROOT / "src", ROOT / "table_recognition"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from api.db import get_supabase, CLIENT_ID
from api.service import (
    proses_transaksi_batch,
    get_tree_nodes,
    get_statistik,
    get_nlp_model,
    reload_nlp_model,
    get_daftar_coa,
)
from knowledge_base.coa import coa_nama
from knowledge_base.kb_engine import get_engine

# ERP API Client untuk POST payment balik ke ERP setelah konfirmasi
try:
    from knowledge_base.erp.api_client import erp_client
    from knowledge_base.erp.erp_idempiere import (
        CHARGE_MAP, CHARGE_VARIANTS, CHARGE_COA_MAP, BANK_ACCOUNT_MAP,
        DOCTYPE_AR_RECEIPT, DOCTYPE_AP_PAYMENT, BP_SW_INTERNAL,
    )
    ERP_POST_AVAILABLE = True
except ImportError:
    CHARGE_MAP = {}
    CHARGE_VARIANTS = {}
    CHARGE_COA_MAP = {}
    BANK_ACCOUNT_MAP = {}
    DOCTYPE_AR_RECEIPT = 1000008
    DOCTYPE_AP_PAYMENT = 1000009
    BP_SW_INTERNAL = 1000079
    ERP_POST_AVAILABLE = False

# NLP feedback learning (Pool 2 Abror) — retrain model saat user koreksi
try:
    from proses_json import catat_koreksi_tunggal
    NLP_FEEDBACK_AVAILABLE = True
except ImportError:
    try:
        from src.proses_json import catat_koreksi_tunggal
        NLP_FEEDBACK_AVAILABLE = True
    except ImportError:
        NLP_FEEDBACK_AVAILABLE = False

# Impor modul Table Recognition
try:
    from table_recognition.main import process_file as process_pdf_table
    from table_recognition.src.deduplicator import deduplicate_records
except ImportError:
    try:
        from main import process_file as process_pdf_table
        from src.deduplicator import deduplicate_records
    except ImportError:
        process_pdf_table = None
        deduplicate_records = None

logging.basicConfig(level=logging.INFO, format="%(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

app = FastAPI(
    title="SiRekon - Sistem Rekonsiliasi Bank API",
    description="Unified API: Ekstraksi Tabel -> NLP (Threshold 0.72) -> Knowledge Base (Forward Chaining ERP) -> 3 Status UI & Feedback Loop",
    version="1.0.0",
)

# Aktifkan CORS untuk Frontend React (Vite: 5173, Web: 3000, dll)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup_event():
    """Inisialisasi & pre-warm modul NLP (termasuk sinkronisasi koreksi dari Supabase nlp_feedback)."""
    try:
        model, _, _ = reload_nlp_model(retrain_from_supabase=True)
        if model:
            logger.info("Model NLP SVM & Vectorizer berhasil dimuat.")
    except Exception as e:
        logger.warning(f"Startup notice: {e}")


# ---- Pydantic Models ----

class TransaksiInput(BaseModel):
    tanggal: Optional[str] = "-"
    keterangan: str
    jenis: Optional[str] = "DB"  # "DB" atau "CR"
    debit: Optional[float] = 0.0
    kredit: Optional[float] = 0.0
    saldo: Optional[float] = 0.0
    mutasi: Optional[float] = 0.0
    sumber_file: Optional[str] = None


class BatchInput(BaseModel):
    transaksi: List[TransaksiInput]


class TransactionItem(BaseModel):
    """Format alternatif untuk kompatibilitas frontend."""
    tgl: Optional[str] = "-"
    tanggal: Optional[str] = "-"
    ket: Optional[str] = ""
    keterangan: Optional[str] = ""
    jenis: Optional[str] = "DB"
    debit: Optional[float] = 0.0
    kredit: Optional[float] = 0.0
    saldo: Optional[float] = 0.0
    mutasi: Optional[float] = 0.0


class KonfirmasiInput(BaseModel):
    kode_akun_baru: Optional[str] = None
    catatan: Optional[str] = None
    dikonfirmasi_oleh: Optional[str] = "user"
    # Field tambahan untuk Manual Review 3 Pola ERP (charge | invoice | bank_transfer)
    posting_mode: Optional[str] = None
    bp_id: Optional[int] = None
    bp_name: Optional[str] = None
    invoice_id: Optional[int] = None
    invoice_no: Optional[str] = None
    from_bank_id: Optional[int] = None
    to_bank_id: Optional[int] = None


class RevisiInput(BaseModel):
    catatan: Optional[str] = None
    direvisi_oleh: Optional[str] = "user"


# ---- Endpoints ----

@app.get("/")
def root():
    return {
        "status": "ok",
        "app": "SiRekon Unified API",
        "version": "1.0.0",
    }


@app.get("/api/health")
def health_check():
    model, threshold, _ = get_nlp_model()

    erp_mode = "NOT_AVAILABLE"
    try:
        from knowledge_base.erp.api_client import erp_client
        erp_mode = "LIVE" if erp_client.is_live else "MOCK"
    except Exception:
        pass

    try:
        import cv2 as _cv2  # noqa: F401
        cv2_ok = True
    except ImportError:
        cv2_ok = False

    try:
        import pymupdf as _pymupdf  # noqa: F401
        fitz_ok = True
    except ImportError:
        try:
            import fitz as _fitz  # noqa: F401
            fitz_ok = True
        except ImportError:
            fitz_ok = False

    try:
        import tesserocr as _tesserocr  # noqa: F401
        tesserocr_ok = True
    except ImportError:
        tesserocr_ok = False

    tesseract_cli_ok = bool(shutil.which("tesseract"))
    poppler_cli_ok = bool(shutil.which("pdftoppm"))

    return {
        "status": "healthy",
        "model_loaded": model is not None,
        "nlp_threshold": threshold,
        "table_module": process_pdf_table is not None,
        "ocr_dependencies": {
            "cv2": cv2_ok,
            "pymupdf": fitz_ok,
            "tesserocr": tesserocr_ok,
            "tesseract": tesserocr_ok or tesseract_cli_ok,
            "poppler": fitz_ok or poppler_cli_ok,
            "ocr_ready": cv2_ok and (fitz_ok or poppler_cli_ok) and (tesserocr_ok or tesseract_cli_ok),
        },
        "supabase_connected": True,
        "erp_mode": erp_mode,
        "erp_base_url": os.getenv("ERP_BASE_URL", ""),
    }


@app.get("/api/coa")
def list_coa():
    """Mengambil daftar lengkap akun CoA ERP mitra untuk pencocokan manual di UI."""
    coa_list = get_daftar_coa()
    return {
        "total": len(coa_list),
        "coa": coa_list,
    }


@app.get("/api/erp/partners")
def list_erp_partners(q: Optional[str] = None, partner_type: Optional[str] = None):
    """
    Mengambil daftar Business Partner (Customer & Vendor) dari ERP iDempiere
    (atau fallback ke master rekanan lokal jika ERP offline) untuk pencocokan manual.
    """
    erp_mode = "OFFLINE"
    normalized: List[Dict[str, Any]] = []
    seen_keys = set()

    if ERP_POST_AVAILABLE:
        erp_mode = "LIVE" if erp_client.is_live else "OFFLINE"
        raw = erp_client.get_partners(name_contains=q if (q and erp_client.is_live) else None)

        def _add_partner(item: Any, default_cust: bool, default_vend: bool):
            if isinstance(item, dict):
                pid = item.get("id") or item.get("C_BPartner_ID")
                name = str(item.get("Name") or item.get("name") or "").strip()
                code = str(item.get("Value") or item.get("code") or "").strip()
                is_cust = bool(item.get("IsCustomer", default_cust))
                is_vend = bool(item.get("IsVendor", default_vend))
            else:
                pid = None
                name = str(item).strip()
                code = ""
                is_cust = default_cust
                is_vend = default_vend

            if not name:
                return
            key = (pid, name.upper())
            if key in seen_keys:
                # Merge flags jika rekanan muncul di kedua daftar
                for existing in normalized:
                    if (existing["id"], existing["name"].upper()) == key:
                        existing["is_customer"] = existing["is_customer"] or is_cust
                        existing["is_vendor"] = existing["is_vendor"] or is_vend
                return
            seen_keys.add(key)
            normalized.append({
                "id": pid,
                "name": name,
                "code": code,
                "is_customer": is_cust,
                "is_vendor": is_vend,
            })

        for c in raw.get("customers", []):
            _add_partner(c, default_cust=True, default_vend=False)
        for v in raw.get("vendors", []):
            _add_partner(v, default_cust=False, default_vend=True)

    # Filter client-side (berguna saat offline atau query tambahan)
    if q:
        ql = q.strip().lower()
        normalized = [
            p for p in normalized
            if ql in p["name"].lower() or ql in (p["code"] or "").lower()
        ]
    if partner_type == "customer":
        normalized = [p for p in normalized if p["is_customer"]]
    elif partner_type == "vendor":
        normalized = [p for p in normalized if p["is_vendor"]]

    normalized.sort(key=lambda x: x["name"].lower())
    return {
        "erp_mode": erp_mode,
        "total": len(normalized),
        "partners": normalized[:150],
    }


@app.get("/api/erp/invoices")
def list_erp_invoices(
    bp_name: Optional[str] = None,
    bp_id: Optional[int] = None,
    q: Optional[str] = None,
    invoice_type: Optional[str] = None,
):
    """
    Mengambil daftar Open Invoice (faktur belum lunas) dari ERP iDempiere
    untuk pencocokan manual di UI.
    """
    erp_mode = "OFFLINE"
    invoices: List[Dict[str, Any]] = []

    if ERP_POST_AVAILABLE:
        erp_mode = "LIVE" if erp_client.is_live else "OFFLINE"
        raw_invoices = erp_client.get_unpaid_invoices(bp_name=bp_name)
        for rec in raw_invoices:
            rec_bp_id = rec.get("_bp_id")
            if rec_bp_id is None:
                bp_obj = rec.get("C_BPartner_ID")
                rec_bp_id = bp_obj.get("id") if isinstance(bp_obj, dict) else bp_obj
            rec_bp_name = rec.get("_bp_name") or (
                rec.get("C_BPartner_ID", {}).get("identifier", "")
                if isinstance(rec.get("C_BPartner_ID"), dict)
                else ""
            )
            inv_id = rec.get("C_Invoice_ID") or rec.get("id")
            if isinstance(inv_id, dict):
                inv_id = inv_id.get("id")
            inv_no = str(rec.get("DocumentNo") or rec.get("invoice_no") or "").strip()
            is_sotrx = bool(rec.get("IsSOTrx", True))
            open_amt = float(rec.get("OpenAmt") or rec.get("GrandTotal") or rec.get("amount") or 0)
            grand_total = float(rec.get("GrandTotal") or open_amt)

            if bp_id is not None and rec_bp_id is not None and int(rec_bp_id) != int(bp_id):
                continue
            if invoice_type == "AR" and not is_sotrx:
                continue
            if invoice_type == "AP" and is_sotrx:
                continue
            if q:
                ql = q.strip().lower()
                if ql not in inv_no.lower() and ql not in str(rec_bp_name).lower():
                    continue

            invoices.append({
                "invoice_id": inv_id,
                "invoice_no": inv_no,
                "bp_id": rec_bp_id,
                "bp_name": rec_bp_name,
                "is_sotrx": is_sotrx,
                "type": "AR" if is_sotrx else "AP",
                "open_amt": open_amt,
                "grand_total": grand_total,
                "date_invoiced": str(rec.get("DateInvoiced") or "")[:10],
                "due_date": str(rec.get("DueDate") or rec.get("NetDueDate") or "")[:10],
                "kode_akun": "1.1.04.01" if is_sotrx else "2.1.01.01",
            })

    return {
        "erp_mode": erp_mode,
        "total": len(invoices),
        "invoices": invoices[:100],
    }


@app.get("/api/erp/bank-accounts")
def list_erp_bank_accounts():
    """Mengambil daftar rekening bank/kas di ERP untuk pola Bank Transfer."""
    erp_mode = "OFFLINE"
    accounts: List[Dict[str, Any]] = []

    if ERP_POST_AVAILABLE:
        erp_mode = "LIVE" if erp_client.is_live else "OFFLINE"
        raw = erp_client.get_bank_accounts()
        for rec in raw:
            bid = rec.get("id") or rec.get("C_BankAccount_ID")
            name = str(rec.get("Name") or rec.get("AccountNo") or rec.get("key") or f"Bank {bid}").strip()
            acc_no = str(rec.get("AccountNo") or "").strip()
            accounts.append({
                "id": bid,
                "name": name,
                "account_no": acc_no,
                "label": f"{name} ({acc_no})" if acc_no and acc_no != name else name,
            })

    if not accounts:
        accounts = [
            {"id": bid, "name": name, "account_no": name, "label": name}
            for name, bid in BANK_ACCOUNT_MAP.items()
        ]

    return {
        "erp_mode": erp_mode,
        "total": len(accounts),
        "bank_accounts": accounts,
    }


@app.post("/api/reconcile-pdf")
async def reconcile_pdf(file: UploadFile = File(...)):
    """
    Pipeline Rekonsiliasi End-to-End dari PDF:
    1. Simpan PDF mutasi sementara
    2. Ekstraksi tabel transaksi (Modul Table Recognition: Tanggal, Keterangan, Debit, Kredit, Saldo)
    3. Normalisasi & deduplikasi baris
    4. Klasifikasi cerdas (NLP Confidence 0.72 + KB Engine Forward Chaining ke ERP)
    5. Simpan transaksi ke database & sediakan UUID untuk Feedback Loop
    6. Return hasil komprehensif ke Frontend
    """
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Hanya file PDF yang didukung.")

    if not process_pdf_table:
        raise HTTPException(status_code=500, detail="Modul Table Recognition belum terpasang.")

    # Baca file dan hitung hash SHA-256 untuk deteksi duplikat
    file_bytes = await file.read()
    file_hash = hashlib.sha256(file_bytes).hexdigest()
    file_size = len(file_bytes)

    # Cek apakah dokumen sudah pernah diupload
    sb = get_supabase()
    try:
        existing = sb.table("dokumen_upload").select("id, nama_file, jumlah_transaksi, created_at") \
            .eq("client_id", CLIENT_ID).eq("file_hash", file_hash).execute()
        if existing.data and len(existing.data) > 0:
            doc = existing.data[0]
            raise HTTPException(
                status_code=409,
                detail=f"Dokumen ini sudah pernah diupload sebelumnya sebagai \"{doc['nama_file']}\" "
                       f"pada {doc['created_at'][:10]} ({doc['jumlah_transaksi']} transaksi). "
                       f"Upload dokumen yang berbeda untuk menghindari data redundan."
            )
    except HTTPException:
        raise
    except Exception as e:
        logger.warning(f"Cek duplikat dokumen dilewati: {e}")

    with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
        tmp.write(file_bytes)
        tmp_path = tmp.name

    try:
        result = process_pdf_table(tmp_path)
        # process_file() returns {"file", "bank", "status", "transaksi": [...], ...}
        if isinstance(result, dict):
            raw_records = result.get("transaksi", [])
            source_bank = result.get("bank", "")
            source_file = result.get("file", file.filename)
            for rec in raw_records:
                rec.setdefault("bank", source_bank)
                rec.setdefault("source_file", source_file)
        else:
            raw_records = result or []
        if deduplicate_records and raw_records:
            raw_records = deduplicate_records(raw_records)

        if not raw_records:
            masalah = result.get("masalah", []) if isinstance(result, dict) else []
            detail_msg = (
                f"Ekstraksi PDF gagal: {'; '.join(str(m) for m in masalah)}"
                if masalah
                else "Tidak ada baris transaksi yang berhasil diekstrak dari PDF ini. Pastikan format tabel sesuai standar bank."
            )
            return {
                "filename": file.filename,
                "total": 0,
                "message": detail_msg,
                "hasil": [],
                "data": [],
            }

        transaksi_list = []
        for row in raw_records:
            debit_val = float(str(row.get("debit", 0) or 0).replace(",", "").strip() or 0)
            kredit_val = float(str(row.get("kredit", 0) or 0).replace(",", "").strip() or 0)
            saldo_val = float(str(row.get("saldo", 0) or 0).replace(",", "").strip() or 0)

            if debit_val > 0:
                jenis = "DB"
                mutasi = debit_val
            elif kredit_val > 0:
                jenis = "CR"
                mutasi = kredit_val
            else:
                jenis = str(row.get("jenis") or "DB").upper()
                mutasi = float(str(row.get("mutasi", 0) or 0).replace(",", "").strip() or 0)
                if jenis == "DB":
                    debit_val = mutasi
                else:
                    kredit_val = mutasi

            keterangan = str(row.get("keterangan") or row.get("deskripsi") or row.get("uraian") or "")
            tanggal = str(row.get("waktu_transaksi") or row.get("tanggal") or row.get("tgl") or "-")

            transaksi_list.append({
                "tanggal": tanggal,
                "keterangan": keterangan,
                "jenis": jenis,
                "debit": debit_val,
                "kredit": kredit_val,
                "saldo": saldo_val,
                "mutasi": mutasi,
                "sumber_file": file.filename,
            })

        results = proses_transaksi_batch(transaksi_list)

        # Simpan record dokumen yang berhasil diproses
        try:
            sb.table("dokumen_upload").insert({
                "client_id": CLIENT_ID,
                "nama_file": file.filename,
                "file_hash": file_hash,
                "ukuran_byte": file_size,
                "jumlah_transaksi": len(results),
                "bank_terdeteksi": source_bank if isinstance(result, dict) else None,
            }).execute()
        except Exception as e:
            logger.warning(f"Simpan record dokumen dilewati: {e}")

        return {
            "filename": file.filename,
            "total": len(results),
            "hasil": results,
            "data": results,
        }

    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass


@app.post("/api/reconcile-transactions")
def reconcile_transactions(transactions: List[TransactionItem]):
    """Memproses daftar transaksi mentah JSON melalui pipeline NLP + KB Engine."""
    tx_list = []
    for tx in transactions:
        ket = tx.keterangan or tx.ket or ""
        tgl = tx.tanggal if tx.tanggal and tx.tanggal != "-" else (tx.tgl or "-")
        tx_list.append({
            "tanggal": tgl,
            "keterangan": ket,
            "jenis": tx.jenis or "DB",
            "debit": tx.debit or 0.0,
            "kredit": tx.kredit or 0.0,
            "saldo": tx.saldo or 0.0,
            "mutasi": tx.mutasi or 0.0,
        })
    results = proses_transaksi_batch(tx_list)
    return {
        "total": len(results),
        "hasil": results,
        "data": results,
    }


@app.post("/api/rekonsiliasi")
def rekonsiliasi(batch: BatchInput):
    """Endpoint batch rekonsiliasi standar (mendukung re-evaluasi Forward Chaining setelah koreksi keterangan)."""
    results = proses_transaksi_batch(
        [t.model_dump() for t in batch.transaksi]
    )
    return {
        "total": len(results),
        "hasil": results,
        "data": results,
    }


@app.get("/api/demo-data")
def get_demo_data():
    """Mengembalikan data simulasi transaksi dengan 5 kolom standar yang diproses via pipeline penuh."""
    contoh_transaksi = [
        {
            "tanggal": "2023-01-02",
            "keterangan": "transfer gaji karyawan kantor pusat",
            "jenis": "DB",
            "debit": 25000000.0,
            "kredit": 0.0,
            "saldo": 475000000.0,
            "mutasi": 25000000.0,
        },
        {
            "tanggal": "2023-01-02",
            "keterangan": "pembayaran bensin pertamina operasional sales",
            "jenis": "DB",
            "debit": 350000.0,
            "kredit": 0.0,
            "saldo": 474650000.0,
            "mutasi": 350000.0,
        },
        {
            "tanggal": "2023-01-03",
            "keterangan": "TRSF E-BANKING 89000/BPJS TK",
            "jenis": "DB",
            "debit": 16561371.0,
            "kredit": 0.0,
            "saldo": 458088629.0,
            "mutasi": 16561371.0,
        },
        {
            "tanggal": "2023-01-04",
            "keterangan": "BYR VIA E-BANKING PENERIMAAN NEGARA",
            "jenis": "DB",
            "debit": 14978282.0,
            "kredit": 0.0,
            "saldo": 443110347.0,
            "mutasi": 14978282.0,
        },
        {
            "tanggal": "2023-01-04",
            "keterangan": "BYR VIA E-BANKING 0860 PLN JATIM DARBE JAYA ABADI P",
            "jenis": "DB",
            "debit": 1694321.0,
            "kredit": 0.0,
            "saldo": 441416026.0,
            "mutasi": 1694321.0,
        },
        {
            "tanggal": "2023-01-05",
            "keterangan": "SWITCHING TRANSFER DR 008 PANCA BERSAUDARA",
            "jenis": "CR",
            "debit": 0.0,
            "kredit": 50000000.0,
            "saldo": 491416026.0,
            "mutasi": 50000000.0,
        },
        {
            "tanggal": "2023-01-05",
            "keterangan": "SWITCHING TRANSFER KE 009 SENTOT PRABOWO",
            "jenis": "DB",
            "debit": 15000000.0,
            "kredit": 0.0,
            "saldo": 476416026.0,
            "mutasi": 15000000.0,
        },
        {
            "tanggal": "2023-01-06",
            "keterangan": "TRSF E-BANKING CIOMAS ADISATWA",
            "jenis": "DB",
            "debit": 580075045.0,
            "kredit": 0.0,
            "saldo": 196340981.0,
            "mutasi": 580075045.0,
        },
        {
            "tanggal": "2023-01-06",
            "keterangan": "TRSF E-BANKING AMERTHA JAYA",
            "jenis": "CR",
            "debit": 0.0,
            "kredit": 595075045.0,
            "saldo": 791416026.0,
            "mutasi": 595075045.0,
        },
        {
            "tanggal": "2023-01-07",
            "keterangan": "pembayaran sewa gedung kantor",
            "jenis": "DB",
            "debit": 15000000.0,
            "kredit": 0.0,
            "saldo": 776416026.0,
            "mutasi": 15000000.0,
        },
        {
            "tanggal": "2023-01-08",
            "keterangan": "REF TXN 99823 ANOMALI TANPA KETERANGAN",
            "jenis": "DB",
            "debit": 100000.0,
            "kredit": 0.0,
            "saldo": 776316026.0,
            "mutasi": 100000.0,
        },
    ]
    results = proses_transaksi_batch(contoh_transaksi)
    return {
        "total": len(results),
        "hasil": results,
        "data": results,
    }


@app.get("/api/transaksi")
def list_transaksi(status: Optional[str] = None, limit: int = 100):
    """Ambil daftar transaksi tersimpan dari database Supabase."""
    sb = get_supabase()
    query = sb.table("transaksi").select("*").eq("client_id", CLIENT_ID).order("created_at", desc=True).limit(limit)
    if status:
        if status == "not_found":
            status = "manual"
        query = query.eq("status", status)
    res = query.execute()
    return {"total": len(res.data), "transaksi": res.data}


@app.get("/api/transaksi/{transaksi_id}")
def get_transaksi(transaksi_id: str):
    """Detail satu transaksi."""
    sb = get_supabase()
    res = sb.table("transaksi").select("*").eq("id", transaksi_id).execute()
    if not res.data:
        raise HTTPException(status_code=404, detail="Transaksi tidak ditemukan")
    return res.data[0]


def _resolve_charge_from_coa(kode_akun: Optional[str], jenis: Optional[str] = None) -> Optional[int]:
    """Petakan kode akun CoA ERP (termasuk 18 akun granular konfirmasi Avolut) ke C_Charge_ID ERP iDempiere."""
    if not kode_akun or not ERP_POST_AVAILABLE:
        return None

    kode = kode_akun.strip()
    jenis_up = str(jenis or "").upper()

    # 1. Kode akun granular konfirmasi Avolut (3 Des 2026) & sub-varian pajak/uang muka/pinjaman
    if kode == "7.3.01.14":
        return 1000014 if jenis_up == "CR" else 1000015  # BANK_INTEREST (CR) vs BANK_INTEREST_TAX (DB)

    variant_coa_map = {
        "1.1.04.02": 1000012,  # LOAN_INTERCO_RETURN
        "1.1.08.08": 1000015,  # BANK_INTEREST_TAX
        "1.1.08.09": 1000016,  # TAX_PPNM (fallback TAX_PPN Charge)
        "2.1.05.01": 1000016,  # TAX_PPN (PPN Keluaran)
        "2.1.04.01": 1000017,  # TAX_PPH21
        "2.1.04.03": 1000016,  # TAX_PPH15 (fallback TAX Charge)
        "2.1.04.04": 1000018,  # TAX_PPH23
        "2.1.04.05": 1000016,  # TAX_PPH26 (fallback TAX Charge)
        "2.1.04.06": 1000019,  # TAX_PPH4_2
        "2.1.04.07": 1000016,  # TAX_PPH29 (fallback TAX Charge)
        "1.1.08.07": 1000020,  # TAX_PPH25
        "1.1.09.03": 1000029,  # EMP_ADVANCE
        "7.3.01.10": 1000013,  # ADM -> BANK_CHARGE
        "7.3.01.11": 1000013,  # MTR -> BANK_CHARGE
        "7.3.01.12": 1000022,  # BPJSKES -> EMP_BENEFIT
        "7.3.01.13": 1000022,  # BPJSKET -> EMP_BENEFIT
        "7.3.01.15": 1000034,  # SEWA_CS -> RENT
        "7.3.01.16": 1000027,  # COLD_STORAGE -> OTHER_EXPENSE
        "7.3.01.17": 1000034,  # JASA_SEWA -> RENT
        "7.3.01.18": 1000013,  # SALDO_MIN -> BANK_CHARGE
    }
    if kode in variant_coa_map:
        return variant_coa_map[kode]

    # 2. Cocok persis dengan CHARGE_COA_MAP
    for label, coa in CHARGE_COA_MAP.items():
        if coa == kode and label in CHARGE_MAP:
            return CHARGE_MAP[label]

    # 3. Prefix kelompok akun beban/pendapatan (6.2.xx maupun 7.1.xx)
    prefix_to_label = [
        ("6.2.01", "SALARY"),
        ("7.1.01", "SALARY"),
        ("6.2.02", "EMP_BENEFIT"),
        ("7.1.02", "EMP_BENEFIT"),
        ("6.2.03", "TRAVEL"),
        ("7.1.03", "TRAVEL"),
        ("6.2.04", "TRANSPORT"),
        ("7.1.04", "TRANSPORT"),
        ("6.2.05", "UTILITIES"),
        ("7.1.05", "UTILITIES"),
        ("6.2.06", "COMMUNICATION"),
        ("7.1.06", "COMMUNICATION"),
        ("6.2.07", "OFFICE_GENERAL"),
        ("6.2.08", "OFFICE_GENERAL"),
        ("7.1.07", "OFFICE_GENERAL"),
        ("7.1.08", "OFFICE_GENERAL"),
        ("6.2.09", "INSURANCE"),
        ("7.1.09", "INSURANCE"),
        ("6.2.10", "RENT"),
        ("6.2.11", "RENT"),
        ("6.2.12", "RENT"),
        ("6.2.13", "RENT"),
        ("6.2.14", "RENT"),
        ("7.1.10", "RENT"),
        ("6.2.15", "REPAIR_MAINT"),
        ("7.1.15", "REPAIR_MAINT"),
        ("6.4.01", "OTHER_EXPENSE"),
        ("7.3.01", "OTHER_EXPENSE"),
        ("4.1.01", "REVENUE_OTHER"),
        ("2.2.01", "LOAN"),
        ("1.1.02.98", "INTERNAL_TRANSFER"),
        ("1.1.1.99", "CASH_DEPOSIT"),
        ("1.1.1.97", "PETTY_CASH"),
        ("1.1.05", "RECEIVABLE_CUSTOMER"),
    ]
    for prefix, label in prefix_to_label:
        if kode.startswith(prefix) and label in CHARGE_MAP:
            return CHARGE_MAP[label]

    return None


def _post_payment_to_erp(
    trx: Dict[str, Any],
    kode_akun: str,
    body: Optional[KonfirmasiInput] = None,
) -> tuple[Optional[Dict], Optional[str]]:
    """
    POST payment balik ke ERP iDempiere setelah user konfirmasi.
    Mendukung 3 pola:
      1. bank_transfer : From_C_BankAccount_ID -> To_C_BankAccount_ID
      2. invoice       : C_BPartner_ID + C_Invoice_ID (atau AR Unapplied jika CR tanpa invoice)
      3. charge        : C_Charge_ID (prioritas dari kode_akun manual user -> erp_target -> CHARGE_MAP)
    Return tuple (hasil_dict_or_None, error_message_or_None).
    """
    if not ERP_POST_AVAILABLE or not erp_client.is_live:
        return None, None

    # Cek duplikat: jangan post ulang jika sudah pernah di-post
    erp_payment_id = trx.get("erp_payment_id")
    if erp_payment_id:
        logger.info(f"Skip post ERP: transaksi sudah pernah di-post (payment_id={erp_payment_id})")
        return {"id": erp_payment_id, "already_posted": True}, None

    meta = trx.get("metadata") if isinstance(trx.get("metadata"), dict) else {}
    kategori = trx.get("kategori_nlp") or meta.get("kategori_nlp") or trx.get("label") or ""
    jenis = str(trx.get("jenis") or "DB").upper()
    nominal = float(trx.get("debit") or trx.get("kredit") or trx.get("mutasi") or 0)
    keterangan = trx.get("keterangan") or ""
    tanggal = str(trx.get("tanggal") or "")[:10] or None
    is_receipt = jenis == "CR"

    # Resolve rekening bank asal
    bank_name = str(trx.get("sumber_file") or "BCA").upper()
    for key in BANK_ACCOUNT_MAP:
        if key in bank_name:
            bank_name = key
            break
    bank_account_id = (
        (body.from_bank_id if body and body.from_bank_id else None)
        or BANK_ACCOUNT_MAP.get(bank_name, BANK_ACCOUNT_MAP.get("BCA", 1000002))
    )

    posting_mode = (body.posting_mode if body and body.posting_mode else None) or ""
    erp_target = trx.get("erp_target") or meta.get("erp_target") or {}
    invoice_id = (body.invoice_id if body and body.invoice_id else None) or trx.get("invoice_id") or meta.get("invoice_id")
    bp_id = (body.bp_id if body and body.bp_id else None) or erp_target.get("default_bpartner_id") or BP_SW_INTERNAL
    pola = erp_target.get("pola_posting") or ""

    # Tentukan charge_id jika bukan invoice-based
    charge_id = None
    if posting_mode == "invoice":
        if not invoice_id and is_receipt:
            # Customer Unapplied Receipt
            charge_id = CHARGE_MAP.get("RECEIVABLE_CUSTOMER", 1000009)
    else:
        charge_id = (
            _resolve_charge_from_coa(kode_akun, jenis)
            or erp_target.get("c_charge_id")
            or (CHARGE_MAP.get(kategori.upper()) if kategori else None)
        )

    is_bank_transfer = (
        posting_mode == "bank_transfer"
        or pola in ("bank_transfer", "bank_transfer_or_charge")
        or (kategori.upper() in ("INTERNAL_TRANSFER", "CASH_DEPOSIT") and not invoice_id and posting_mode != "invoice")
    )

    if not is_bank_transfer and not invoice_id and not charge_id:
        msg = f"Tidak ada invoice_id atau charge ERP yang terpetakan untuk akun '{kode_akun}'"
        logger.info(f"Skip post ERP: {msg}")
        return None, msg

    try:
        if is_bank_transfer:
            to_bank = (
                (body.to_bank_id if body and body.to_bank_id else None)
                or (
                    BANK_ACCOUNT_MAP.get("KAS", 1000001)
                    if kategori.upper() == "CASH_DEPOSIT"
                    else BANK_ACCOUNT_MAP.get("MANDIRI", 1000003)
                )
            )
            if to_bank == bank_account_id:
                return None, "Rekening asal dan tujuan transfer tidak boleh sama."
            result = erp_client.bank_transfer(
                from_bank_id=bank_account_id,
                to_bank_id=to_bank,
                amount=nominal,
                description=f"SIREKON {keterangan[:200]}",
                date_trx=tanggal,
                charge_id=charge_id or 1000010,
            )
        else:
            # Hitung OverUnderAmt untuk pembayaran sebagian/kelebihan bayar
            over_under = None
            if invoice_id:
                inv_open_amt = meta.get("invoice_open_amt") or meta.get("over_under_amt")
                if inv_open_amt is not None:
                    # over_under_amt sudah dihitung oleh match_invoice (OpenAmt - PayAmt)
                    over_under = float(inv_open_amt)
                elif trx.get("invoice_amount"):
                    # Fallback: hitung dari invoice_amount yang tersimpan
                    over_under = round(float(trx["invoice_amount"]) - nominal, 2)
                    if abs(over_under) < 1.0:
                        over_under = None  # Pembayaran penuh, tidak perlu OverUnderAmt

            result = erp_client.post_payment(
                is_receipt=is_receipt,
                amount=nominal,
                bank_account_id=bank_account_id,
                bp_id=bp_id,
                charge_id=charge_id if not invoice_id else None,
                invoice_id=invoice_id,
                description=f"SIREKON {keterangan[:200]}",
                date_trx=tanggal,
                over_under_amt=over_under,
            )
        logger.info(f"POST payment ERP berhasil: {result.get('id', result)}")
        return result, None
    except Exception as e:
        logger.error(f"POST payment ERP gagal: {e}")
        return None, str(e)


def _resolve_nama_akun_lengkap(kode_akun: str, default_nama: Optional[str] = None) -> str:
    """Mengambil format 'KODE - Nama Akun' dari CoA ERP."""
    if not kode_akun or kode_akun in ("CONFIRMED", "NOT_FOUND", "UNKNOWN", "-"):
        return default_nama or kode_akun
    try:
        nama = coa_nama(kode_akun)
        if nama:
            return f"{kode_akun} - {nama}"
    except Exception:
        pass
    return default_nama or kode_akun


@app.post("/api/transaksi/{transaksi_id}/konfirmasi")
def konfirmasi_transaksi(transaksi_id: str, body: KonfirmasiInput):
    """
    Feedback Loop: User menyetujui rekomendasi KB atau menetapkan pencocokan manual
    (3 pola: Akun CoA/Charge, Business Partner + Open Invoice, atau Transfer Bank).
    1. Update status transaksi menjadi 'confirmed' beserta metadata ERP
    2. Catat audit feedback ke feedback_log
    3. Perbarui frequency-based confidence di mapping_layer & NLP active learning
    4. POST payment / bank transfer ke ERP iDempiere jika mode LIVE
    """
    sb = get_supabase()

    res = sb.table("transaksi").select("*").eq("id", transaksi_id).execute()
    if not res.data:
        kode_final = body.kode_akun_baru or (
            "1.1.02.98" if body.posting_mode == "bank_transfer"
            else ("1.1.04.01" if body.invoice_id else "CONFIRMED")
        )
        return {
            "status": "confirmed",
            "transaksi_id": transaksi_id,
            "kode_akun": kode_final,
            "nama_akun": _resolve_nama_akun_lengkap(kode_final),
            "nama_pihak": body.bp_name,
            "invoice_no": body.invoice_no,
            "erp_posted": False,
            "erp_payment_id": None,
        }

    trx = res.data[0]
    jenis = str(trx.get("jenis") or "DB").upper()

    # Tentukan kode akun final berdasarkan mode pencocokan jika user belum mengisi kode eksplisit
    if body.kode_akun_baru:
        kode_akun_final = body.kode_akun_baru
    elif body.posting_mode == "bank_transfer":
        kode_akun_final = "1.1.02.98"
    elif body.posting_mode == "invoice":
        if jenis == "CR":
            kode_akun_final = "1.1.04.01" if body.invoice_id else "1.1.05.01"
        else:
            kode_akun_final = "2.1.01.01"
    else:
        kode_akun_final = trx.get("kode_akun_erp") or "CONFIRMED"

    nama_akun_final = _resolve_nama_akun_lengkap(kode_akun_final, trx.get("nama_akun"))

    # Gabungkan metadata baru (partner, invoice, transfer) ke metadata transaksi
    meta = dict(trx.get("metadata") or {}) if isinstance(trx.get("metadata"), dict) else {}
    if body.posting_mode:
        meta["posting_mode"] = body.posting_mode
    if body.bp_id is not None:
        meta["bp_id"] = body.bp_id
    if body.bp_name:
        meta["nama_pihak"] = body.bp_name
    if body.invoice_id is not None:
        meta["invoice_id"] = body.invoice_id
        meta["invoice_status"] = "MATCHED"
    if body.invoice_no:
        meta["invoice_no"] = body.invoice_no
    if body.from_bank_id is not None:
        meta["from_bank_id"] = body.from_bank_id
    if body.to_bank_id is not None:
        meta["to_bank_id"] = body.to_bank_id

    # 1. Jalankan Feedback Loop & Kurasi Otomatis KB di Supabase (tree_nodes + mapping_layer)
    kb_learning: Dict[str, Any] = {}
    try:
        kb_learning = get_engine().catat_feedback_kb(
            keterangan=trx.get("keterangan") or "",
            jenis=jenis,
            kode_akun_final=kode_akun_final,
            nama_akun_final=nama_akun_final,
            konfirmasi=True,
            kategori_node_id_lama=trx.get("kategori_node_id"),
            mapping_id_lama=meta.get("mapping_id"),
            posting_mode=body.posting_mode,
            bp_name=body.bp_name,
        )
    except Exception as e:
        logger.warning(f"Kurasi feedback KB dilewati: {e}")

    if kb_learning.get("mapping_id"):
        meta["mapping_id"] = kb_learning["mapping_id"]

    # 2. Update status transaksi beserta relasi node hasil kurasi KB
    trx_update: Dict[str, Any] = {
        "status": "confirmed",
        "kode_akun_erp": kode_akun_final,
        "nama_akun": nama_akun_final,
        "metadata": meta,
        "dikonfirmasi_pada": "now()",
        "dikonfirmasi_oleh": body.dikonfirmasi_oleh or "user",
    }
    if kb_learning.get("kategori_node_id"):
        trx_update["kategori_node_id"] = kb_learning["kategori_node_id"]
    if kb_learning.get("perusahaan_node_id"):
        trx_update["vendor_customer_node_id"] = kb_learning["perusahaan_node_id"]
    if kb_learning.get("confidence_update") and kb_learning["confidence_update"].get("confidence") is not None:
        trx_update["kb_confidence"] = kb_learning["confidence_update"]["confidence"]

    sb.table("transaksi").update(trx_update).eq("id", transaksi_id).execute()

    # 3. Simpan feedback log lengkap dengan mapping_id
    try:
        aksi_type = "manual_input" if trx.get("status") == "manual" else "konfirmasi"
        catatan_parts = []
        if body.posting_mode:
            catatan_parts.append(f"mode={body.posting_mode}")
        if body.bp_name:
            catatan_parts.append(f"partner={body.bp_name}")
        if body.invoice_no:
            catatan_parts.append(f"invoice={body.invoice_no}")
        if kb_learning.get("pola_dipelajari"):
            catatan_parts.append(f"pola_baru={kb_learning['pola_dipelajari']}")
        if body.catatan:
            catatan_parts.append(body.catatan)
        catatan_gabungan = " | ".join(catatan_parts) if catatan_parts else None

        fb_payload: Dict[str, Any] = {
            "client_id": CLIENT_ID,
            "transaksi_id": transaksi_id,
            "aksi": aksi_type,
            "kode_akun_lama": trx.get("kode_akun_erp"),
            "kode_akun_baru": kode_akun_final,
            "catatan": catatan_gabungan,
        }
        if kb_learning.get("mapping_id"):
            fb_payload["mapping_id"] = kb_learning["mapping_id"]

        sb.table("feedback_log").insert(fb_payload).execute()
    except Exception as e:
        logger.warning(f"Catat feedback log dilewati: {e}")

    # 3b. Feedback ke NLP model (Pool 2) — simpan ke Supabase nlp_feedback, retrain SVM, lalu reload ke memori
    if NLP_FEEDBACK_AVAILABLE and kode_akun_final and kode_akun_final != trx.get("kode_akun_erp"):
        try:
            catat_koreksi_tunggal(
                keterangan=trx.get("keterangan") or "",
                jenis=jenis,
                label_baru=kode_akun_final,
                label_lama=meta.get("kategori_nlp") or trx.get("kategori_nlp") or "",
                confidence_lama=float(trx.get("nlp_confidence") or trx.get("confidence") or 0),
            )
            reload_nlp_model()
        except Exception as e:
            logger.warning(f"NLP feedback dilewati: {e}")

    # 4. POST payment / bank transfer balik ke ERP iDempiere
    trx["metadata"] = meta
    erp_result, erp_error = _post_payment_to_erp(trx, kode_akun_final, body)
    erp_payment_id = None
    if erp_result:
        erp_payment_id = erp_result.get("id") or erp_result.get("C_Payment_ID")
        if erp_payment_id:
            try:
                sb.table("transaksi").update({
                    "erp_payment_id": str(erp_payment_id),
                }).eq("id", transaksi_id).execute()
            except Exception as e:
                logger.warning(f"Gagal simpan erp_payment_id: {e}")

    return {
        "status": "confirmed",
        "transaksi_id": transaksi_id,
        "kode_akun": kode_akun_final,
        "nama_akun": nama_akun_final,
        "posting_mode": body.posting_mode or "charge",
        "nama_pihak": meta.get("nama_pihak"),
        "invoice_no": meta.get("invoice_no"),
        "invoice_id": meta.get("invoice_id"),
        "erp_posted": erp_payment_id is not None,
        "erp_payment_id": str(erp_payment_id) if erp_payment_id is not None else None,
        "erp_error": erp_error,
        "kb_learning": kb_learning,
    }


@app.post("/api/transaksi/{transaksi_id}/tolak")
def tolak_transaksi(transaksi_id: str, body: KonfirmasiInput):
    """
    Feedback Loop: User menolak rekomendasi KB & memasukkan koreksi akun ERP yang benar.
    1. Update status transaksi menjadi 'rejected' (atau ter-koreksi dengan kode akun baru)
    2. Catat audit feedback ke feedback_log
    3. Perbarui frequency-based confidence di mapping_layer (confidence turun)
    """
    sb = get_supabase()

    res = sb.table("transaksi").select("*").eq("id", transaksi_id).execute()
    if not res.data:
        kode_final = body.kode_akun_baru or "-"
        return {
            "status": "rejected",
            "transaksi_id": transaksi_id,
            "kode_akun": kode_final,
            "nama_akun": _resolve_nama_akun_lengkap(kode_final),
        }

    trx = res.data[0]
    jenis = str(trx.get("jenis") or ("CR" if float(trx.get("kredit") or 0) > 0 else "DB")).upper()
    meta = dict(trx.get("metadata") or {}) if isinstance(trx.get("metadata"), dict) else {}
    kode_akun_final = body.kode_akun_baru or trx.get("kode_akun_erp")
    nama_akun_final = _resolve_nama_akun_lengkap(kode_akun_final, trx.get("nama_akun"))

    # 1. Jalankan Feedback Loop KB: turunkan confidence aturan lama & pelajari pemetaan akun baru
    kb_learning: Dict[str, Any] = {}
    try:
        kb_learning = get_engine().catat_feedback_kb(
            keterangan=trx.get("keterangan") or "",
            jenis=jenis,
            kode_akun_final=body.kode_akun_baru,
            nama_akun_final=nama_akun_final,
            konfirmasi=False,
            kategori_node_id_lama=trx.get("kategori_node_id"),
            mapping_id_lama=meta.get("mapping_id"),
            posting_mode=body.posting_mode,
            bp_name=body.bp_name,
        )
    except Exception as e:
        logger.warning(f"Kurasi feedback KB (tolak) dilewati: {e}")

    if kb_learning.get("mapping_id"):
        meta["mapping_id"] = kb_learning["mapping_id"]

    # 2. Update status transaksi
    update_payload: Dict[str, Any] = {
        "status": "rejected",
        "metadata": meta,
        "dikonfirmasi_pada": "now()",
        "dikonfirmasi_oleh": body.dikonfirmasi_oleh or "user",
    }
    if body.kode_akun_baru:
        update_payload["kode_akun_erp"] = kode_akun_final
        update_payload["nama_akun"] = nama_akun_final
    if kb_learning.get("kategori_node_id"):
        update_payload["kategori_node_id"] = kb_learning["kategori_node_id"]
    if kb_learning.get("perusahaan_node_id"):
        update_payload["vendor_customer_node_id"] = kb_learning["perusahaan_node_id"]
    if kb_learning.get("confidence_update") and kb_learning["confidence_update"].get("confidence") is not None:
        update_payload["kb_confidence"] = kb_learning["confidence_update"]["confidence"]

    sb.table("transaksi").update(update_payload).eq("id", transaksi_id).execute()

    # 3. Simpan feedback log
    try:
        catatan_parts = []
        if kb_learning.get("pola_dipelajari"):
            catatan_parts.append(f"pola_baru={kb_learning['pola_dipelajari']}")
        if body.catatan:
            catatan_parts.append(body.catatan)
        fb_payload: Dict[str, Any] = {
            "client_id": CLIENT_ID,
            "transaksi_id": transaksi_id,
            "aksi": "tolak",
            "kode_akun_lama": trx.get("kode_akun_erp"),
            "kode_akun_baru": body.kode_akun_baru,
            "catatan": " | ".join(catatan_parts) if catatan_parts else None,
        }
        if kb_learning.get("mapping_id"):
            fb_payload["mapping_id"] = kb_learning["mapping_id"]
        sb.table("feedback_log").insert(fb_payload).execute()
    except Exception as e:
        logger.warning(f"Catat feedback log dilewati: {e}")

    # 3b. Feedback ke NLP model (Pool 2) — simpan ke Supabase nlp_feedback, retrain SVM, lalu reload ke memori
    if NLP_FEEDBACK_AVAILABLE and body.kode_akun_baru:
        try:
            catat_koreksi_tunggal(
                keterangan=trx.get("keterangan") or "",
                jenis=jenis,
                label_baru=body.kode_akun_baru,
                label_lama=meta.get("kategori_nlp") or trx.get("kategori_nlp") or "",
                confidence_lama=float(trx.get("nlp_confidence") or trx.get("confidence") or 0),
            )
            reload_nlp_model()
        except Exception as e:
            logger.warning(f"NLP feedback dilewati: {e}")

    return {
        "status": "rejected",
        "transaksi_id": transaksi_id,
        "kode_akun": kode_akun_final,
        "nama_akun": nama_akun_final,
        "kb_learning": kb_learning,
    }


@app.post("/api/transaksi/{transaksi_id}/revisi")
def revisi_transaksi(transaksi_id: str, body: RevisiInput):
    """
    Membuka kembali transaksi yang sudah dikonfirmasi/dikoreksi agar dapat direvisi:
    1. Jika transaksi sudah ter-posting ke ERP iDempiere (`erp_payment_id` ada) dan ERP mode LIVE,
       otomatis memanggil `erp_client.void_payment(payment_id)` (doc-action: VO) agar jurnal lama batal resmi.
    2. Mengembalikan status transaksi di Supabase ke status awal (`auto_match` / `suggestion` / `manual`),
       mengosongkan `erp_payment_id`, dan menyimpan riwayat void/revisi ke `metadata`.
    3. Mencatat jejak audit revisi di `feedback_log`.
    """
    sb = get_supabase()

    res = sb.table("transaksi").select("*").eq("id", transaksi_id).execute()
    if not res.data:
        raise HTTPException(status_code=404, detail="Transaksi tidak ditemukan")

    trx = res.data[0]
    meta = dict(trx.get("metadata") or {}) if isinstance(trx.get("metadata"), dict) else {}

    # 1. Void payment di ERP iDempiere jika sebelumnya sudah ter-posting
    old_erp_id = trx.get("erp_payment_id")
    erp_voided = False
    erp_void_error: Optional[str] = None

    if old_erp_id and ERP_POST_AVAILABLE and erp_client.is_live:
        try:
            erp_client.void_payment(int(old_erp_id))
            erp_voided = True
            logger.info(f"Void ERP payment berhasil: payment_id={old_erp_id}")
        except Exception as e:
            erp_void_error = str(e)
            logger.warning(f"Void ERP payment gagal (payment_id={old_erp_id}): {e}")

    # Simpan riwayat void & revisi di metadata
    voided_ids = list(meta.get("voided_erp_payment_ids") or [])
    if old_erp_id:
        voided_ids.append({
            "payment_id": str(old_erp_id),
            "voided_in_erp": erp_voided,
            "error": erp_void_error,
        })
    meta["voided_erp_payment_ids"] = voided_ids
    meta["revisi_count"] = int(meta.get("revisi_count") or 0) + 1
    meta["revisi_terakhir_oleh"] = body.direvisi_oleh or "user"
    if body.catatan:
        meta["catatan_revisi_terakhir"] = body.catatan

    # Tentukan status awal yang dikembalikan
    orig_ui = str(meta.get("status_ui") or "").lower()
    if orig_ui == "auto_match":
        restored_db = "auto_match"
        restored_ui = "auto_match"
    elif orig_ui == "suggestion":
        restored_db = "suggestion"
        restored_ui = "suggestion"
    else:
        restored_db = "manual"
        restored_ui = "not_found"

    # 2. Update transaksi di Supabase (kosongkan erp_payment_id agar bisa dipost ulang setelah revisi)
    update_payload: Dict[str, Any] = {
        "status": restored_db,
        "metadata": meta,
        "dikonfirmasi_pada": None,
        "dikonfirmasi_oleh": None,
    }
    if old_erp_id is not None:
        update_payload["erp_payment_id"] = None

    try:
        sb.table("transaksi").update(update_payload).eq("id", transaksi_id).execute()
    except Exception:
        # Fallback jika kolom erp_payment_id belum ada di tabel
        update_payload.pop("erp_payment_id", None)
        sb.table("transaksi").update(update_payload).eq("id", transaksi_id).execute()

    # 3. Catat audit revisi di feedback_log (gunakan aksi 'tolak' agar sesuai CHECK constraint PostgreSQL)
    try:
        catatan_parts = ["REVISI"]
        if old_erp_id:
            catatan_parts.append(
                f"void_erp=#{old_erp_id} ({'OK' if erp_voided else 'skip/err'})"
            )
        if body.catatan:
            catatan_parts.append(body.catatan)
        sb.table("feedback_log").insert({
            "client_id": CLIENT_ID,
            "transaksi_id": transaksi_id,
            "aksi": "tolak",
            "kode_akun_lama": trx.get("kode_akun_erp"),
            "kode_akun_baru": None,
            "catatan": " | ".join(catatan_parts),
        }).execute()
    except Exception as e:
        logger.warning(f"Catat feedback log revisi dilewati: {e}")

    return {
        "status": restored_ui,
        "status_db": restored_db,
        "transaksi_id": transaksi_id,
        "voided_payment_id": str(old_erp_id) if old_erp_id else None,
        "erp_voided": erp_voided,
        "erp_void_error": erp_void_error,
        "revisi_count": meta["revisi_count"],
    }


@app.get("/api/stats")
def stats():
    """Statistik live rekonsiliasi dan rasio coverage otomatis."""
    return get_statistik()


@app.get("/api/tree/{tree_type}")
def tree(tree_type: str):
    """Ambil hierarki tree nodes (kategori / perusahaan / invoice / pola)."""
    valid = ["kategori", "perusahaan", "invoice", "pola"]
    if tree_type not in valid:
        raise HTTPException(status_code=400, detail=f"tree_type harus salah satu dari: {valid}")
    nodes = get_tree_nodes(tree_type)
    return {"tree_type": tree_type, "total": len(nodes), "nodes": nodes}


def _update_confidence(kategori_node_id: str, konfirmasi: bool):
    """Update frequency-based confidence di mapping_layer (Persamaan 2.2 proposal TA)."""
    try:
        sb = get_supabase()
        mappings = sb.table("mapping_layer").select("*") \
            .eq("client_id", CLIENT_ID) \
            .eq("target_node_id", kategori_node_id) \
            .execute()

        for m in mappings.data:
            new_total = m["total_kemunculan"] + 1
            new_konfirmasi = m["jumlah_konfirmasi_benar"] + (1 if konfirmasi else 0)
            new_confidence = new_konfirmasi / new_total if new_total > 0 else 0.0

            sb.table("mapping_layer").update({
                "total_kemunculan": new_total,
                "jumlah_konfirmasi_benar": new_konfirmasi,
                "confidence": round(new_confidence, 4),
            }).eq("id", m["id"]).execute()
    except Exception as e:
        logger.warning(f"Update confidence dilewati: {e}")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.main:app", host="127.0.0.1", port=8000, reload=True)
