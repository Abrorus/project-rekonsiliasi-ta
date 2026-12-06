KATEGORI = {
    # === KODE COA RIIL MITRA (Avolut / iDempiere) ===
    # Akun lawan (contra account) — sisi bank sudah diketahui (1.1.02.xx)

    # Hutang & Kewajiban
    "2.1.01.01": {"nama": "Trade Payable - 3rd Party", "jenis": "cash_out"},       # Bayar vendor

    # Biaya Produksi (grup 6)
    "6.2.01.01": {"nama": "Salary & Wages-Base Salary", "jenis": "cash_out"},      # Gaji (produksi)
    "6.2.05.01": {"nama": "Utilities-Electricity", "jenis": "cash_out"},           # PLN
    "6.2.05.02": {"nama": "Utilities-Water/Telephone", "jenis": "cash_out"},       # Telepon/Internet
    "6.2.04.01": {"nama": "Transport-Transport.Out", "jenis": "cash_out"},         # BBM, Tol (produksi)

    # Piutang & Aset
    "1.1.04.01": {"nama": "Account Receivable 3rd Party", "jenis": "cash_in"},     # Terima dari customer
    "1.1.1.01":  {"nama": "Cash on Hand:IDR", "jenis": "cash_in"},                # Setoran tunai
    "1.1.02.98": {"nama": "Cross Account Bank", "jenis": "cash_in"},               # Transfer antar rekening

    # Akun baru dari konfirmasi Avolut (3 Des 2026)
    "7.3.01.10": {"nama": "Bank Administration Fee", "jenis": "cash_out"},
    "7.3.01.11": {"nama": "Stamp Duty", "jenis": "cash_out"},
    "7.3.01.12": {"nama": "BPJS Kesehatan", "jenis": "cash_out"},
    "7.3.01.13": {"nama": "BPJS Ketenagakerjaan", "jenis": "cash_out"},
    "7.3.01.14": {"nama": "Bank Interest Expense", "jenis": "cash_out"},
    "7.3.01.15": {"nama": "Cold Storage Rent", "jenis": "cash_out"},
    "7.3.01.16": {"nama": "Cold Storage Expense", "jenis": "cash_out"},
    "7.3.01.17": {"nama": "General Rental Service", "jenis": "cash_out"},
    "7.3.01.18": {"nama": "Minimum Balance Fee", "jenis": "cash_out"},

    # Withholding Tax (PPh) — kode sudah ada di CoA
    "2.1.04.01": {"nama": "Withholding Tax:Art.21-Employee", "jenis": "cash_out"},
    "2.1.04.03": {"nama": "Withholding Tax:Art.15", "jenis": "cash_out"},
    "2.1.04.04": {"nama": "Withholding Tax:Art.23", "jenis": "cash_out"},
    "2.1.04.05": {"nama": "Withholding Tax:Art.26", "jenis": "cash_out"},
    "2.1.04.06": {"nama": "Withholding Tax:Art.4(2)", "jenis": "cash_out"},
    "2.1.04.07": {"nama": "Withholding Tax:Art.29", "jenis": "cash_out"},

    # PPN — kode sudah ada di CoA
    "1.1.08.09": {"nama": "Prepaid Tax:VAT in-Local", "jenis": "cash_out"},
    "2.1.05.01": {"nama": "Tax Payable:VAT-Out", "jenis": "cash_out"},

    # === KODE LAMA (backward compatibility untuk evaluasi data lama) ===
    "6-1100": {"nama": "Biaya Administrasi Bank", "jenis": "cash_out"},
    "6-2200": {"nama": "Biaya Listrik", "jenis": "cash_out"},
    "6-2300": {"nama": "Biaya Telepon/Internet", "jenis": "cash_out"},
    "6-3100": {"nama": "Biaya Operasional (BBM, dll)", "jenis": "cash_out"},
    "6-4000": {"nama": "Gaji Karyawan", "jenis": "cash_out"},
    "6-5000": {"nama": "Pembayaran Vendor/Supplier", "jenis": "cash_out"},
    "6-6000": {"nama": "Biaya BPJS Ketenagakerjaan/Kesehatan", "jenis": "cash_out"},
    "6-7000": {"nama": "Pembayaran Pajak/Setoran Negara", "jenis": "cash_out"},
    "6-8000": {"nama": "Biaya Penolakan/Lain-lain", "jenis": "cash_out"},
    "6-9000": {"nama": "Transfer Antar Bank (Switching) - Keluar", "jenis": "cash_out"},
    "4-1000": {"nama": "Pendapatan Penjualan/Invoice", "jenis": "cash_in"},
    "4-2000": {"nama": "Pembayaran dari Customer", "jenis": "cash_in"},
    "4-3000": {"nama": "Pendapatan Lain-lain", "jenis": "cash_in"},
    "4-4000": {"nama": "Setoran Tunai", "jenis": "cash_in"},
    "4-5000": {"nama": "Transfer Antar Bank (Switching) - Masuk", "jenis": "cash_in"},
}
