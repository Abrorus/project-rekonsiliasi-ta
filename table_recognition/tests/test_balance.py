import unittest

from src.balance import (hitung_saldo, koreksi_dp, periksa_file, total_cocok, total_footer_terpercaya,
                         validasi_ringkasan)


def rec(d=0.0, k=0.0, s=None):
    return {"debit": d, "kredit": k, "saldo": s}


class TestBalance(unittest.TestCase):
    def test_rantai(self):
        r, sel = hitung_saldo([rec(k=100.0), rec(d=30.0), rec(k=5.5)], 10.0)
        self.assertEqual([x["saldo"] for x in r], [110.0, 80.0, 85.5])
        self.assertEqual(sel, [])

    def test_checkpoint_cocok(self):
        r, sel = hitung_saldo([rec(k=100.0, s=110.0), rec(d=30.0)], 10.0)
        self.assertEqual(r[1]["saldo"], 80.0)
        self.assertEqual(sel, [])

    def test_checkpoint_beda_resync(self):
        r, sel = hitung_saldo([rec(k=100.0, s=999.0), rec(d=30.0)], 10.0)
        self.assertEqual(len(sel), 1)
        self.assertEqual(r[1]["saldo"], 969.0)  # lanjut dari nilai tercetak

    def test_input_tidak_diubah(self):
        a = [rec(k=1.0)]
        hitung_saldo(a, 0.0)
        self.assertIsNone(a[0]["saldo"])

    def test_ringkasan(self):
        r, _ = hitung_saldo([rec(k=100.0), rec(d=30.0)], 10.0)
        self.assertEqual(validasi_ringkasan(r, 80.0, 30.0, 100.0, 1, 1), [])
        self.assertEqual(len(validasi_ringkasan(r, 81.0, 31.0, 101.0, 2, 2)), 5)

    def test_periksa_status(self):
        _, rep = periksa_file([rec(k=100.0)], 10.0, saldo_akhir=110.0)
        self.assertEqual(rep["status"], "OK")
        _, rep = periksa_file([rec(k=100.0)], 10.0, saldo_akhir=111.0)
        self.assertEqual(rep["status"], "PERLU_REVIEW")

    def test_footer_tidak_konsisten_diabaikan(self):
        r, _ = hitung_saldo([rec(k=100.0), rec(d=30.0)], 10.0)
        cat = []
        m = validasi_ringkasan(r, 79.5, 30.0, 100.0, saldo_awal=10.0, catatan=cat)
        self.assertEqual(m, [])
        self.assertEqual(len(cat), 1)

    def test_saldo_akhir_salah_walau_footer_konsisten(self):
        r, _ = hitung_saldo([rec(k=100.0), rec(d=30.0)], 10.0)
        r[-1]["saldo"] = 85.0
        m = validasi_ringkasan(r, 80.0, 30.0, 100.0, saldo_awal=10.0, catatan=[])
        self.assertEqual(len(m), 1)

    def test_tanpa_saldo_awal_tetap_ditandai(self):
        r, _ = hitung_saldo([rec(k=100.0), rec(d=30.0)], 10.0)
        self.assertEqual(len(validasi_ringkasan(r, 79.5, 30.0, 100.0)), 1)


OBS_5 = [dict(nominal=[(20000.0, 1)], saldo=[(87946.0, 1)]),
         dict(nominal=[(-30000.0, 1)], saldo=[(7946.0, 1)]),      # saldo kehilangan digit '5'
         dict(nominal=[(-5000.0, 1)], saldo=[(2946.0, 1)]),
         dict(nominal=[(11000.0, 1)], saldo=[(41946.0, 1)]),      # tanda terbaca terbalik
         dict(nominal=[(-4000.0, 1)], saldo=[(37946.0, 1)])]


class TestTotalFooter(unittest.TestCase):
    def test_tanpa_footer_memilih_rantai_salah(self):
        out, _ = koreksi_dp(OBS_5, 67946.0, 37946.0)
        self.assertEqual(out[1]["nominal"], -80000.0)

    def test_footer_memilih_rantai_benar(self):
        out, _ = koreksi_dp(OBS_5, 67946.0, 37946.0, total_footer=(50000.0, 20000.0))
        self.assertEqual([o["saldo"] for o in out], [87946.0, 57946.0, 52946.0, 41946.0, 37946.0])
        self.assertTrue(total_cocok(out, (50000.0, 20000.0)))

    def test_footer_terpercaya(self):
        m = dict(saldo_awal=67946.0, total_kredit=20000.0, total_debit=50000.0, saldo_akhir=37946.0)
        self.assertEqual(total_footer_terpercaya(m), (50000.0, 20000.0))
        m["saldo_akhir"] = 38946.0
        self.assertIsNone(total_footer_terpercaya(m))
        self.assertIsNone(total_footer_terpercaya(dict(saldo_awal=1.0)))


if __name__ == "__main__":
    unittest.main()
