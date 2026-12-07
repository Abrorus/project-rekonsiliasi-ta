import unittest

from src.pipeline_ocr import _parse_dt


class TestParseTanggalBSI(unittest.TestCase):
    def test_jam_menempel(self):
        self.assertEqual(_parse_dt("bsi", "02-08-2026 18.17 126214972 ."), (2, 8, 2026, (18, 17)))

    def test_angka_sisipan_sebelum_jam(self):
        self.assertEqual(_parse_dt("bsi", "03-08-2026 2 12.39 262154 7 1"), (3, 8, 2026, (12, 39)))
        self.assertEqual(_parse_dt("bsi", "04-08-2026 . 12.11 726216"), (4, 8, 2026, (12, 11)))
        self.assertEqual(_parse_dt("bsi", "05-08-2026 22 .. 12.17 262170"), (5, 8, 2026, (12, 17)))
        self.assertEqual(_parse_dt("bsi", "05-08-2026 12621776 21.42"), (5, 8, 2026, (21, 42)))

    def test_nomor_referensi_berpemisah_titik(self):
        self.assertEqual(_parse_dt("bsi", "02-08-2026 5026062006.082026 01.03"), (2, 8, 2026, (1, 3)))

    def test_jam_tidak_valid_tetap_dapat_tanggal(self):
        self.assertEqual(_parse_dt("bsi", "05-08-2026 41.39 262176 1"), (5, 8, 2026, None))

    def test_tanggal_hilang(self):
        self.assertIsNone(_parse_dt("bsi", ". 4 726217539 ."))

    def test_jam_tanpa_pemisah(self):
        self.assertEqual(_parse_dt("bsi", "02-08-2026 1817"), (2, 8, 2026, (18, 17)))


if __name__ == "__main__":
    unittest.main()
