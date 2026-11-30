-- =============================================
-- Tambah kolom erp_payment_id di tabel transaksi
-- Untuk tracking payment yang sudah di-POST ke ERP iDempiere
-- Jalankan di Supabase SQL Editor
-- =============================================

ALTER TABLE transaksi
ADD COLUMN IF NOT EXISTS erp_payment_id TEXT DEFAULT NULL;

COMMENT ON COLUMN transaksi.erp_payment_id IS 'ID payment dari iDempiere setelah POST berhasil (mencegah duplikat posting)';

-- Index untuk lookup cepat
CREATE INDEX IF NOT EXISTS idx_transaksi_erp_payment_id
ON transaksi(erp_payment_id)
WHERE erp_payment_id IS NOT NULL;

-- Verifikasi
SELECT column_name, data_type, column_default
FROM information_schema.columns
WHERE table_name = 'transaksi' AND column_name = 'erp_payment_id';
