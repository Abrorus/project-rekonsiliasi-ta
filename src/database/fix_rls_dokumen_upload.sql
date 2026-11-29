-- =============================================
-- FIX: RLS Policy untuk tabel dokumen_upload
-- Jalankan di Supabase SQL Editor
-- =============================================

-- Policy SELECT: semua bisa baca (cek duplikat)
CREATE POLICY "dokumen_upload_select" ON dokumen_upload
  FOR SELECT USING (true);

-- Policy INSERT: semua bisa insert (simpan record upload)
CREATE POLICY "dokumen_upload_insert" ON dokumen_upload
  FOR INSERT WITH CHECK (true);

-- Policy UPDATE: semua bisa update (update jumlah_transaksi dll)
CREATE POLICY "dokumen_upload_update" ON dokumen_upload
  FOR UPDATE USING (true);

-- =============================================
-- VERIFIKASI: cek policy sudah aktif
-- =============================================
SELECT schemaname, tablename, policyname, cmd
FROM pg_policies
WHERE tablename = 'dokumen_upload';
