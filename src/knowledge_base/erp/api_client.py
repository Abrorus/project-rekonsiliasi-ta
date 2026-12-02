"""
ERP API Client — adapter layer antara KB Engine dan backend ERP.

Memerlukan ERP_BASE_URL di .env untuk koneksi ke iDempiere.
"""

import os
import logging
from typing import Dict, List, Optional, Any

logger = logging.getLogger(__name__)

try:
    from knowledge_base.mapping.kategori_keuangan import KATEGORI
    from knowledge_base.mapping.rekanan_resolver import MASTER_CUSTOMERS, MASTER_VENDORS
except ImportError:
    try:
        from knowledge_base.kategori_keuangan import KATEGORI
        from knowledge_base.rekanan_resolver import MASTER_CUSTOMERS, MASTER_VENDORS
    except ImportError:
        from kategori_keuangan import KATEGORI
        from rekanan_resolver import MASTER_CUSTOMERS, MASTER_VENDORS

try:
    from knowledge_base.erp.erp_idempiere import (
        get_idempiere_client, CHARGE_MAP, CHARGE_VARIANTS,
        CHARGE_COA_MAP, BANK_ACCOUNT_MAP,
    )
except ImportError:
    try:
        from knowledge_base.erp_idempiere import (
            get_idempiere_client, CHARGE_MAP, CHARGE_VARIANTS,
            CHARGE_COA_MAP, BANK_ACCOUNT_MAP,
        )
    except ImportError:
        try:
            from erp_idempiere import (
                get_idempiere_client, CHARGE_MAP, CHARGE_VARIANTS,
                CHARGE_COA_MAP, BANK_ACCOUNT_MAP,
            )
        except ImportError:
            get_idempiere_client = None
            CHARGE_MAP = {}
            CHARGE_VARIANTS = {}
            CHARGE_COA_MAP = {}
            BANK_ACCOUNT_MAP = {}


class PerusahaanAPIClient:
    """
    Adapter ERP: koneksi ke iDempiere via ERP_BASE_URL.
    """

    def __init__(self):
        self._idempiere = None
        self._live = False

        if get_idempiere_client:
            self._idempiere = get_idempiere_client()
            self._live = self._idempiere.is_configured

        if self._live:
            logger.info(f"ERP Client: LIVE mode ({self._idempiere.base_url})")
        else:
            logger.warning("ERP Client: OFFLINE (ERP_BASE_URL tidak dikonfigurasi)")

    @property
    def is_live(self) -> bool:
        return self._live

    @property
    def charge_map(self) -> Dict[str, int]:
        return CHARGE_MAP

    @property
    def bank_account_map(self) -> Dict[str, int]:
        return BANK_ACCOUNT_MAP

    # --------------------------------------------------------------------------
    # CHART OF ACCOUNTS
    # --------------------------------------------------------------------------
    def get_chart_of_accounts(self) -> Dict:
        if self._live:
            try:
                charges = self._idempiere.get_charges()
                return {c.get("Name", ""): c for c in charges}
            except Exception as e:
                logger.warning(f"Gagal ambil CoA dari ERP ({e})")
        return KATEGORI

    # --------------------------------------------------------------------------
    # MASTER PARTNER
    # --------------------------------------------------------------------------
    def get_partners(self, name_contains: Optional[str] = None) -> Dict[str, List]:
        if self._live:
            try:
                bps = self._idempiere.get_business_partners(name_contains=name_contains)
                customers = [bp for bp in bps if bp.get("IsCustomer")]
                vendors = [bp for bp in bps if bp.get("IsVendor")]
                return {"customers": customers, "vendors": vendors}
            except Exception as e:
                logger.warning(f"Gagal ambil partners dari ERP ({e})")
        return {
            "customers": sorted(list(MASTER_CUSTOMERS)),
            "vendors": sorted(list(MASTER_VENDORS)),
        }

    # --------------------------------------------------------------------------
    # INVOICE MATCHING
    # --------------------------------------------------------------------------
    def get_unpaid_invoices(self, bp_name: Optional[str] = None) -> List[Dict]:
        if self._live:
            try:
                return self._idempiere.get_open_invoices(bp_name=bp_name)
            except Exception as e:
                logger.warning(f"Gagal ambil invoices dari ERP ({e})")
        return []

    def get_bank_accounts(self) -> List[Dict]:
        if self._live:
            try:
                records = self._idempiere.get_bank_accounts()
                if records:
                    return records
            except Exception as e:
                logger.warning(f"Gagal ambil bank accounts dari ERP ({e})")
        return [
            {"id": bid, "Name": name, "AccountNo": name, "key": name}
            for name, bid in BANK_ACCOUNT_MAP.items()
        ]

    def match_invoice(
        self,
        keterangan: str,
        nominal: Optional[float] = None,
        nama_rekanan: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Mencocokkan transaksi bank dengan invoice ERP."""
        if self._live:
            try:
                return self._idempiere.match_invoice(keterangan, nominal, nama_rekanan)
            except Exception as e:
                logger.warning(f"Match invoice gagal ({e})")
        return None

    # --------------------------------------------------------------------------
    # POST PAYMENT (hanya live mode)
    # --------------------------------------------------------------------------
    def post_payment(self, **kwargs) -> Optional[Dict]:
        if not self._live:
            logger.warning("post_payment dipanggil dalam mock mode — tidak ada efek")
            return None
        return self._idempiere.post_payment(**kwargs)

    def bank_transfer(self, **kwargs) -> Optional[Dict]:
        if not self._live:
            logger.warning("bank_transfer dipanggil dalam mock mode — tidak ada efek")
            return None
        return self._idempiere.bank_transfer(**kwargs)

    def void_payment(self, payment_id: int) -> Optional[Dict]:
        if not self._live:
            return None
        return self._idempiere.void_payment(payment_id)


# Singleton global
erp_client = PerusahaanAPIClient()

if __name__ == "__main__":
    print("=== PENGUJIAN ERP API CLIENT ===")
    print(f"Mode: {'LIVE' if erp_client.is_live else 'OFFLINE'}")

    print(f"\nCharge Map ({len(CHARGE_MAP)} kategori):")
    for label, cid in sorted(CHARGE_MAP.items()):
        print(f"  {label:25s} -> C_Charge_ID {cid}")

    print(f"\nBank Account Map:")
    for bank, aid in BANK_ACCOUNT_MAP.items():
        print(f"  {bank:10s} -> C_BankAccount_ID {aid}")
