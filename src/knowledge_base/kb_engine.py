"""
KB Engine — inference engine yang membaca tree + mapping dari Supabase.

Menggantikan hardcoded Python dict dengan data dinamis dari database.
Fallback ke hardcoded jika Supabase gagal dihubungi.
"""

import re
import time
from typing import Optional

# Fallback imports (hardcoded)
try:
    from knowledge_base.decision_tree_kb import klasifikasi_kb as _klasifikasi_hardcoded
    from knowledge_base.kategori_keuangan import KATEGORI as _KATEGORI_HARDCODED
    from knowledge_base.rekanan_resolver import (
        ekstrak_nama_rekanan, PREFIX_BANK, KATA_NOISE,
        JALUR_TRANSFER, _mengandung, _ada_jalur_transfer,
    )
except ImportError:
    from decision_tree_kb import klasifikasi_kb as _klasifikasi_hardcoded
    from kategori_keuangan import KATEGORI as _KATEGORI_HARDCODED
    from rekanan_resolver import (
        ekstrak_nama_rekanan, PREFIX_BANK, KATA_NOISE,
        JALUR_TRANSFER, _mengandung, _ada_jalur_transfer,
    )

try:
    from knowledge_base.api_client import erp_client
except ImportError:
    try:
        from src.knowledge_base.api_client import erp_client
    except ImportError:
        try:
            from api_client import erp_client
        except ImportError:
            erp_client = None

try:
    from knowledge_base.erp_idempiere import CHARGE_MAP, BANK_ACCOUNT_MAP
except ImportError:
    try:
        from src.knowledge_base.erp_idempiere import CHARGE_MAP, BANK_ACCOUNT_MAP
    except ImportError:
        try:
            from erp_idempiere import CHARGE_MAP, BANK_ACCOUNT_MAP
        except ImportError:
            CHARGE_MAP = {}
            BANK_ACCOUNT_MAP = {}


CACHE_TTL = 300  # 5 menit

# Ambang kematangan aturan Knowledge Base (terpisah dari threshold NLP 0.72)
# Aturan KB mempromosikan Suggestion -> Auto Match jika minimal sudah muncul KB_MIN_OCCURRENCES kali
# dengan rasio konfirmasi benar >= KB_CONFIDENCE_THRESHOLD (Persamaan 2.2).
KB_CONFIDENCE_THRESHOLD = 0.80
KB_MIN_OCCURRENCES = 3


def _cocok_keyword(keywords: list[str], teks_lower: str) -> bool:
    for kw in keywords:
        pola = r'(?<![a-z0-9])' + re.escape(kw.strip()) + r'(?![a-z0-9])'
        if re.search(pola, teks_lower):
            return True
    return False


def _normalisasi_jenis(jenis) -> Optional[str]:
    if not jenis:
        return None
    j = str(jenis).strip().upper()
    if j in ("CR", "KREDIT", "CASH_IN", "MASUK", "IN"):
        return "CR"
    if j in ("DB", "DEBIT", "CASH_OUT", "KELUAR", "OUT"):
        return "DB"
    return None


_FEEDBACK_STOPWORDS = {
    "trsf", "transfer", "ebanking", "e-banking", "switching", "bifast", "bi-fast",
    "bif", "llg", "rtgs", "kliring", "kbb", "cr", "db", "byr", "bayar", "pembayaran",
    "pemby", "pemindahbukuan", "via", "ke", "dr", "dari", "kepada", "untuk", "utk",
    "pt", "cv", "ud", "tbk", "bank", "bca", "mandiri", "bri", "bni", "bsi", "cimb",
    "ocbc", "permata", "danamon", "ref", "no", "txn", "tgl", "tanggal", "idr", "rp",
    "biaya", "uang", "dana", "transaksi", "mutasi", "rekening",
}


def _ekstrak_pola_feedback(keterangan: str) -> Optional[str]:
    """
    Ekstrak frasa pola spesifik dari keterangan mutasi bank untuk dipelajari KB.
    Mengembalikan string lowercase bersih (>= 4 huruf, maks 4 kata) atau None jika terlalu generik.
    """
    if not keterangan or not isinstance(keterangan, str):
        return None

    teks = keterangan.upper()
    for prefix in sorted(PREFIX_BANK, key=len, reverse=True):
        teks = teks.replace(prefix.upper(), " ")

    # Ganti pemisah slash/tanda baca dengan spasi, pertahankan huruf, angka, dan hyphen kata
    teks = re.sub(r"[^A-Z0-9\s-]", " ", teks)
    tokens_clean: list[str] = []

    for tok in teks.split():
        t = tok.strip("-")
        if not t:
            continue
        # Abaikan angka murni atau kode referensi alfanumerik (mis. WS95051, FTFVA, 0707)
        if re.fullmatch(r"[\d.,/-]+", t):
            continue
        if re.fullmatch(r"[A-Z0-9]{4,14}", t) and re.search(r"\d", t) and re.search(r"[A-Z]", t):
            continue
        t_low = t.lower()
        if len(t_low) <= 2 and t_low not in {"ac", "it", "hr", "pr", "atk"}:
            continue
        if t_low in _FEEDBACK_STOPWORDS:
            continue
        tokens_clean.append(t_low)

    if not tokens_clean:
        return None

    frasa = " ".join(tokens_clean[:4]).strip()
    if len(frasa.replace(" ", "")) < 4:
        return None
    return frasa


def _bersihkan_nama_rekanan_feedback(nama: str) -> str:
    """Normalisasi nama rekanan (hapus gelar badan usaha PT/CV di depan) agar konsisten dengan Tree Perusahaan."""
    if not nama:
        return ""
    n = re.sub(r"[^\w\s.]", " ", str(nama).upper())
    n = re.sub(r"^(PT\.?|CV\.?|UD\.?|TBK\.?)\s+", "", n.strip())
    n = re.sub(r"\s+(TBK\.?)$", "", n.strip())
    return " ".join(n.split()).strip()


