import unittest

from src.scan_parse import meta_bni

HEAD = "Periode: 1 - 31 Januari 2026\nTAPLUS DIGITAL - 1780342641\nSaldo Awal Total Pemasukan Total Pengeluaran Saldo Akhir :\n"


def _meta(baris):
    return meta_bni(HEAD + baris)


class TestMetaBNI(unittest.TestCase):
    def test_koma_ribuan_jadi_spasi(self):
        m = _meta("20,420 “9,594,646 -5,477,564 4 137,502 1 5")
        self.assertEqual((m["saldo_awal"], m["total_kredit"], m["total_debit"], m["saldo_akhir"]),
                         (20420.0, 9594646.0, 5477564.0, 4137502.0))

    def test_spasi_setelah_koma(self):
        m = _meta("37,946 +5,985,652 -5, 869,774 153,824 4")
        self.assertEqual((m["saldo_awal"], m["total_kredit"], m["total_debit"], m["saldo_akhir"]),
                         (37946.0, 5985652.0, 5869774.0, 153824.0))

    def test_baris_bersih_tidak_berubah(self):
        m = _meta("1,000,000 +500,000 -200,000 1,300,000")
        self.assertEqual((m["saldo_awal"], m["total_kredit"], m["total_debit"], m["saldo_akhir"]),
                         (1000000.0, 500000.0, 200000.0, 1300000.0))


if __name__ == "__main__":
    unittest.main()
