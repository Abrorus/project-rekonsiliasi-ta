import unittest

from src.scan_parse import meta_mandiri

TEKS = """Nama/Name > ARYA WIRAGUNA Periode/Penod : Ql Aug 2026 - 31 Aug 2026 1dari2
Saldo Awal/Initial Balance : 12.570,80
Nomor Rekening/Account Number : 1370021685108 Dana Masuk//ncoming Transactions +4.600.000,00_ -
Mata Uang/Cur: y > IDR Dana Keluar/ Outgoing Transactions : = 4.151.407,00
Saldo Akhir/Closing Balance 5 461.163,80
"""


class TestMetaMandiri(unittest.TestCase):
    def test_teks_ocr_berderau(self):
        m = meta_mandiri(TEKS)
        self.assertEqual(m["periode"], (2026, 8))
        self.assertEqual(m["no_rekening"], "1370021685108")
        self.assertAlmostEqual(m["saldo_awal"], 12570.80)
        self.assertAlmostEqual(m["total_kredit"], 4600000.00)
        self.assertAlmostEqual(m["total_debit"], 4151407.00)
        self.assertAlmostEqual(m["saldo_akhir"], 461163.80)

    def test_teks_bersih_tetap_terbaca(self):
        t = ("Periode : 01 Aug 2026 - 31 Aug 2026\nInitial Balance : 100,00\nIncoming Transactions : + 50,00\n"
             "Outgoing Transactions : - 20,00\nClosing Balance : 130,00\nAccount Number : 1370021685108")
        m = meta_mandiri(t)
        self.assertEqual(m["periode"], (2026, 8))
        self.assertAlmostEqual(m["total_kredit"], 50.0)
        self.assertAlmostEqual(m["saldo_akhir"], 130.0)



class TestMetaMandiriOCRBerderau(unittest.TestCase):
    def test_periode_tanpa_spasi_dan_label_salah_baca(self):
        t = ("Nama/Name 1 ARYA WIRAGUNA Periode/Period : O1Sep2026-29 Sep 2026 idari2\n"
             "Saldo Awal/ initial Bafance 461.163,80\n"
             "Nomor Rekening/Account Number : 1370021685108 Dana Masuk/Incoming Transactions +10.042.000,00  _\n"
             "Mata Uang/ Currency > IDR Dana Keluar/ Outgoing Transactions : = 10.466.163,00\n"
             "Saldo Akhir/Closing Balance : 37.000,80\n")
        m = meta_mandiri(t)
        self.assertEqual(m["periode"], (2026, 9))
        self.assertAlmostEqual(m["saldo_awal"], 461163.80)
        self.assertAlmostEqual(m["total_kredit"], 10042000.00)
        self.assertAlmostEqual(m["total_debit"], 10466163.00)
        self.assertAlmostEqual(m["saldo_akhir"], 37000.80)


if __name__ == "__main__":
    unittest.main()