class KBEngine:
    """
    Knowledge Base Engine yang membaca aturan dari Supabase.

    Data yang di-load:
    - Tree Pola: keyword patterns + mapping ke kategori
    - Tree Kategori: hierarki kategori + kode akun
    - Tree Perusahaan: vendor, customer, entitas internal
    - Mapping Layer: confidence cross-domain
    - Account Mapping: kode bank -> kode ERP
    """

    def __init__(self, supabase_client, client_id: str):
        self._sb = supabase_client
        self._client_id = client_id
        self._cache = {}
        self._cache_time = 0

    def _is_cache_valid(self) -> bool:
        return (time.time() - self._cache_time) < CACHE_TTL and bool(self._cache)

    def _load_all(self):
        """Load semua data KB dari Supabase, simpan di cache."""
        if self._is_cache_valid():
            return

        # Load semua tree nodes sekaligus
        res = self._sb.table("tree_nodes").select("*") \
            .eq("client_id", self._client_id) \
            .execute()
        all_nodes = res.data

        # Load mapping layer
        res_map = self._sb.table("mapping_layer").select("*") \
            .eq("client_id", self._client_id) \
            .execute()
        all_mappings = res_map.data

        # Load account mapping
        res_acc = self._sb.table("account_mapping").select("*") \
            .eq("client_id", self._client_id) \
            .execute()
        all_account_maps = res_acc.data

        # Index nodes by id and by tree_type
        nodes_by_id = {n["id"]: n for n in all_nodes}
        nodes_by_type = {}
        for n in all_nodes:
            nodes_by_type.setdefault(n["tree_type"], []).append(n)

        # Build pola rules: [{keywords, target_kategori_node_id, confidence}]
        pola_rules = self._build_pola_rules(
            nodes_by_type.get("pola", []),
            nodes_by_id,
            all_mappings,
        )

        # Build kategori lookup: node_id -> {kode, nama, kode_akun, jenis}
        kategori_lookup = self._build_kategori_lookup(
            nodes_by_type.get("kategori", [])
        )

        # Build perusahaan lists
        perusahaan = self._build_perusahaan(
            nodes_by_type.get("perusahaan", [])
        )

        # Build account mapping
        acc_mapping = {
            m["kode_transaksi_bank"]: {
                "kode_akun_erp": m["kode_akun_erp"],
                "nama_akun": m["nama_akun"],
                "bank": m.get("bank"),
            }
            for m in all_account_maps
        }

        self._cache = {
            "pola_rules": pola_rules,
            "kategori_lookup": kategori_lookup,
            "kategori_by_kode": {
                v["kode"]: {**v, "id": nid}
                for nid, v in kategori_lookup.items()
            },
            "perusahaan": perusahaan,
            "account_mapping": acc_mapping,
            "nodes_by_id": nodes_by_id,
            "mappings": all_mappings,
        }
        self._cache_time = time.time()

    def _build_pola_rules(self, pola_nodes, nodes_by_id, mappings):
        """
        Dari tree pola + mapping_layer, bangun daftar aturan:
        [{keywords, target_node_id, target_kode_akun, confidence, cabang_nama}]
        """
        # Index: pola group node_id -> mapping data
        mapping_by_source = {}
        for m in mappings:
            if m["relation_type"] == "pola_ke_kategori":
                mapping_by_source[m["source_node_id"]] = m

        # Ambil pola group nodes (level 1, bukan leaf)
        pola_groups = [n for n in pola_nodes if n["level"] == 1 and not n["is_leaf"]]

        rules = []
        for pg in pola_groups:
            meta = pg.get("metadata", {})
            keywords = meta.get("keywords", [])
            if not keywords:
                continue

            # Cari mapping ke kategori
            mapping = mapping_by_source.get(pg["id"])
            if not mapping:
                continue

            target_node_id = mapping["target_node_id"]
            confidence = mapping.get("confidence", 1.0)

            is_fb = str(pg.get("kode") or "").startswith("POLA_FB_") or meta.get("source") == "feedback_loop"
            default_prio = 90 if pg["kode"] == "POLA_SWITCHING" else (5 if is_fb else 30)
            prio = int(meta["priority"]) if "priority" in meta and meta["priority"] is not None else default_prio

            rules.append({
                "node_id": pg["id"],
                "mapping_id": mapping["id"],
                "kode": pg["kode"],
                "nama": pg["nama"],
                "keywords": keywords,
                "target_node_id": target_node_id,
                "confidence": confidence,
                "total_kemunculan": mapping.get("total_kemunculan", 0),
                "jumlah_konfirmasi_benar": mapping.get("jumlah_konfirmasi_benar", 0),
                "is_feedback": is_fb,
                "priority": prio,
            })

        # Urutkan berdasarkan prioritas eksplisit (spesifik < umum < switching), panjang keyword, lalu confidence
        rules.sort(
            key=lambda r: (
                r["priority"],
                -max((len(k) for k in r["keywords"]), default=0),
                -float(r.get("confidence") or 0.0),
            )
        )
        return rules

    def _build_kategori_lookup(self, kategori_nodes):
        """node_id -> {kode, nama, kode_akun, jenis, parent_id, level, is_leaf}"""
        lookup = {}
        for n in kategori_nodes:
            meta = n.get("metadata", {})
            lookup[n["id"]] = {
                "kode": n["kode"],
                "nama": n["nama"],
                "kode_akun": meta.get("kode_akun"),
                "jenis": meta.get("jenis"),
                "parent_id": n.get("parent_id"),
                "level": n["level"],
                "is_leaf": n["is_leaf"],
            }
        return lookup

    def _build_perusahaan(self, perusahaan_nodes):
        """Bangun daftar vendor, customer, internal dari tree perusahaan."""
        internal = []
        customers = []
        vendors = []

        for n in perusahaan_nodes:
            if n["level"] < 2:
                continue
            meta = n.get("metadata", {})
            tipe = meta.get("tipe")
            entry = {
                "nama": n["nama"],
                "kode_akun": meta.get("kode_akun"),
                "node_id": n["id"],
            }
            if tipe == "internal":
                internal.append(entry)
            elif tipe == "customer":
                customers.append(entry)
            elif tipe == "vendor":
                vendors.append(entry)

        return {
            "internal": internal,
            "customers": customers,
            "vendors": vendors,
        }

    def _traverse_bottom_up(self, start_node_id: Optional[str]) -> list[dict]:
        """
        Tree traversal bottom-up (leaf -> parent -> ... -> root) mengikuti rantai parent_id
        sesuai metode Forward Chaining di atas Decision Tree pada Proposal TA Bab 2.2.6 & 3.2.5.
        """
        if not start_node_id:
            return []

        nodes_by_id = self._cache.get("nodes_by_id", {})
        chain: list[dict] = []
        visited: set[str] = set()
        curr_id: Optional[str] = start_node_id

        while curr_id and curr_id not in visited:
            visited.add(curr_id)
            node = nodes_by_id.get(curr_id)
            if not node:
                break
            chain.append({
                "id": node["id"],
                "kode": node.get("kode"),
                "nama": node.get("nama"),
                "level": node.get("level"),
                "is_leaf": node.get("is_leaf"),
            })
            curr_id = node.get("parent_id")

        return chain

    def _find_leaf_kategori_id_by_coa(self, kode_akun: str, jenis_norm: Optional[str] = None) -> Optional[str]:
        """Cari leaf node ID pada Tree Kategori berdasarkan kode_akun (dan arah jenis CR/DB jika ada)."""
        if not kode_akun or kode_akun in ("UNKNOWN", "PERLU_REVIEW", "-"):
            return None
        kat = self._cache.get("kategori_lookup", {})
        fallback_id = None
        for nid, n in kat.items():
            if n.get("kode_akun") == kode_akun:
                if jenis_norm and n.get("jenis") == jenis_norm:
                    return nid
                if fallback_id is None:
                    fallback_id = nid
        return fallback_id

    def _match_pola_leaf_id(
        self,
        pola_group_id: Optional[str],
        teks_lower: str,
        teks_bersih_lower: Optional[str] = None,
    ) -> Optional[str]:
        """Temukan leaf node keyword spesifik (level 2) di bawah pola_group_id yang memicu kecocokan."""
        if not pola_group_id:
            return None
        nodes_by_id = self._cache.get("nodes_by_id", {})
        for nid, n in nodes_by_id.items():
            if n.get("tree_type") == "pola" and n.get("parent_id") == pola_group_id and n.get("is_leaf"):
                kw = (n.get("metadata") or {}).get("keyword") or n.get("nama")
                if kw and (
                    _cocok_keyword([str(kw).lower()], teks_lower)
                    or (teks_bersih_lower and _cocok_keyword([str(kw).lower()], teks_bersih_lower))
                ):
                    return nid
        return pola_group_id

    def _build_traversal_info(
        self,
        kat_leaf_id: Optional[str],
        source_leaf_id: Optional[str] = None,
    ) -> dict:
        """Susun metadata jejak penelusuran bottom-up (leaf -> parent -> root) pada Tree Pola/Perusahaan & Tree Kategori."""
        kat_chain = self._traverse_bottom_up(kat_leaf_id)
        src_chain = self._traverse_bottom_up(source_leaf_id)
        return {
            "kategori_leaf_id": kat_leaf_id,
            "traversal_kategori": kat_chain,
            "traversal_source": src_chain,
            "bottom_up_path": " -> ".join(str(n["nama"]) for n in kat_chain) if kat_chain else None,
            "hierarchy_path": " > ".join(str(n["nama"]) for n in reversed(kat_chain)) if kat_chain else None,
        }

    def _resolve_kode_akun(
        self,
        target_node_id: str,
        jenis_norm: Optional[str] = None,
    ) -> tuple[str, str, Optional[str]]:
        """
        Dari target kategori node_id, cari kode_akun beserta leaf_node_id-nya.
        Jika node sendiri punya kode_akun, pakai itu.
        Jika tidak (non-leaf), cari child leaf yang sesuai arah jenis (CR/DB) atau child pertama.
        Return (kode_akun, nama_akun, leaf_node_id).
        """
        kat = self._cache["kategori_lookup"]
        node = kat.get(target_node_id)
        if not node:
            return "UNKNOWN", "Unknown", None

        if node["kode_akun"]:
            return node["kode_akun"], node["nama"], target_node_id

        children = [
            (nid, n) for nid, n in kat.items()
            if n["parent_id"] == target_node_id and n["kode_akun"]
        ]
        if jenis_norm:
            for cid, c in children:
                if c.get("jenis") == jenis_norm:
                    return c["kode_akun"], c["nama"], cid
        if children:
            cid, c = children[0]
            return c["kode_akun"], c["nama"], cid

        return "UNKNOWN", node["nama"], target_node_id

    def klasifikasi(self, input_data, jenis=None, mutasi=None, nlp_output=None) -> dict:
        """
        Klasifikasi transaksi menggunakan data dari Supabase.
        Interface sama dengan klasifikasi_kb().
        Fallback ke hardcoded jika DB gagal.
        """
        try:
            self._load_all()
        except Exception:
            return _klasifikasi_hardcoded(input_data, jenis=jenis, mutasi=mutasi, nlp_output=nlp_output)

        # Parse input
        if isinstance(input_data, dict) or hasattr(input_data, 'get'):
            teks = str(input_data.get('keterangan', ''))
            if not jenis:
                jenis = input_data.get('jenis')
            if not mutasi:
                mutasi = input_data.get('mutasi') or input_data.get('debit') or input_data.get('kredit')
        else:
            teks = str(input_data)

        teks_lower = teks.lower()
        jenis_norm = _normalisasi_jenis(jenis)

        teks_bersih_lower = None
        if nlp_output and nlp_output.get("confidence_tinggi"):
            teks_bersih_lower = nlp_output.get("teks_bersih", "").lower()

        def _cek_kw(keywords):
            if _cocok_keyword(keywords, teks_lower):
                return True
            if teks_bersih_lower and _cocok_keyword(keywords, teks_bersih_lower):
                return True
            return False

        # ---- TAHAP 1: POLA MATCHING (dari DB) ----
        pola_rules = self._cache.get("pola_rules", [])
        for rule in pola_rules:
            if not _cek_kw(rule["keywords"]):
                continue

            target_node_id = rule["target_node_id"]
            kat = self._cache["kategori_lookup"].get(target_node_id, {})

            # Context rules: switching/transfer tergantung jenis CR/DB
            if kat.get("kode") in ("KAT_SWITCHING",):
                # Cari child dengan jenis yang sesuai
                kode_akun, nama_akun, kat_leaf_id = self._resolve_switching(jenis_norm)
            else:
                kode_akun, nama_akun, kat_leaf_id = self._resolve_kode_akun(target_node_id, jenis_norm)

            pola_leaf_id = self._match_pola_leaf_id(rule.get("node_id"), teks_lower, teks_bersih_lower)
            traversal_info = self._build_traversal_info(kat_leaf_id, pola_leaf_id)

            confidence_str = ""
            if (
                rule.get("total_kemunculan", 0) > 0
                and rule["confidence"] is not None
                and 0 < float(rule["confidence"]) < 1.0
            ):
                confidence_str = f", conf={rule['confidence']}"

            return {
                "teks_input": teks,
                "jenis": jenis_norm,
                "mutasi": mutasi,
                "kode_akun": kode_akun,
                "kategori_prediksi": f"{kode_akun} - {nama_akun}",
                "status": "KB_TEREALISASI",
                "metode": f"KB Engine ({rule['nama']}{confidence_str})",
                "kategori_node_id": target_node_id,
                "pola_node_id": rule.get("node_id"),
                "mapping_id": rule.get("mapping_id"),
                "mapping_relation": "pola_ke_kategori",
                "kb_confidence": float(rule.get("confidence") or 0.0),
                "kb_total_kemunculan": int(rule.get("total_kemunculan") or 0),
                "kb_konfirmasi_benar": int(rule.get("jumlah_konfirmasi_benar") or 0),
                **traversal_info,
            }

        # Aturan sewa gedung / kantor operasional (CoA 6.2.10.01 Rent-Building)
        if jenis_norm == "DB" and _cek_kw(["sewa gedung", "sewa kantor", "sewa ruko"]):
            kode_akun = "6.2.10.01"
            nama_akun = self._get_nama_akun(kode_akun)
            return {
                "teks_input": teks,
                "jenis": jenis_norm,
                "mutasi": mutasi,
                "kode_akun": kode_akun,
                "kategori_prediksi": f"{kode_akun} - {nama_akun}",
                "status": "KB_TEREALISASI",
                "metode": "KB Engine (Pola Sewa Gedung/Kantor)",
            }

        # ---- TAHAP 2: RESOLUSI REKANAN & INVOICE ERP ----
        rekanan_result = self._resolve_rekanan_db(teks, jenis_norm)

        # Cek pencocokan invoice ERP (Mock / Live Adapter)
        inv_match = None
        if erp_client:
            nama_pihak = rekanan_result.get("nama_pihak") if rekanan_result else ekstrak_nama_rekanan(teks)
            try:
                inv_match = erp_client.match_invoice(teks, nominal=mutasi, nama_rekanan=nama_pihak)
            except Exception:
                inv_match = None

        if rekanan_result:
            if inv_match:
                over_under = inv_match.get("over_under_amt", 0.0)
                is_partial = over_under and abs(over_under) >= 1.0
                rekanan_result["invoice_no"] = inv_match["invoice_no"]
                rekanan_result["invoice_id"] = inv_match.get("invoice_id")
                rekanan_result["invoice_status"] = "MATCHED"
                rekanan_result["invoice_amount"] = inv_match.get("amount")
                rekanan_result["over_under_amt"] = over_under
                rekanan_result["invoice_kriteria"] = inv_match["kriteria"]
                label_cicilan = "Sebagian" if is_partial else "Lunas"
                rekanan_result["metode"] = f"{rekanan_result['metode']} + Faktur ERP ({inv_match['invoice_no']} {label_cicilan})"
                # Jika saran invoice (pembayaran sebagian), ubah status jadi SUGGESTION
                if inv_match.get("status_rekonsiliasi") == "SUGGESTION":
                    rekanan_result["status"] = "KB_TEREALISASI"
                    rekanan_result["invoice_status"] = "SUGGESTION"
            return rekanan_result

        # Jika rekanan tidak di DB, tapi ada nomor invoice eksplisit di keterangan mutasi
        if inv_match:
            kode_akun = inv_match.get("kode_akun") or ("1.1.04.01" if jenis_norm == "CR" else "2.1.01.01")
            nama_akun = self._get_nama_akun(kode_akun)
            kat_leaf_id = self._find_leaf_kategori_id_by_coa(kode_akun, jenis_norm)
            over_under = inv_match.get("over_under_amt", 0.0)
            is_partial = over_under and abs(over_under) >= 1.0
            label_cicilan = "Sebagian" if is_partial else "Match"
            inv_status = "SUGGESTION" if inv_match.get("status_rekonsiliasi") == "SUGGESTION" else "MATCHED"
            return {
                "teks_input": teks,
                "jenis": jenis_norm,
                "mutasi": mutasi,
                "kode_akun": kode_akun,
                "kategori_prediksi": f"{kode_akun} - {nama_akun}",
                "nama_pihak": inv_match.get("partner_name"),
                "invoice_no": inv_match["invoice_no"],
                "invoice_id": inv_match.get("invoice_id"),
                "invoice_status": inv_status,
                "invoice_amount": inv_match.get("amount"),
                "over_under_amt": over_under,
                "invoice_kriteria": inv_match["kriteria"],
                "status": "KB_TEREALISASI",
                "metode": f"KB Engine (Faktur ERP: {inv_match['invoice_no']} {label_cicilan} {inv_match['kriteria']})",
                "kategori_node_id": kat_leaf_id,
                **self._build_traversal_info(kat_leaf_id),
            }

        # ---- TAHAP 3: NLP VALIDATED ----
        if nlp_output and nlp_output.get("confidence_tinggi"):
            kategori_nlp = nlp_output["kategori_nlp"]
            kode_akun = self._resolve_nlp_kategori(kategori_nlp)
            nama_akun = self._get_nama_akun(kode_akun)
            kat_leaf_id = self._find_leaf_kategori_id_by_coa(kode_akun, jenis_norm)

            return {
                "teks_input": teks,
                "jenis": jenis_norm,
                "mutasi": mutasi,
                "kode_akun": kode_akun,
                "kategori_prediksi": f"{kode_akun} - {nama_akun}",
                "status": "NLP_VALIDATED",
                "metode": f"NLP Confident (conf={nlp_output['confidence']}) -> KB Engine Validated",
                "kategori_node_id": kat_leaf_id,
                **self._build_traversal_info(kat_leaf_id),
            }

        # ---- TAHAP 4: MANUAL REVIEW ----
        return {
            "teks_input": teks,
            "jenis": jenis_norm,
            "mutasi": mutasi,
            "kode_akun": "UNKNOWN",
            "kategori_prediksi": "UNKNOWN",
            "status": "MANUAL_REVIEW",
            "metode": "Manual Review (Akuntan)",
        }

    def _resolve_switching(self, jenis_norm: Optional[str]) -> tuple[str, str, Optional[str]]:
        """Cari kode akun switching berdasarkan jenis (CR/DB) beserta leaf_node_id."""
        kat = self._cache["kategori_lookup"]
        for nid, n in kat.items():
            if n["kode"] in ("KAT_SWITCH_IN", "KAT_SWITCH_OUT"):
                if n["jenis"] == jenis_norm and n["kode_akun"]:
                    return n["kode_akun"], n["nama"], nid

        return "1.1.02.98", "Cross Account Bank", None

    def _resolve_rekanan_db(self, teks: str, jenis_norm: Optional[str]) -> Optional[dict]:
        """Resolusi vendor/customer dari data perusahaan di DB."""
        nama_pihak = ekstrak_nama_rekanan(teks)
        if not nama_pihak:
            return None

        perusahaan = self._cache.get("perusahaan", {})
        kat_by_kode = self._cache.get("kategori_by_kode", {})
        id_kat_switch = (kat_by_kode.get("KAT_SWITCHING") or {}).get("id")
        id_kat_ar = (kat_by_kode.get("KAT_TRADE_RECEIVABLE") or {}).get("id")
        id_kat_ap = (kat_by_kode.get("KAT_TRADE_PAYABLE") or {}).get("id")

        def _perusahaan_map_fields(target_kat_id: Optional[str]) -> dict:
            for m in self._cache.get("mappings", []):
                if m.get("relation_type") == "perusahaan_ke_kategori" and m.get("target_node_id") == target_kat_id:
                    return {
                        "mapping_id": m.get("id"),
                        "mapping_relation": "perusahaan_ke_kategori",
                        "kb_confidence": float(m.get("confidence") or 0.0),
                        "kb_total_kemunculan": int(m.get("total_kemunculan") or 0),
                        "kb_konfirmasi_benar": int(m.get("jumlah_konfirmasi_benar") or 0),
                    }
            return {
                "mapping_relation": "perusahaan_ke_kategori",
                "kb_confidence": 0.0,
                "kb_total_kemunculan": 0,
                "kb_konfirmasi_benar": 0,
            }

        # 1. Entitas internal
        for ent in perusahaan.get("internal", []):
            if _mengandung(ent["nama"], nama_pihak):
                _, _, switch_leaf_id = self._resolve_switching(jenis_norm)
                return {
                    "teks_input": teks,
                    "jenis": jenis_norm,
                    "mutasi": None,
                    "kode_akun": ent["kode_akun"] or "1.1.02.98",
                    "kategori_prediksi": f"{ent['kode_akun'] or '1.1.02.98'} - Cross Account Bank",
                    "nama_pihak": nama_pihak,
                    "status": "KB_TEREALISASI",
                    "metode": "KB Engine (Entitas Internal DB)",
                    "kategori_node_id": id_kat_switch,
                    "perusahaan_node_id": ent.get("node_id"),
                    **_perusahaan_map_fields(id_kat_switch),
                    **self._build_traversal_info(switch_leaf_id or id_kat_switch, ent.get("node_id")),
                }

        # 2. Customer
        for cust in perusahaan.get("customers", []):
            if _mengandung(cust["nama"], nama_pihak):
                if jenis_norm == "DB":
                    return {
                        "teks_input": teks,
                        "jenis": jenis_norm,
                        "mutasi": None,
                        "kode_akun": "2.1.01.01",
                        "kategori_prediksi": "2.1.01.01 - Trade Payable - 3rd Party",
                        "nama_pihak": nama_pihak,
                        "status": "KB_TEREALISASI",
                        "metode": f"KB Engine (Master Customer DB: {cust['nama']} -> Vendor)",
                        "kategori_node_id": id_kat_ap,
                        "perusahaan_node_id": cust.get("node_id"),
                        **_perusahaan_map_fields(id_kat_ap),
                        **self._build_traversal_info(id_kat_ap, cust.get("node_id")),
                    }
                return {
                    "teks_input": teks,
                    "jenis": jenis_norm,
                    "mutasi": None,
                    "kode_akun": cust["kode_akun"] or "1.1.04.01",
                    "kategori_prediksi": f"{cust['kode_akun'] or '1.1.04.01'} - Account Receivable 3rd Party",
                    "nama_pihak": nama_pihak,
                    "status": "KB_TEREALISASI",
                    "metode": f"KB Engine (Master Customer DB: {cust['nama']})",
                    "kategori_node_id": id_kat_ar,
                    "perusahaan_node_id": cust.get("node_id"),
                    **_perusahaan_map_fields(id_kat_ar),
                    **self._build_traversal_info(id_kat_ar, cust.get("node_id")),
                }

        # 3. Vendor
        for vend in perusahaan.get("vendors", []):
            if _mengandung(vend["nama"], nama_pihak):
                return {
                    "teks_input": teks,
                    "jenis": jenis_norm,
                    "mutasi": None,
                    "kode_akun": vend["kode_akun"] or "2.1.01.01",
                    "kategori_prediksi": f"{vend['kode_akun'] or '2.1.01.01'} - Trade Payable - 3rd Party",
                    "nama_pihak": nama_pihak,
                    "status": "KB_TEREALISASI",
                    "metode": f"KB Engine (Master Vendor DB: {vend['nama']})",
                    "kategori_node_id": id_kat_ap,
                    "perusahaan_node_id": vend.get("node_id"),
                    **_perusahaan_map_fields(id_kat_ap),
                    **self._build_traversal_info(id_kat_ap, vend.get("node_id")),
                }

        # 4. Default CR/DB jika ada jalur transfer
        if _ada_jalur_transfer(teks):
            if jenis_norm == "CR":
                return {
                    "teks_input": teks,
                    "jenis": jenis_norm,
                    "mutasi": None,
                    "kode_akun": "1.1.04.01",
                    "kategori_prediksi": "1.1.04.01 - Account Receivable 3rd Party",
                    "nama_pihak": nama_pihak,
                    "status": "KB_TEREALISASI",
                    "metode": "KB Engine (Aturan Bisnis CR -> Customer)",
                    "kategori_node_id": id_kat_ar,
                    **self._build_traversal_info(id_kat_ar),
                }
            elif jenis_norm == "DB":
                return {
                    "teks_input": teks,
                    "jenis": jenis_norm,
                    "mutasi": None,
                    "kode_akun": "2.1.01.01",
                    "kategori_prediksi": "2.1.01.01 - Trade Payable - 3rd Party",
                    "nama_pihak": nama_pihak,
                    "status": "KB_TEREALISASI",
                    "metode": "KB Engine (Aturan Bisnis DB -> Vendor)",
                    "kategori_node_id": id_kat_ap,
                    **self._build_traversal_info(id_kat_ap),
                }

        return None

    def _resolve_nlp_kategori(self, kategori_nlp: str) -> str:
        """Konversi nama kategori NLP ke kode akun via DB."""
        # 1. Cek langsung mapping label NLP ke CoA
        try:
            from knowledge_base.coa import MAPPING_LABEL_NLP_KE_COA
        except ImportError:
            from coa import MAPPING_LABEL_NLP_KE_COA
        if kategori_nlp in MAPPING_LABEL_NLP_KE_COA:
            return MAPPING_LABEL_NLP_KE_COA[kategori_nlp]

        # 2. Cari di kategori by nama
        kat = self._cache.get("kategori_lookup", {})
        for nid, n in kat.items():
            if n["nama"] == kategori_nlp and n["kode_akun"]:
                return n["kode_akun"]

        # 3. Cari di account_mapping
        acc = self._cache.get("account_mapping", {})
        for kode_bank, info in acc.items():
            if kode_bank.upper() in kategori_nlp.upper():
                return info["kode_akun_erp"]

        # 4. Fallback: coba konversi via hardcoded
        try:
            from knowledge_base.coa import konversi_kode
        except ImportError:
            from coa import konversi_kode
        nama_ke_kode_lama = {v["nama"]: k for k, v in _KATEGORI_HARDCODED.items() if "-" in k}
        kode_lama = nama_ke_kode_lama.get(kategori_nlp, kategori_nlp)
        hasil = konversi_kode(kode_lama)
        return hasil["kode_coa"]

    def _get_nama_akun(self, kode_akun: str) -> str:
        """Cari nama akun dari kode."""
        kat = self._cache.get("kategori_lookup", {})
        for nid, n in kat.items():
            if n["kode_akun"] == kode_akun:
                return n["nama"]
        return _KATEGORI_HARDCODED.get(kode_akun, {}).get("nama", kode_akun)

    def prepare_erp_posting(self, klasifikasi_result: dict, bank: str = "BCA") -> Optional[dict]:
        """
        Siapkan payload untuk posting ke iDempiere berdasarkan hasil klasifikasi.

        Return dict dengan field siap kirim, atau None jika tidak bisa di-post.
        """
        status = klasifikasi_result.get("status")
        if status not in ("KB_TEREALISASI", "NLP_VALIDATED"):
            return None

        kode_akun = klasifikasi_result.get("kode_akun", "")
        if not kode_akun or kode_akun in ("UNKNOWN", "PERLU_REVIEW"):
            return None

        jenis = klasifikasi_result.get("jenis")
        mutasi = klasifikasi_result.get("mutasi") or 0
        is_receipt = jenis == "CR"

        bank_account_id = BANK_ACCOUNT_MAP.get(bank.upper())
        if not bank_account_id:
            return None

        # Cek apakah ada invoice match
        invoice_id = klasifikasi_result.get("invoice_id")

        # Resolve charge dari NLP label (jika ada di metode)
        charge_id = None
        for label, cid in CHARGE_MAP.items():
            if label.lower() in klasifikasi_result.get("metode", "").lower():
                charge_id = cid
                break

        # Jangan isi charge dan invoice bersamaan
        if invoice_id and charge_id:
            charge_id = None

        return {
            "is_receipt": is_receipt,
            "amount": abs(float(mutasi)),
            "bank_account_id": bank_account_id,
            "charge_id": charge_id,
            "invoice_id": invoice_id,
            "description": klasifikasi_result.get("teks_input", "")[:200],
            "kode_akun": kode_akun,
            "metode": klasifikasi_result.get("metode"),
        }

    def invalidate_cache(self):
        """Force reload dari database pada klasifikasi berikutnya."""
        self._cache_time = 0

    # ------------------------------------------------------------------
    # FEEDBACK LOOP & KURASI OTOMATIS KNOWLEDGE BASE (SUPABASE)
    # ------------------------------------------------------------------

    def _bump_mapping_row(self, mapping_row: dict, konfirmasi: bool) -> dict:
        """Perbarui frequency-based confidence pada satu baris mapping_layer (Persamaan 2.2)."""
        new_total = int(mapping_row.get("total_kemunculan") or 0) + 1
        new_benar = int(mapping_row.get("jumlah_konfirmasi_benar") or 0) + (1 if konfirmasi else 0)
        new_conf = round(new_benar / new_total, 4) if new_total > 0 else 0.0

        self._sb.table("mapping_layer").update({
            "total_kemunculan": new_total,
            "jumlah_konfirmasi_benar": new_benar,
            "confidence": new_conf,
            "updated_at": "now()",
        }).eq("id", mapping_row["id"]).execute()

        return {
            "mapping_id": mapping_row["id"],
            "jumlah_konfirmasi_benar": new_benar,
            "total_kemunculan": new_total,
            "confidence": new_conf,
        }

    def _resolve_perlu_review_leaf(
        self,
        kategori_node_id: str,
        kode_akun_final: str,
        nama_akun_final: Optional[str],
        summary: dict,
    ) -> bool:
        """
        Jika node kategori (atau leaf turunannya, mis. PERLU_REVIEW_BPJS) sebelumnya masih
        bernilai kode_akun='PERLU_REVIEW', perbarui ke kode akun ERP yang dikonfirmasi user.
        """
        res = self._sb.table("tree_nodes").select("*") \
            .eq("client_id", self._client_id) \
            .eq("tree_type", "kategori") \
            .or_(f"id.eq.{kategori_node_id},parent_id.eq.{kategori_node_id}") \
            .execute()

        updated = False
        for node in (res.data or []):
            meta = dict(node.get("metadata") or {})
            if meta.get("kode_akun") == "PERLU_REVIEW":
                meta["kode_akun_sebelumnya"] = "PERLU_REVIEW"
                meta["kode_akun"] = kode_akun_final
                meta["curated_via"] = "feedback_loop"

                nama_lama = str(node.get("nama") or "")
                nama_baru = nama_lama.replace("(PERLU_REVIEW)", "").strip()
                if nama_akun_final and " - " in nama_akun_final:
                    nama_bersih = nama_akun_final.split(" - ", 1)[1].strip()
                    if nama_bersih:
                        nama_baru = f"{nama_baru} ({nama_bersih})" if nama_baru else nama_bersih

                self._sb.table("tree_nodes").update({
                    "nama": nama_baru or nama_lama,
                    "metadata": meta,
                    "updated_at": "now()",
                }).eq("id", node["id"]).execute()

                summary["nodes_diperbarui"].append({
                    "id": node["id"],
                    "tree_type": "kategori",
                    "kode": node.get("kode"),
                    "kode_akun_baru": kode_akun_final,
                })
                updated = True
        return updated

    def _ensure_kategori_node_for_coa(
        self,
        kode_akun: str,
        nama_akun: Optional[str],
        jenis_norm: str,
        summary: dict,
    ) -> Optional[str]:
        """Pastikan terdapat leaf node di Tree Kategori untuk kode_akun CoA ERP tersebut."""
        res = self._sb.table("tree_nodes").select("*") \
            .eq("client_id", self._client_id) \
            .eq("tree_type", "kategori") \
            .execute()
        kat_nodes = res.data or []

        # 1. Cari leaf node yang sudah memiliki kode_akun sama
        kandidat_cocok = []
        for n in kat_nodes:
            meta = n.get("metadata") or {}
            if meta.get("kode_akun") == kode_akun:
                if not meta.get("jenis") or meta.get("jenis") == jenis_norm:
                    return n["id"]
                kandidat_cocok.append(n["id"])
        if kandidat_cocok:
            return kandidat_cocok[0]

        # 2. Belum ada -> buat leaf node baru di bawah root EXPENSE (DB) atau INCOME (CR)
        root_kode = "INCOME" if jenis_norm == "CR" else "EXPENSE"
        parent_node = next((n for n in kat_nodes if n.get("kode") == root_kode), None)
        parent_id = parent_node["id"] if parent_node else None

        nama_bersih = (nama_akun or kode_akun).strip()
        if nama_bersih.startswith(f"{kode_akun} - "):
            nama_bersih = nama_bersih[len(f"{kode_akun} - "):].strip()

        kode_node = f"KAT_COA_{re.sub(r'[^A-Z0-9]', '_', kode_akun.upper())}"
        inserted = self._sb.table("tree_nodes").insert({
            "client_id": self._client_id,
            "tree_type": "kategori",
            "parent_id": parent_id,
            "kode": kode_node,
            "nama": nama_bersih or kode_akun,
            "deskripsi": f"Akun CoA {kode_akun} hasil kurasi Feedback Loop",
            "level": 2 if parent_id else 0,
            "is_leaf": True,
            "metadata": {
                "kode_akun": kode_akun,
                "jenis": jenis_norm,
                "source": "feedback_loop",
            },
        }).execute()

        if inserted.data:
            new_id = inserted.data[0]["id"]
            summary["nodes_dibuat"].append({
                "id": new_id,
                "tree_type": "kategori",
                "kode": kode_node,
                "nama": nama_bersih or kode_akun,
                "kode_akun": kode_akun,
            })
            return new_id
        return None

    def _curate_rekanan_node(
        self,
        bp_name: str,
        jenis_norm: str,
        kode_akun_final: str,
        summary: dict,
    ) -> tuple[Optional[str], Optional[dict]]:
        """Tambahkan customer/vendor baru ke Tree Perusahaan jika belum terdaftar."""
        bp_clean = _bersihkan_nama_rekanan_feedback(bp_name)
        if len(bp_clean) < 3:
            return None, None

        res = self._sb.table("tree_nodes").select("*") \
            .eq("client_id", self._client_id) \
            .eq("tree_type", "perusahaan") \
            .execute()
        comp_nodes = res.data or []

        tipe = "customer" if jenis_norm == "CR" else "vendor"
        grup_kode = "GRUP_CUSTOMER" if tipe == "customer" else "GRUP_VENDOR"
        grup_node = next((n for n in comp_nodes if n.get("kode") == grup_kode), None)
        grup_id = grup_node["id"] if grup_node else None

        existing_comp = next(
            (n for n in comp_nodes if n.get("level", 0) >= 2 and str(n.get("nama") or "").upper() == bp_clean),
            None,
        )
        if existing_comp:
            comp_id = existing_comp["id"]
        else:
            slug = re.sub(r"[^A-Z0-9]+", "_", bp_clean)[:20].strip("_")
            kode_node = f"{'CUST' if tipe == 'customer' else 'VEND'}_{slug}"
            ins = self._sb.table("tree_nodes").insert({
                "client_id": self._client_id,
                "tree_type": "perusahaan",
                "parent_id": grup_id,
                "kode": kode_node,
                "nama": bp_clean,
                "deskripsi": f"Rekanan ({tipe}) ditambahkan otomatis via Feedback Loop",
                "level": 2,
                "is_leaf": True,
                "metadata": {
                    "tipe": tipe,
                    "kode_akun": kode_akun_final,
                    "source": "feedback_loop",
                },
            }).execute()
            comp_id = ins.data[0]["id"] if ins.data else None
            if comp_id:
                summary["nodes_dibuat"].append({
                    "id": comp_id,
                    "tree_type": "perusahaan",
                    "kode": kode_node,
                    "nama": bp_clean,
                    "tipe": tipe,
                })

        # Perbarui confidence pada relasi grup perusahaan -> kategori piutang/utang jika ada
        mapping_info = None
        if grup_id:
            m_res = self._sb.table("mapping_layer").select("*") \
                .eq("client_id", self._client_id) \
                .eq("source_node_id", grup_id) \
                .execute()
            if m_res.data:
                mapping_info = self._bump_mapping_row(m_res.data[0], konfirmasi=True)

        return comp_id, mapping_info

    def _curate_pola_and_mapping(
        self,
        keterangan: str,
        target_kat_id: str,
        kode_akun_final: str,
        summary: dict,
    ) -> Optional[dict]:
        """Pelajari frasa pola baru ke Tree Pola & hubungkan ke Tree Kategori di mapping_layer."""
        frasa = _ekstrak_pola_feedback(keterangan)
        if not frasa:
            return None

        summary["pola_dipelajari"] = frasa

        pola_res = self._sb.table("tree_nodes").select("*") \
            .eq("client_id", self._client_id) \
            .eq("tree_type", "pola") \
            .execute()
        pola_nodes = pola_res.data or []

        map_res = self._sb.table("mapping_layer").select("*") \
            .eq("client_id", self._client_id) \
            .eq("relation_type", "pola_ke_kategori") \
            .eq("target_node_id", target_kat_id) \
            .execute()
        existing_maps = map_res.data or []

        pola_by_id = {n["id"]: n for n in pola_nodes}
        pola_root = next((n for n in pola_nodes if n.get("kode") == "POLA_ROOT"), None)
        pola_root_id = pola_root["id"] if pola_root else None

        # Gunakan group pola yang sudah terhubung ke target_kat_id (jika ada)
        target_map = existing_maps[0] if existing_maps else None
        pola_group = pola_by_id.get(target_map["source_node_id"]) if target_map else None

        if pola_group and target_map:
            meta = dict(pola_group.get("metadata") or {})
            kw_list = list(meta.get("keywords") or [])
            if frasa not in [str(k).lower() for k in kw_list]:
                kw_list.append(frasa)
                meta["keywords"] = kw_list
                self._sb.table("tree_nodes").update({
                    "metadata": meta,
                    "updated_at": "now()",
                }).eq("id", pola_group["id"]).execute()
                summary["nodes_diperbarui"].append({
                    "id": pola_group["id"],
                    "tree_type": "pola",
                    "kode": pola_group.get("kode"),
                    "keyword_ditambahkan": frasa,
                })

                slug = re.sub(r"[^A-Z0-9]+", "_", frasa.upper())[:24].strip("_")
                kw_kode = f"{pola_group.get('kode') or 'POLA_FB'}_{slug}"
                leaf_ins = self._sb.table("tree_nodes").insert({
                    "client_id": self._client_id,
                    "tree_type": "pola",
                    "parent_id": pola_group["id"],
                    "kode": kw_kode,
                    "nama": frasa,
                    "level": 2,
                    "is_leaf": True,
                    "metadata": {"keyword": frasa, "source": "feedback_loop"},
                }).execute()
                if leaf_ins.data:
                    summary["nodes_dibuat"].append({
                        "id": leaf_ins.data[0]["id"],
                        "tree_type": "pola",
                        "kode": kw_kode,
                        "keyword": frasa,
                    })

            return self._bump_mapping_row(target_map, konfirmasi=True)

        # Belum ada group pola & mapping untuk target_kat_id -> buat group pola + leaf + mapping_layer baru
        kode_clean = re.sub(r"[^A-Z0-9]", "_", kode_akun_final.upper())
        group_kode = f"POLA_FB_{kode_clean}"
        grp_ins = self._sb.table("tree_nodes").insert({
            "client_id": self._client_id,
            "tree_type": "pola",
            "parent_id": pola_root_id,
            "kode": group_kode,
            "nama": f"Pola Feedback ({kode_akun_final})",
            "deskripsi": "Pola transaksi yang dipelajari otomatis dari konfirmasi/koreksi pengguna",
            "level": 1,
            "is_leaf": False,
            "metadata": {"keywords": [frasa], "source": "feedback_loop"},
        }).execute()
        if not grp_ins.data:
            return None

        group_id = grp_ins.data[0]["id"]
        summary["nodes_dibuat"].append({
            "id": group_id,
            "tree_type": "pola",
            "kode": group_kode,
            "keywords": [frasa],
        })

        slug = re.sub(r"[^A-Z0-9]+", "_", frasa.upper())[:24].strip("_")
        leaf_kode = f"{group_kode}_{slug}"
        leaf_ins = self._sb.table("tree_nodes").insert({
            "client_id": self._client_id,
            "tree_type": "pola",
            "parent_id": group_id,
            "kode": leaf_kode,
            "nama": frasa,
            "level": 2,
            "is_leaf": True,
            "metadata": {"keyword": frasa, "source": "feedback_loop"},
        }).execute()
        if leaf_ins.data:
            summary["nodes_dibuat"].append({
                "id": leaf_ins.data[0]["id"],
                "tree_type": "pola",
                "kode": leaf_kode,
                "keyword": frasa,
            })

        map_ins = self._sb.table("mapping_layer").insert({
            "client_id": self._client_id,
            "source_node_id": group_id,
            "target_node_id": target_kat_id,
            "relation_type": "pola_ke_kategori",
            "jumlah_konfirmasi_benar": 1,
            "total_kemunculan": 1,
            "confidence": 1.0,
            "metadata": {"source": "feedback_loop", "initial_keyword": frasa},
        }).execute()

        if map_ins.data:
            m_row = map_ins.data[0]
            return {
                "mapping_id": m_row["id"],
                "jumlah_konfirmasi_benar": 1,
                "total_kemunculan": 1,
                "confidence": 1.0,
            }
        return None

    def catat_feedback_kb(
        self,
        keterangan: str,
        jenis: Optional[str],
        kode_akun_final: Optional[str],
        nama_akun_final: Optional[str] = None,
        konfirmasi: bool = True,
        kategori_node_id_lama: Optional[str] = None,
        mapping_id_lama: Optional[str] = None,
        posting_mode: Optional[str] = None,
        bp_name: Optional[str] = None,
    ) -> dict:
        """
        Jalankan mekanisme Feedback Loop pada Knowledge Base di Supabase:
        1. Perbarui frequency-based confidence pada mapping_layer lama (Persamaan 2.2).
        2. Jika konfirmasi pada node PERLU_REVIEW (mis. BPJS/Pajak), perbarui kode_akun leaf di tree_nodes.
        3. Jika pencocokan rekanan/invoice, tambahkan rekanan baru ke Tree Perusahaan.
        4. Jika input manual (Not Found) atau koreksi (Tolak), kurasi otomatis node baru di
           Tree Kategori, Tree Pola, serta relasi baru di mapping_layer.
        5. Invalidasi cache KBEngine seketika agar langsung aktif pada transaksi berikutnya.
        """
        jenis_norm = _normalisasi_jenis(jenis) or "DB"
        valid_coa = bool(
            kode_akun_final
            and kode_akun_final not in ("CONFIRMED", "NOT_FOUND", "UNKNOWN", "PERLU_REVIEW", "-")
        )

        summary: dict = {
            "mapping_id": None,
            "kategori_node_id": kategori_node_id_lama,
            "perusahaan_node_id": None,
            "confidence_update": None,
            "pola_dipelajari": None,
            "nodes_dibuat": [],
            "nodes_diperbarui": [],
        }

        try:
            updated_old_mapping = False

            # 1. Perbarui mapping_layer eksisting jika transaksi sebelumnya berasal dari aturan KB
            if mapping_id_lama:
                m_res = self._sb.table("mapping_layer").select("*") \
                    .eq("client_id", self._client_id) \
                    .eq("id", mapping_id_lama) \
                    .execute()
                if m_res.data:
                    upd = self._bump_mapping_row(m_res.data[0], konfirmasi=konfirmasi)
                    summary["mapping_id"] = upd["mapping_id"]
                    summary["confidence_update"] = upd
                    updated_old_mapping = True

            if not updated_old_mapping and kategori_node_id_lama:
                m_res = self._sb.table("mapping_layer").select("*") \
                    .eq("client_id", self._client_id) \
                    .eq("target_node_id", kategori_node_id_lama) \
                    .execute()
                for m_row in (m_res.data or []):
                    upd = self._bump_mapping_row(m_row, konfirmasi=konfirmasi)
                    summary["mapping_id"] = upd["mapping_id"]
                    summary["confidence_update"] = upd
                    updated_old_mapping = True

            # 1b. Jika konfirmasi dan node kategori sebelumnya masih PERLU_REVIEW (cth: BPJS Kesehatan),
            # perbarui leaf node tersebut agar ke depan langsung terpetakan ke kode_akun_final.
            resolved_perlu_review = False
            if konfirmasi and valid_coa and kategori_node_id_lama:
                resolved_perlu_review = self._resolve_perlu_review_leaf(
                    kategori_node_id_lama,
                    str(kode_akun_final),
                    nama_akun_final,
                    summary,
                )

            # 2. Kurasi Tree Perusahaan bila mode invoice / rekanan dipilih
            if konfirmasi and (posting_mode == "invoice" or bp_name):
                nama_rekanan = bp_name or ekstrak_nama_rekanan(keterangan or "")
                if nama_rekanan and valid_coa:
                    comp_id, comp_map = self._curate_rekanan_node(
                        nama_rekanan,
                        jenis_norm,
                        str(kode_akun_final),
                        summary,
                    )
                    summary["perusahaan_node_id"] = comp_id
                    if comp_map and not summary["mapping_id"]:
                        summary["mapping_id"] = comp_map["mapping_id"]
                        summary["confidence_update"] = comp_map

            # 3. Kurasi pola baru (untuk transaksi Not Found tanpa kategori_node_id, atau saat user melakukan Koreksi/Tolak)
            perlu_pelajari_pola_baru = valid_coa and (
                (not konfirmasi)
                or (
                    not kategori_node_id_lama
                    and not resolved_perlu_review
                    and posting_mode not in ("invoice", "bank_transfer")
                )
            )

            if perlu_pelajari_pola_baru and keterangan:
                # Jika akun adalah piutang/utang pihak ketiga & ada nama rekanan pada jalur transfer, simpan ke Tree Perusahaan
                if (
                    str(kode_akun_final) in ("1.1.04.01", "1.1.05.01", "2.1.01.01")
                    and _ada_jalur_transfer(keterangan)
                    and ekstrak_nama_rekanan(keterangan)
                ):
                    comp_id, comp_map = self._curate_rekanan_node(
                        ekstrak_nama_rekanan(keterangan),
                        jenis_norm,
                        str(kode_akun_final),
                        summary,
                    )
                    summary["perusahaan_node_id"] = comp_id
                    if comp_map:
                        summary["mapping_id"] = comp_map["mapping_id"]
                        summary["confidence_update"] = comp_map
                else:
                    target_kat_id = self._ensure_kategori_node_for_coa(
                        str(kode_akun_final),
                        nama_akun_final,
                        jenis_norm,
                        summary,
                    )
                    if target_kat_id:
                        summary["kategori_node_id"] = target_kat_id
                        pola_map = self._curate_pola_and_mapping(
                            keterangan,
                            target_kat_id,
                            str(kode_akun_final),
                            summary,
                        )
                        if pola_map:
                            summary["mapping_id"] = pola_map["mapping_id"]
                            summary["confidence_update"] = pola_map

            # 4. Invalidasi cache KBEngine agar perubahan langsung berlaku tanpa menunggu TTL 5 menit
            self.invalidate_cache()
        except Exception as e:
            summary["error"] = str(e)

        return summary


# Singleton engine instance (dibuat saat pertama kali dibutuhkan)
_engine: Optional[KBEngine] = None


def get_engine() -> KBEngine:
    """Dapatkan singleton KBEngine instance."""
    global _engine
    if _engine is None:
        from api.db import get_supabase, CLIENT_ID
        _engine = KBEngine(get_supabase(), CLIENT_ID)
    return _engine


def klasifikasi_kb_db(input_data, jenis=None, mutasi=None, nlp_output=None) -> dict:
    """
    Drop-in replacement untuk klasifikasi_kb().
    Baca dari Supabase, fallback ke hardcoded.
    """
    try:
        engine = get_engine()
        return engine.klasifikasi(input_data, jenis=jenis, mutasi=mutasi, nlp_output=nlp_output)
    except Exception:
        return _klasifikasi_hardcoded(input_data, jenis=jenis, mutasi=mutasi, nlp_output=nlp_output)
