# BAB 4 HASIL DAN PEMBAHASAN

> **Cara membaca penanda di dokumen ini (hapus semua penanda sebelum disalin ke Word):**
> - 🖼️ **[GAMBAR 4.x]** = gambar yang perlu Mario buat/ambil sendiri. Di bawahnya ada keterangan isi gambar dan cara membuatnya.
> - 📋 **[TABEL 4.x]** = tabel. Isi tabel sudah disediakan di dokumen ini, tinggal dipindahkan ke Word (format tabel mengikuti template ITS). Kalau ada tabel yang isinya perlu diambil sendiri, akan ditulis "⚠️ isi sendiri".
> - Daftar lengkap seluruh gambar dan tabel ada di bagian paling akhir dokumen ("Daftar Gambar dan Tabel yang Perlu Disiapkan").

Bab ini memaparkan hasil implementasi dan evaluasi modul Knowledge Base (Pool 3) pada sistem rekonsiliasi keuangan cerdas SIREKON. Pembahasan disusun mengikuti urutan kerja modul, yaitu: (1) gambaran umum dan lingkungan implementasi, (2) akuisisi pengetahuan dari mitra dan data riil, (3) representasi pengetahuan pada basis data relasional, (4) implementasi empat tree utama dan mapping layer, (5) arsitektur perangkat lunak KB Engine, (6) mesin inferensi forward chaining empat tahap, (7) integrasi dengan modul NLP dan penentuan status rekonsiliasi, (8) mekanisme feedback loop untuk feedback learning, (9) integrasi dua arah dengan ERP iDempiere, (10) implementasi suggestion system pada aplikasi web, (11) evaluasi kinerja end-to-end menggunakan 606 transaksi riil, dan (12) pembahasan hasil beserta keterbatasan penelitian.

---

## 4.1 Gambaran Umum Implementasi

### 4.1.1 Posisi Knowledge Base dalam Pipeline SIREKON

SIREKON (Sistem Rekonsiliasi Keuangan Cerdas) dikembangkan oleh tiga anggota tim yang masing-masing menangani satu modul (pool). Ketiga modul bekerja secara sekuensial, yaitu output satu modul menjadi input modul berikutnya:

1. **Pool 1 – Table Recognition:** mengekstrak tabel transaksi dari dokumen rekening koran berformat PDF menjadi data terstruktur (tanggal, keterangan, debit, kredit, dan saldo).
2. **Pool 2 – Natural Language Processing (NLP):** menormalisasi teks keterangan transaksi dan mengklasifikasikannya ke salah satu dari 39 label kategori transaksi menggunakan model SVM terkalibrasi. Output modul ini berupa label kategori beserta confidence score.
3. **Pool 3 – Knowledge Base (KB):** menerima seluruh output NLP, lalu menetapkan kode akun Chart of Accounts (CoA) mitra melalui forward chaining di atas struktur tree, mencocokkan rekanan dan faktur ke ERP iDempiere, menentukan status rekonsiliasi (Auto Match, Suggestion, atau Not Found), menyediakan antarmuka konfirmasi dan koreksi, serta memposting transaksi yang sudah divalidasi kembali ke ERP.

Penelitian ini berfokus pada Pool 3. Peran KB dalam pipeline adalah sebagai **pengambil keputusan akhir**. Label NLP diperlakukan sebagai salah satu fakta masukan, bukan sebagai keputusan final. Dengan demikian, setiap kode akun yang direkomendasikan kepada pengguna selalu melewati aturan dan pengetahuan yang tersimpan pada knowledge base.

🖼️ **[GAMBAR 4.1 Arsitektur Pipeline SIREKON dan Posisi Modul Knowledge Base]**
> **Isi:** diagram blok dari kiri ke kanan: PDF Rekening Koran → Pool 1 Table Recognition → (JSON transaksi) → Pool 2 NLP → (label + confidence) → **Pool 3 Knowledge Base** (kotak ditebalkan/diwarnai) → Status Rekonsiliasi (Auto Match / Suggestion / Not Found) → Pengguna (konfirmasi/koreksi) → ERP iDempiere. Tambahkan panah balik dari Pengguna ke KB (feedback loop) dan dari KB ke NLP (koreksi diteruskan ke NLP). Supabase digambar di bawah Pool 3 sebagai penyimpanan.
> **Cara buat:** draw.io / Figma. Boleh menyesuaikan gambar arsitektur yang sudah ada di Bab 3, cukup tebalkan bagian Pool 3.

### 4.1.2 Lingkungan dan Teknologi Implementasi

Modul KB diimplementasikan sebagai bagian dari backend SIREKON dan dihubungkan dengan frontend, basis data, dan ERP mitra. Teknologi yang digunakan dirangkum pada Tabel 4.1.

📋 **[TABEL 4.1 Lingkungan dan Teknologi Implementasi]**

| No | Komponen | Teknologi | Peran dalam Modul KB |
|---|---|---|---|
| 1 | Bahasa pemrograman backend | Python 3 | Implementasi KB Engine, aturan inferensi, dan integrasi ERP |
| 2 | Framework API | FastAPI | Menyediakan REST API untuk rekonsiliasi, konfirmasi, koreksi, revisi, dan data ERP |
| 3 | Basis data | PostgreSQL pada Supabase Cloud | Menyimpan tree, mapping layer, account mapping, CoA, transaksi, dan log feedback |
| 4 | Keamanan data | Row-Level Security (RLS) PostgreSQL | Mengisolasi data per klien (multitenant) |
| 5 | Frontend | React + TypeScript + Tailwind CSS | Antarmuka suggestion system untuk staf keuangan |
| 6 | Hosting backend | Azure App Service | Menjalankan backend FastAPI; deployment otomatis setiap ada pembaruan kode |
| 7 | Hosting frontend | Vercel | Menjalankan aplikasi web |
| 8 | Sistem ERP mitra | iDempiere (sandbox Avolut) melalui REST API | Sumber data Business Partner, open invoice, rekening bank, dan charge; tujuan posting payment |
| 9 | Model NLP (dari Pool 2) | Scikit-learn (TF-IDF + SVM terkalibrasi) | Sumber fakta label kategori dan confidence |
| 10 | Pengelolaan kode | Git dan GitHub | Kolaborasi tiga modul melalui branch terpisah |

### 4.1.3 Struktur Kode Modul Knowledge Base

Kode modul KB disusun dalam beberapa berkas dengan tanggung jawab yang terpisah, sebagaimana ditunjukkan pada Tabel 4.2. Pemisahan ini memudahkan pemeliharaan, karena perubahan pada aturan, pemetaan akun, atau koneksi ERP dapat dilakukan tanpa mengubah komponen lain.

📋 **[TABEL 4.2 Struktur Berkas Modul Knowledge Base]**

| No | Berkas | Tanggung Jawab |
|---|---|---|
| 1 | `knowledge_base/kb_engine.py` | Kelas `KBEngine`: pemuatan tree dan mapping dari Supabase, cache, forward chaining empat tahap, penelusuran tree bottom-up, pembaruan confidence, dan kurasi otomatis KB |
| 2 | `knowledge_base/decision_tree_kb.py` | Aturan klasifikasi statis yang digunakan sebagai fallback jika basis data tidak dapat diakses |
| 3 | `knowledge_base/mapping/coa.py` | Pemetaan 39 label NLP ke kode akun CoA dan konversi kode akun lama ke CoA mitra |
| 4 | `knowledge_base/mapping/kategori_keuangan.py` | Kamus kategori keuangan beserta nama akun |
| 5 | `knowledge_base/mapping/rekanan_resolver.py` | Ekstraksi nama rekanan dari keterangan transaksi dan deteksi jalur transfer |
| 6 | `knowledge_base/erp/erp_idempiere.py` | Klien REST API iDempiere: autentikasi, pengambilan data, posting payment, bank transfer, dan void |
| 7 | `knowledge_base/erp/api_client.py` | Adapter yang menyatukan akses ERP untuk KB Engine |
| 8 | `api/service.py` | Pipeline batch NLP → KB, penentuan status rekonsiliasi (dual-gate), dan penyimpanan transaksi |
| 9 | `api/main.py` | Endpoint REST API, termasuk konfirmasi, koreksi, revisi, dan posting ERP |
| 10 | `database/schema.sql` dan `database/import_coa_master.sql` | Definisi skema basis data dan data master CoA |

🖼️ **[GAMBAR 4.2 Arsitektur Komponen Internal Modul Knowledge Base]**
> **Isi:** diagram komponen. Di tengah kotak "KBEngine" berisi sub-kotak: Cache (TTL 300 dtk), Forward Chaining (Tahap 1–4), Bottom-up Traversal, Kurasi Feedback. Di kiri: input dari `service.py` (transaksi + output NLP). Di atas: Supabase (tree_nodes, mapping_layer, account_mapping). Di kanan: `erp_idempiere.py` → ERP iDempiere. Di bawah: `decision_tree_kb.py` (fallback, garis putus-putus) dan `rekanan_resolver.py`, `coa.py`.
> **Cara buat:** draw.io, gaya diagram komponen UML sederhana.

---

## 4.2 Akuisisi Pengetahuan

Akuisisi pengetahuan adalah proses mengumpulkan pengetahuan dari pakar dan data untuk kemudian direpresentasikan ke dalam knowledge base. Pada penelitian ini, akuisisi pengetahuan dilakukan melalui analisis dokumen, analisis data transaksi riil, konsultasi dengan mitra, dan integrasi data ERP.

### 4.2.1 Sumber Pengetahuan

Sumber pengetahuan yang digunakan dirangkum pada Tabel 4.3.

📋 **[TABEL 4.3 Sumber Pengetahuan Knowledge Base]**

| No | Sumber | Bentuk Data | Pengetahuan yang Dihasilkan |
|---|---|---|---|
| 1 | Dokumen Chart of Accounts (CoA) mitra | Daftar 313 kode akun dengan lima tipe: Asset, Liability, Owner's Equity, Revenue, dan Expense | Leaf node Tree Kategori, isi tabel `coa_master`, dan daftar pilihan akun pada antarmuka. Setelah konfirmasi mitra ditambah 9 akun posting baru sehingga menjadi 322 akun |
| 2 | Rekening koran riil BCA | 337 transaksi periode Juli–Desember 2023 | Pola keyword (Tree Pola), daftar rekanan (Tree Perusahaan), dan format keterangan BCA |
| 3 | Rekening koran riil Mandiri | 269 transaksi | Format keterangan Mandiri dan pola transaksi tambahan |
| 4 | Konsultasi dengan mitra Avolut (expert judgement) | Diskusi daring dan dokumen tanggapan tertulis | Prioritas pencocokan entitas, kode akun 19 label transaksi, aturan Section 6 dan 7, serta mekanisme penanganan transaksi Not Found |
| 5 | ERP iDempiere mitra | Data Business Partner, open invoice, rekening bank, dan charge melalui REST API | Data rekanan dan faktur terkini untuk pencocokan, serta ID charge untuk posting payment |

### 4.2.2 Analisis Data Rekening Koran

Sebelum aturan disusun, data rekening koran riil dianalisis untuk memahami pola penulisan keterangan transaksi. Analisis ini menunjukkan bahwa format keterangan BCA dan Mandiri berbeda cukup jauh, sebagaimana dirangkum pada Tabel 4.4. Perbedaan ini berpengaruh langsung terhadap kinerja aturan KB, yang dibahas lebih lanjut pada Subbab 4.11.

📋 **[TABEL 4.4 Karakteristik Format Keterangan Rekening Koran BCA dan Mandiri]**

| Aspek | BCA | Mandiri |
|---|---|---|
| Jumlah transaksi | 337 (CR 139, DB 198) | 269 (CR 76, DB 193) |
| Struktur keterangan | Terstruktur: diawali prefix jalur transaksi, diikuti kode referensi dan nama pihak | Cenderung bebas: berisi catatan yang diketik pengirim/penerima |
| Contoh prefix | TRSF E-BANKING CR/DB, BYR VIA E-BANKING, SWITCHING TRANSFER, BI-FAST, SETORAN TUNAI | Sebagian besar tanpa prefix jalur transfer |
| Contoh keterangan | "TRSF E-BANKING CIOMAS ADISATWA", "TRSF E-BANKING 89000/BPJS TK", "BYR VIA E-BANKING PENERIMAAN NEGARA" | "Lembur 26Des AQIRagus ISNANI", "cleaning RestRoom JA DADANG SETIAWAN", "payroll Jakarta SANTOSA JAYA MAKMUR" |
| Informasi nama rekanan | Hampir selalu ada setelah prefix | Ada, tetapi bercampur dengan catatan tujuan transaksi |
| Kecocokan dengan aturan berbasis prefix | Tinggi | Rendah |

Dari analisis tersebut diperoleh tiga jenis pengetahuan: (1) keyword yang menandai tujuan transaksi, misalnya "bpjs tk", "biaya adm", dan "penerimaan negara", yang dimasukkan ke Tree Pola; (2) nama rekanan yang sering muncul, yang dimasukkan ke Tree Perusahaan; dan (3) prefix jalur transaksi bank, yang digunakan untuk membersihkan teks sebelum nama rekanan diekstrak.

### 4.2.3 Konfirmasi Kode Akun oleh Mitra

Pada tahap pengembangan awal, terdapat 12 label transaksi yang belum memiliki kode akun posting yang pasti, yaitu ADM, MTR, BPJS, PAJAK, PPH, PPN, TOLAKAN, BUNGA, SEWA_CS, COLD_STORAGE, JASA_SEWA, dan SALDO_MIN. Leaf node untuk label-label ini diberi penanda `PERLU_REVIEW` agar sistem tidak memposting transaksi ke akun yang salah. Daftar label tersebut kemudian diajukan kepada mitra. Mitra memecah label BPJS, PPh, dan PPN menjadi sub-label yang lebih spesifik dan menetapkan kode akunnya, sehingga diperoleh 19 label seperti pada Tabel 4.5.

📋 **[TABEL 4.5 Kode Akun Hasil Konfirmasi Mitra]**

| No | Label | Keterangan | Kode Akun ERP | Nama Akun |
|---|---|---|---|---|
| 1 | ADM | Biaya administrasi bank | 7.3.01.10 | Bank Administration Fee |
| 2 | MTR | Materai | 7.3.01.11 | Stamp Duty |
| 3 | BPJSKES | BPJS Kesehatan | 7.3.01.12 | BPJS Kesehatan |
| 4 | BPJSKET | BPJS Ketenagakerjaan | 7.3.01.13 | BPJS Ketenagakerjaan |
| 5 | PAJAK | Pajak (umum) | Tidak tersedia | – |
| 6 | PPH21 | PPh Pasal 21 | 2.1.04.01 | Withholding Tax Art.21 |
| 7 | PPH15 | PPh Pasal 15 | 2.1.04.03 | Withholding Tax Art.15 |
| 8 | PPH23 | PPh Pasal 23 | 2.1.04.04 | Withholding Tax Art.23 |
| 9 | PPH26 | PPh Pasal 26 | 2.1.04.05 | Withholding Tax Art.26 |
| 10 | PPH4_2 | PPh Pasal 4 ayat (2) | 2.1.04.06 | Withholding Tax Art.4(2) |
| 11 | PPH29 | PPh Pasal 29 | 2.1.04.07 | Withholding Tax Art.29 |
| 12 | PPNM | PPN Masukan | 1.1.08.09 | Prepaid Tax: VAT in-Local |
| 13 | PPNK | PPN Keluaran | 2.1.05.01 | Tax Payable: VAT-Out |
| 14 | TOLAKAN | Tolakan kliring/transfer | 1.1.02.98 | Cross Account Bank |
| 15 | BUNGA | Bunga bank | 7.3.01.14 | Bank Interest Expense |
| 16 | SEWA_CS | Sewa cold storage | 7.3.01.15 | Cold Storage Rent |
| 17 | COLD_STORAGE | Biaya cold storage (non-sewa) | 7.3.01.16 | Cold Storage Expense |
| 18 | JASA_SEWA | Jasa sewa umum | 7.3.01.17 | General Rental Service |
| 19 | SALDO_MIN | Biaya saldo minimum | 7.3.01.18 | Minimum Balance Fee |

Konfirmasi ini ditindaklanjuti dengan empat perubahan pada sistem:

1. **Penambahan akun CoA.** Sembilan akun baru (7.3.01.10 sampai 7.3.01.18) ditambahkan ke tabel `coa_master` dengan tipe Expense, sehingga jumlah akun menjadi 322.
2. **Pembaruan Tree Kategori.** Seluruh leaf node yang sebelumnya bertanda `PERLU_REVIEW` diperbarui metadatanya dengan kode akun yang telah dikonfirmasi.
3. **Pembaruan pemetaan.** Tabel `account_mapping`, pemetaan label NLP ke CoA (`MAPPING_LABEL_NLP_KE_COA`), dan aturan fallback statis diperbarui agar konsisten.
4. **Sinkronisasi dengan modul NLP.** Ke-19 label disinkronkan ke modul NLP sehingga model NLP yang semula mengenali 21 label kini mengenali 39 label.

Untuk label PAJAK (umum), mitra menyatakan belum ada kode akun khusus. Oleh karena itu, KB mengarahkan transaksi pajak ke kode akun sesuai jenis pajaknya apabila jenis pajak dapat dikenali dari keterangan (misalnya "PPH 23" → 2.1.04.04). Untuk keterangan pajak yang tidak menyebutkan jenisnya, seperti "PENERIMAAN NEGARA" atau "MPN", KB menggunakan 2.1.05.01 (Tax Payable: VAT-Out) sebagai fallback.

### 4.2.4 Pembedaan Akun Section 6 dan Section 7

Selama penyusunan Tree Kategori ditemukan sekitar 60 pasang akun pada CoA mitra yang memiliki nama identik tetapi kode berbeda, yaitu antara Section 6 dan Section 7. Contohnya ditunjukkan pada Tabel 4.6.

📋 **[TABEL 4.6 Contoh Pasangan Akun Bernama Sama pada Section 6 dan Section 7]**

| Nama Akun | Kode Section 6 | Kode Section 7 |
|---|---|---|
| Salary & Wages-Base Salary | 6.2.01.01 | 7.1.01.01 |
| Transport-Transport.Out | 6.2.04.01 | 7.1.04.01 |
| Utilities-Electricity | 6.2.05.01 | 7.1.05.01 |
| Utilities-Water | 6.2.05.02 | 7.1.05.02 |
| Rent-Building-3rd Party | 6.2.10.01 | 7.1.10.01 |

Hal ini dikonfirmasikan kepada mitra. Menurut mitra, Section 6 (Cost of Goods Manufactured) digunakan untuk biaya yang berkaitan langsung dengan proses produksi dan nantinya menjadi bagian dari Harga Pokok Penjualan (HPP). Section 7 (Operating Expenses) digunakan untuk biaya operasional di luar produksi, misalnya administrasi, HRD, dan marketing. Pembedanya adalah **fungsi dan tujuan penggunaan biaya**, bukan departemen atau lokasi. Sebagai contoh, listrik untuk mesin produksi dicatat pada 6.2.05.01, sedangkan listrik kantor dicatat pada 7.1.05.01.

Penjelasan ini penting karena keterangan rekening koran umumnya tidak memuat informasi fungsi biaya. Transaksi "BYR VIA E-BANKING PLN" tidak menjelaskan apakah listrik tersebut untuk produksi atau kantor. Konsekuensi dari keterbatasan informasi ini terhadap hasil evaluasi dibahas pada Subbab 4.11.8.

### 4.2.5 Aturan Penanganan Transaksi Not Found

Mitra juga memberikan arahan mengenai transaksi yang tidak dapat dicocokkan secara otomatis (Not Found). Transaksi tersebut tetap dapat diposting ke ERP walaupun tidak memiliki dokumen pembayaran atau faktur yang cocok, dengan syarat posting mencantumkan Business Partner serta rekening bank atau kas yang digunakan. Arahan ini menjadi dasar perancangan tiga pola pencocokan manual pada antarmuka (Subbab 4.10.6), yaitu pencocokan ke akun CoA/charge, ke rekanan dan open invoice, atau ke transfer antar rekening.

---

## 4.3 Representasi Pengetahuan pada Basis Data

### 4.3.1 Gambaran Skema Basis Data

Pengetahuan yang telah diakuisisi direpresentasikan pada basis data PostgreSQL di Supabase Cloud. Pemilihan basis data relasional, dan bukan aturan yang ditulis langsung di dalam kode program, bertujuan agar knowledge base dapat diperbarui (ditambah node, diubah kode akun, atau diperbarui confidence-nya) tanpa mengubah dan men-deploy ulang kode program.

Tabel-tabel yang digunakan oleh modul KB beserta jumlah record pada saat evaluasi dilakukan (6 Desember 2026) ditunjukkan pada Tabel 4.7.

📋 **[TABEL 4.7 Ringkasan Tabel Basis Data Modul Knowledge Base]**

| No | Nama Tabel | Fungsi | Jumlah Record |
|---|---|---|---|
| 1 | `tree_nodes` | Menyimpan seluruh node dari empat tree secara self-referencing | 195 |
| 2 | `mapping_layer` | Relasi antar node dari tree yang berbeda beserta frequency-based confidence | 27 |
| 3 | `account_mapping` | Pemetaan kode transaksi bank ke kode akun ERP | 26 |
| 4 | `coa_master` | Daftar kode akun CoA mitra | 322 |
| 5 | `transaksi` | Riwayat transaksi yang diproses beserta status dan jejak inferensi | 1.057 |
| 6 | `feedback_log` | Jejak audit konfirmasi, koreksi, input manual, dan revisi | 16 |
| 7 | `nlp_feedback` | Memori koreksi untuk modul NLP | 0 |
| 8 | `dokumen_upload` | Catatan dokumen PDF yang pernah diunggah (pencegah unggah ganda) | 3 |

🖼️ **[GAMBAR 4.3 Entity Relationship Diagram (ERD) Basis Data Modul Knowledge Base]**
> **Isi:** ERD dengan tabel `tree_nodes` (relasi ke dirinya sendiri melalui `parent_id`), `mapping_layer` (dua FK ke `tree_nodes`: `source_node_id` dan `target_node_id`), `account_mapping`, `coa_master`, `transaksi` (FK ke `tree_nodes`: `kategori_node_id`, `vendor_customer_node_id`, `invoice_node_id`), `feedback_log` (FK ke `transaksi`, `mapping_layer`, `account_mapping`), `dokumen_upload`. Tampilkan kolom kunci saja.
> **Cara buat:** paling cepat dari Supabase → Database → Schema Visualizer lalu screenshot; atau gambar ulang di draw.io/dbdiagram.io supaya rapi.

### 4.3.2 Tabel `tree_nodes`

Tabel `tree_nodes` menyimpan node dari keempat tree dalam satu tabel menggunakan pendekatan self-referencing. Setiap node menyimpan `parent_id` yang merujuk ke `id` node induknya pada tabel yang sama, sehingga struktur hierarki dengan kedalaman berapa pun dapat direpresentasikan tanpa membuat tabel terpisah untuk setiap level. Struktur kolomnya ditunjukkan pada Tabel 4.8.

📋 **[TABEL 4.8 Struktur Kolom Tabel `tree_nodes`]**

| Kolom | Tipe Data | Keterangan |
|---|---|---|
| `id` | UUID | Primary key node |
| `client_id` | UUID | Identitas klien (multitenant) |
| `tree_type` | VARCHAR | Jenis tree: `kategori`, `perusahaan`, `invoice`, atau `pola` (dibatasi dengan CHECK constraint) |
| `parent_id` | UUID | Referensi ke node induk; bernilai kosong untuk root |
| `kode` | VARCHAR | Kode unik node, misalnya `KAT_SWITCHING` atau `POLA_BPJS_KES` |
| `nama` | VARCHAR | Nama node yang ditampilkan, misalnya "BPJS Kesehatan" |
| `deskripsi` | TEXT | Penjelasan node |
| `level` | INTEGER | Kedalaman node: 0 = root, 1 = grup, 2 = leaf |
| `is_leaf` | BOOLEAN | Penanda leaf node |
| `metadata` | JSONB | Informasi kontekstual sesuai jenis node (Tabel 4.9) |
| `created_at`, `updated_at` | TIMESTAMP | Waktu pembuatan dan pembaruan |

Kolom `metadata` bertipe JSONB dipilih karena setiap jenis tree membutuhkan atribut yang berbeda. Dengan JSONB, atribut tersebut dapat disimpan tanpa menambah kolom baru pada tabel. Isi `metadata` untuk setiap jenis node dirangkum pada Tabel 4.9.

📋 **[TABEL 4.9 Isi Kolom `metadata` per Jenis Node]**

| Jenis Node | Atribut Metadata | Contoh |
|---|---|---|
| Grup pola (Tree Pola, level 1) | `keywords` (daftar keyword) | `{"keywords": ["bpjs kesehat", "bpjs kesehatan", "bpjs"]}` |
| Leaf pola (Tree Pola, level 2) | keyword tunggal | `{"keyword": "bpjs tk"}` |
| Leaf kategori (Tree Kategori) | `kode_akun`, `jenis` (CR/DB, jika dibedakan) | `{"kode_akun": "7.3.01.15", "jenis": "CR"}` |
| Leaf perusahaan (Tree Perusahaan) | `tipe` (internal/customer/vendor), `kode_akun` default | `{"tipe": "vendor", "kode_akun": "2.1.01.01"}` |
| Node hasil kurasi otomatis | penanda asal node | `{"sumber": "feedback", ...}` |

> ⚠️ Catatan untuk Mario: contoh isi metadata di atas disederhanakan. Sebelum menyalin, cocokkan dengan isi kolom `metadata` sebenarnya di Supabase (Table Editor → `tree_nodes`) dan sesuaikan nama atributnya bila berbeda.

🖼️ **[GAMBAR 4.4 Tangkapan Layar Isi Tabel `tree_nodes` pada Supabase]**
> **Isi:** screenshot Table Editor Supabase tabel `tree_nodes`, difilter `tree_type = pola` atau `kategori`, terlihat kolom `kode`, `nama`, `parent_id`, `level`, `is_leaf`, `metadata`.
> **Cara buat:** Supabase → Table Editor → `tree_nodes` → filter → screenshot. Sembunyikan `client_id` bila perlu.

### 4.3.3 Tabel `mapping_layer`

Tabel `mapping_layer` menghubungkan dua node dari tree yang berbeda (cross-domain). Contohnya, grup pola "BPJS Kesehatan" pada Tree Pola dihubungkan dengan leaf "BPJS Kesehatan (7.3.01.12)" pada Tree Kategori. Setiap relasi juga menyimpan statistik konfirmasi yang digunakan untuk menghitung frequency-based confidence (Persamaan 2.2). Struktur kolomnya ditunjukkan pada Tabel 4.10.

📋 **[TABEL 4.10 Struktur Kolom Tabel `mapping_layer`]**

| Kolom | Tipe Data | Keterangan |
|---|---|---|
| `id` | UUID | Primary key relasi |
| `client_id` | UUID | Identitas klien |
| `source_node_id` | UUID | Node asal (misalnya grup pola atau grup perusahaan) |
| `target_node_id` | UUID | Node tujuan (node kategori) |
| `relation_type` | VARCHAR | Jenis relasi: `pola_ke_kategori` atau `perusahaan_ke_kategori` |
| `jumlah_konfirmasi_benar` | INTEGER | Berapa kali rekomendasi dari relasi ini dikonfirmasi benar oleh pengguna |
| `total_kemunculan` | INTEGER | Berapa kali relasi ini mendapat feedback (konfirmasi maupun koreksi) |
| `confidence` | NUMERIC(5,4) | Rasio `jumlah_konfirmasi_benar / total_kemunculan` |

Kombinasi `client_id`, `source_node_id`, `target_node_id`, dan `relation_type` dibuat unik sehingga tidak ada relasi ganda. Pada saat evaluasi terdapat 27 relasi, terdiri dari 24 relasi `pola_ke_kategori` (satu untuk setiap grup pola) dan 3 relasi `perusahaan_ke_kategori` (grup internal, customer, dan vendor).

### 4.3.4 Tabel `account_mapping`

Tabel `account_mapping` menyimpan pemetaan langsung dari kode atau istilah transaksi bank ke kode akun ERP. Tabel ini digunakan sebagai salah satu sumber pencarian saat KB mengubah label NLP menjadi kode akun (Subbab 4.6.5). Isi tabel setelah sinkronisasi dengan konfirmasi mitra ditunjukkan pada Tabel 4.11.

📋 **[TABEL 4.11 Isi Tabel `account_mapping`]**

| No | Kode Transaksi Bank | Kode Akun ERP | Keterangan |
|---|---|---|---|
| 1 | ADM | 7.3.01.10 | Biaya administrasi bank |
| 2 | BIFAST | 1.1.02.98 | Jalur transfer BI-FAST |
| 3 | LLG | 1.1.02.98 | Jalur transfer LLG |
| 4 | RTGS | 1.1.02.98 | Jalur transfer RTGS |
| 5 | SWITCHING | 1.1.02.98 | Jalur transfer switching |
| 6 | TOLAKAN | 1.1.02.98 | Tolakan kliring/transfer |
| 7 | BPJS | 7.3.01.12 | BPJS (default Kesehatan) |
| 8 | BSNN | 6.2.04.01 | BBM / transportasi |
| 9 | BUNGA | 7.3.01.14 | Bunga bank |
| 10 | COLD_STORAGE | 7.3.01.16 | Biaya cold storage |
| 11 | GAJI | 6.2.01.01 | Gaji |
| 12 | PAYROLL | 6.2.01.01 | Payroll |
| 13 | THR | 6.2.01.01 | Tunjangan hari raya |
| 14 | INDIHOME | 6.2.05.02 | Internet |
| 15 | TELKOM | 6.2.05.02 | Telepon |
| 16 | WIFI | 6.2.05.02 | Internet |
| 17 | JASA_SEWA | 7.3.01.17 | Jasa sewa umum |
| 18 | MTR | 7.3.01.11 | Materai |
| 19 | PAJAK | 2.1.05.01 | Pajak umum (fallback) |
| 20 | PPN | 2.1.05.01 | PPN |
| 21 | PLN | 6.2.05.01 | Listrik |
| 22 | PLNPSC | 6.2.05.01 | Listrik (pascabayar) |
| 23 | PPH | 2.1.04.01 | PPh (default Pasal 21) |
| 24 | SALDO_MIN | 7.3.01.18 | Biaya saldo minimum |
| 25 | SETOR_TUNAI | 1.1.1.01 | Setoran tunai |
| 26 | SEWA_CS | 7.3.01.15 | Sewa cold storage |

> ⚠️ Catatan untuk Mario: kolom "Keterangan" adalah ringkasan saya. Kolom `bank` di tabel ini (BCA/MANDIRI) tidak saya tampilkan; tambahkan bila perlu dari Supabase.

### 4.3.5 Tabel `coa_master`

Tabel `coa_master` menyimpan seluruh kode akun CoA mitra (322 akun) beserta nama akun, tipe akun, dan penanda akun posting. Tabel ini digunakan untuk (1) menampilkan nama akun lengkap, misalnya "7.3.01.12 – BPJS Kesehatan", pada hasil rekonsiliasi, dan (2) menyediakan daftar pilihan akun ketika pengguna mengoreksi rekomendasi atau melakukan pencocokan manual.

### 4.3.6 Tabel `transaksi`, `feedback_log`, `nlp_feedback`, dan `dokumen_upload`

Empat tabel berikut tidak menyimpan pengetahuan secara langsung, tetapi menyimpan hasil inferensi dan interaksi pengguna yang menjadi bahan feedback learning.

**a. Tabel `transaksi`.** Setiap transaksi yang diproses disimpan beserta hasil inferensinya. Kolom-kolom penting ditunjukkan pada Tabel 4.12.

📋 **[TABEL 4.12 Kolom Penting pada Tabel `transaksi`]**

| Kolom | Keterangan |
|---|---|
| `tanggal`, `keterangan`, `jenis`, `debit`, `kredit`, `saldo` | Data asli dari rekening koran |
| `status` | `auto_match`, `suggestion`, `manual` (Not Found), `confirmed`, atau `rejected` |
| `kode_akun_erp`, `nama_akun` | Kode dan nama akun hasil rekomendasi atau hasil konfirmasi |
| `nlp_confidence` | Confidence dari modul NLP |
| `kb_confidence` | Confidence aturan KB dari mapping layer |
| `metode_matching` | Aturan atau tahap yang menghasilkan rekomendasi |
| `kategori_node_id`, `vendor_customer_node_id`, `invoice_node_id` | Referensi ke node tree yang terlibat |
| `erp_payment_id` | ID payment di iDempiere setelah transaksi diposting |
| `sumber_file` | Nama dokumen asal |
| `metadata` (JSONB) | Label NLP, status UI, jalur penelusuran tree (`bottom_up_path`, `hierarchy_path`), `mapping_id`, penanda `kb_promoted` dan `kb_degraded`, data ERP, dan riwayat revisi |

**b. Tabel `feedback_log`.** Tabel ini adalah jejak audit setiap tindakan pengguna terhadap rekomendasi. Strukturnya ditunjukkan pada Tabel 4.13.

📋 **[TABEL 4.13 Struktur Kolom Tabel `feedback_log`]**

| Kolom | Keterangan |
|---|---|
| `transaksi_id` | Transaksi yang diberi feedback |
| `mapping_id` | Relasi mapping layer yang terdampak |
| `account_mapping_id` | Baris account mapping yang terdampak (jika ada) |
| `aksi` | `konfirmasi`, `tolak`, atau `manual_input` |
| `kode_akun_lama`, `kode_akun_baru` | Kode akun sebelum dan sesudah feedback |
| `catatan` | Informasi tambahan, misalnya mode posting, nama partner, nomor invoice, pola baru yang dipelajari, atau penanda REVISI |
| `created_at` | Waktu feedback |

**c. Tabel `nlp_feedback`.** Tabel ini menyimpan koreksi pengguna yang diteruskan ke modul NLP. Pada saat evaluasi tabel ini masih kosong karena seluruh koreksi selama pengujian dilakukan sebelum integrasi memori NLP diaktifkan.

> ⚠️ Catatan untuk Mario: cek lagi isi `nlp_feedback` sebelum sidang. Kalau sudah ada isinya setelah kamu testing, ubah kalimat di atas.

**d. Tabel `dokumen_upload`.** Tabel ini menyimpan nama file, hash SHA-256 isi file, ukuran, jumlah transaksi, dan bank yang terdeteksi untuk setiap dokumen yang berhasil diproses. Kolom `file_hash` dibuat unik sehingga dokumen yang sama tidak dapat diproses dua kali (Subbab 4.10.3).

### 4.3.7 Dukungan Multitenant dan Row-Level Security

Setiap tabel memiliki kolom `client_id` dan diaktifkan Row-Level Security (RLS). Dengan RLS, setiap query hanya dapat membaca dan menulis baris yang `client_id`-nya sesuai dengan klien yang sedang aktif. Seluruh tabel juga memiliki indeks pada `client_id` sehingga penyaringan per klien tetap cepat. Rancangan ini memungkinkan SIREKON digunakan oleh lebih dari satu perusahaan dalam satu basis data, dengan knowledge base yang terpisah untuk setiap perusahaan. Hal ini sesuai dengan kebutuhan mitra sebagai penyedia ERP yang melayani banyak klien.

---

## 4.4 Implementasi Empat Tree dan Mapping Layer

### 4.4.1 Komposisi Node

Sesuai perancangan pada Subbab 3.2.4, empat tree utama telah diimplementasikan dan diisi dengan pengetahuan dari mitra dan data riil. Komposisi node pada setiap tree ditunjukkan pada Tabel 4.14.

📋 **[TABEL 4.14 Komposisi Node pada Tree Knowledge Base]**

| Tree | Level 0 (Root) | Level 1 (Grup) | Level 2 (Leaf) | Total | Sumber Pengetahuan |
|---|---|---|---|---|---|
| Tree Kategori | 2 | 11 | 28 | 41 | CoA mitra dan konfirmasi mitra |
| Tree Pola | 1 | 24 | 89 | 114 | Analisis rekening koran |
| Tree Perusahaan | 1 | 3 | 36 | 40 | Analisis rekening koran dan feedback pengguna |
| Tree Invoice | – | – | – | – | Diambil langsung dari ERP iDempiere |
| **Jumlah** | | | | **195** | |

### 4.4.2 Tree Hierarki Kategori Transaksi

Tree Kategori menyimpan klasifikasi transaksi mulai dari root (Expense dan Income), grup kategori (level 1), hingga leaf node (level 2) yang memuat kode akun CoA mitra. Tree ini merupakan **tujuan akhir** inferensi: setiap aturan pada tree lain pada akhirnya menunjuk ke salah satu leaf Tree Kategori. Struktur Tree Kategori setelah konfirmasi mitra adalah sebagai berikut.

```
Root: Expense
├── Perpajakan & Pajak Negara
│   ├── Withholding Tax Art.21 (PPh 21)          (2.1.04.01)
│   ├── Withholding Tax Art.15 (PPh 15)          (2.1.04.03)
│   ├── Withholding Tax Art.23 (PPh 23)          (2.1.04.04)
│   ├── Withholding Tax Art.26 (PPh 26)          (2.1.04.05)
│   ├── Withholding Tax Art.4(2) (PPh 4(2))      (2.1.04.06)
│   ├── Withholding Tax Art.29 (PPh 29)          (2.1.04.07)
│   ├── Prepaid Tax: VAT in-Local (PPN Masukan)  (1.1.08.09)
│   └── Tax Payable: VAT-Out (PPN Keluaran)      (2.1.05.01)
├── BPJS & Jaminan Sosial
│   ├── BPJS Kesehatan                           (7.3.01.12)
│   └── BPJS Ketenagakerjaan                     (7.3.01.13)
├── Biaya Perbankan
│   ├── Bank Administration Fee                  (7.3.01.10)
│   ├── Stamp Duty (Materai)                     (7.3.01.11)
│   ├── Bank Interest Expense                    (7.3.01.14)
│   ├── Minimum Balance Fee                      (7.3.01.18)
│   └── Cross Account Bank (Tolakan)             (1.1.02.98)
├── Biaya Operasional
│   ├── Utilities-Electricity (PLN)              (6.2.05.01)
│   ├── Utilities-Water/Telephone                (6.2.05.02)
│   ├── Salary & Wages-Base Salary               (6.2.01.01)
│   ├── Transport-Transport Out                  (6.2.04.01)
│   └── Rent-Building-3rd Party                  (6.2.10.01)
├── Pendapatan & Biaya Sewa Cold Storage
│   ├── Cold Storage Rent (CR)                   (7.3.01.15)
│   └── Cold Storage Expense (DB)                (7.3.01.16)
├── Jasa Sewa Umum / Tempat
│   ├── Cold Storage Rent – Jasa Sewa Masuk (CR) (7.3.01.15)
│   └── General Rental Service (DB)              (7.3.01.17)
├── Pembayaran Vendor
│   └── Trade Payable - 3rd Party                (2.1.01.01)
├── Switching/Transfer Antar Bank
│   ├── Cross Account Bank – masuk (CR)          (1.1.02.98)
│   └── Cross Account Bank – keluar (DB)         (1.1.02.98)
└── Setoran Tunai
    └── Cash on Hand IDR                         (1.1.1.01)

Root: Income
└── Penerimaan Customer
    └── Account Receivable 3rd Party             (1.1.04.01)
```

Beberapa hal penting dari struktur ini:

1. **Leaf dibedakan berdasarkan arah transaksi.** Untuk kategori yang memiliki akun berbeda untuk uang masuk dan uang keluar, leaf diberi atribut `jenis` (CR/DB) pada metadata. Contohnya, transaksi sewa cold storage masuk (CR) dipetakan ke 7.3.01.15, sedangkan transaksi keluar (DB) dipetakan ke 7.3.01.16. Engine memilih leaf yang sesuai dengan jenis transaksi.
2. **Satu kode akun dapat muncul di beberapa leaf.** Kode 1.1.02.98 (Cross Account Bank) muncul pada kategori Tolakan dan Switching, karena keduanya dicatat pada akun yang sama tetapi berasal dari pola transaksi yang berbeda. Pemisahan ini membuat jejak penelusuran tetap informatif.
3. **Akun Section 6 dipakai sebagai default biaya operasional.** Gaji, BBM, listrik, telepon, dan sewa gedung saat ini dipetakan ke Section 6. Pilihan ini dan konsekuensinya dibahas pada Subbab 4.11.8.

🖼️ **[GAMBAR 4.5 Visualisasi Tree Hierarki Kategori Transaksi]**
> **Isi:** diagram pohon dari struktur di atas (boleh hanya root Expense dengan 2–3 cabang dibuka penuh, sisanya diringkas "…", agar muat satu halaman).
> **Cara buat:** draw.io (Arrange → Layout → Vertical Tree) atau tools mind-map. Bisa juga memakai data dari endpoint `GET /api/tree/kategori`.

### 4.4.3 Tree Hierarki Perusahaan

Tree Perusahaan menyimpan daftar entitas yang bertransaksi dengan perusahaan mitra. Root tree memiliki tiga grup:

- **Entitas internal** (4 entitas): Darbe Jaya Abadi, Darbe Inti Nusantara, Darbe Amertha Jaya, dan Darbe Alkafie Jaya Abadi. Transaksi dengan entitas internal adalah pemindahan dana antar rekening milik grup perusahaan sendiri, sehingga dicatat pada 1.1.02.98 (Cross Account Bank).
- **Customer** (12 entitas): antara lain Amertha Jaya, Panca Bersaudara, Pranafood, Kelana Makmur, Sera Food Indonesia, dan Putu Sadnyana. Kode akun default 1.1.04.01 (Account Receivable 3rd Party).
- **Vendor** (20 entitas): antara lain Ciomas Adisatwa, Bareka Lintas Indo, Bina Usaha Santosa, Sentot Prabowo, Guntur Centra, dan Wayan Suweden. Kode akun default 2.1.01.01 (Trade Payable - 3rd Party).

Tree ini digunakan pada Tahap 2 forward chaining. Jumlah entitasnya tidak tetap: ketika pengguna mencocokkan transaksi dengan Business Partner yang belum terdaftar, entitas tersebut ditambahkan sebagai leaf baru secara otomatis (Subbab 4.8.6).

🖼️ **[GAMBAR 4.6 Visualisasi Tree Hierarki Perusahaan]**
> **Isi:** root "Perusahaan" → 3 grup (Internal, Customer, Vendor) → beberapa contoh leaf per grup (cukup 3–4 per grup, sisanya "… dan N lainnya").
> **Cara buat:** draw.io. Daftar lengkap bisa diambil dari Supabase `tree_nodes` dengan `tree_type = perusahaan`.

### 4.4.4 Tree Hierarki Invoice

Tree Invoice merepresentasikan hubungan antara Business Partner dan faktur yang belum lunas (open invoice). Pada tahap pengembangan awal, tree ini diisi data faktur dummy karena akses ke ERP mitra belum tersedia. Pada implementasi akhir, data dummy tersebut dihapus, dan open invoice diambil langsung dari ERP iDempiere setiap kali dibutuhkan. Keputusan ini diambil karena status faktur di ERP selalu berubah (faktur baru dibuat, faktur lama dilunasi). Jika faktur disimpan sebagai salinan statis, KB dapat mencocokkan pembayaran ke faktur yang sebenarnya sudah lunas. Dengan pengambilan langsung, struktur Business Partner → Invoice tetap dipertahankan secara konseptual, tetapi isinya selalu mencerminkan kondisi ERP terkini.

### 4.4.5 Tree Hierarki Pola Singkatan

Tree Pola menyimpan pola keterangan transaksi. Root tree memiliki 24 grup pola (level 1). Setiap grup menyimpan daftar keyword pada metadata dan terhubung ke satu node kategori melalui relasi `pola_ke_kategori`. Setiap keyword juga disimpan sebagai leaf (level 2), sehingga jejak penelusuran dapat menunjukkan keyword spesifik yang memicu aturan. Daftar grup pola ditunjukkan pada Tabel 4.15.

📋 **[TABEL 4.15 Daftar Grup Pola pada Tree Pola]**

| No | Grup Pola | Contoh Keyword | Target Kategori (Kode Akun) |
|---|---|---|---|
| 1 | BPJS Kesehatan | bpjs kesehat, bpjs kesehatan, bpjs | BPJS Kesehatan (7.3.01.12) |
| 2 | BPJS Ketenagakerjaan | bpjs tk, jamsostek, bpjs ketenagakerjaan | BPJS Ketenagakerjaan (7.3.01.13) |
| 3 | Pajak PPh 21 | pph 21, pph21, pph | Withholding Tax Art.21 (2.1.04.01) |
| 4 | Pajak PPh 15 | pph 15, pph15 | Withholding Tax Art.15 (2.1.04.03) |
| 5 | Pajak PPh 23 | pph 23, pph23 | Withholding Tax Art.23 (2.1.04.04) |
| 6 | Pajak PPh 26 | pph 26, pph26 | Withholding Tax Art.26 (2.1.04.05) |
| 7 | Pajak PPh 4(2) | pph 4, pph4(2), pph 4(2) | Withholding Tax Art.4(2) (2.1.04.06) |
| 8 | Pajak PPh 29 | pph 29, pph29 | Withholding Tax Art.29 (2.1.04.07) |
| 9 | PPN Masukan | ppn masukan, ppn in, ppnm | Prepaid Tax: VAT in-Local (1.1.08.09) |
| 10 | Pajak / Setoran Negara | ppn, ppnk, mpn, penerimaan negara, pajak | Tax Payable: VAT-Out (2.1.05.01) |
| 11 | Biaya Admin Bank | biaya adm, adm bank, biaya transfer, biaya txn | Bank Administration Fee (7.3.01.10) |
| 12 | Biaya Materai | materai, meterai, mtr | Stamp Duty (7.3.01.11) |
| 13 | Bunga/Jasa Giro | bunga bank, jasa giro, bunga simpanan | Bank Interest Expense (7.3.01.14) |
| 14 | Biaya Saldo Minimum | saldo min, peng saldo min | Minimum Balance Fee (7.3.01.18) |
| 15 | Tolakan Kliring | tolakan, nd-biaya tolakan, nd-lainnya | Cross Account Bank (1.1.02.98) |
| 16 | PLN/Listrik | listrik, pln | Utilities-Electricity (6.2.05.01) |
| 17 | Telepon/Internet | telepon, telkom, internet, indihome, wifi | Utilities-Water/Telephone (6.2.05.02) |
| 18 | Gaji/Payroll | gaji, payroll, thr | Salary & Wages-Base Salary (6.2.01.01) |
| 19 | BBM/Transportasi | bbm, bensin, pertamina, spbu, tol | Transport-Transport Out (6.2.04.01) |
| 20 | Sewa Gedung/Kantor | sewa gedung, sewa kantor, sewa ruko | Rent-Building-3rd Party (6.2.10.01) |
| 21 | Sewa Cold Storage | sewa cs, cold storage | 7.3.01.15 (CR) / 7.3.01.16 (DB) |
| 22 | Jasa Sewa Umum | jasa sewa, sewa tempat | 7.3.01.15 (CR) / 7.3.01.17 (DB) |
| 23 | Setoran Tunai | setoran tunai, setor tunai | Cash on Hand IDR (1.1.1.01) |
| 24 | Switching/Transfer | switching, bi-fast, bif, llg, rtgs, kliring | Cross Account Bank (1.1.02.98) |

**Urutan grup pola.** Grup pola diperiksa sesuai urutan pada tabel. Grup yang lebih spesifik diletakkan lebih dahulu. Contohnya, grup PPh 23 harus diperiksa sebelum grup Pajak / Setoran Negara, karena keterangan "PPH 23" juga mengandung kata yang mirip dengan keyword pajak umum. Dengan urutan ini, transaksi PPh 23 dipetakan ke 2.1.04.04, bukan ke akun pajak umum.

**Pencocokan keyword.** Pencocokan menggunakan ekspresi reguler dengan batas kata semu:

```
(?<![a-z0-9])keyword(?![a-z0-9])
```

Pola ini mensyaratkan bahwa karakter tepat sebelum dan sesudah keyword bukan huruf atau angka. Dengan demikian, keyword "tol" tidak cocok dengan kata "tolakan", dan keyword "pln" tidak cocok dengan kata "berpulang". Pendekatan ini dipilih dibandingkan pencocokan substring biasa, karena pencocokan substring menghasilkan banyak kecocokan palsu pada keyword pendek.

🖼️ **[GAMBAR 4.7 Potongan Visualisasi Tree Hierarki Pola]**
> **Isi:** root "Pola" → 3–4 contoh grup (misalnya BPJS Ketenagakerjaan, Biaya Admin Bank, Switching/Transfer) → leaf keyword masing-masing. Tambahkan panah putus-putus dari setiap grup ke node kategori tujuannya untuk menunjukkan relasi mapping layer.
> **Cara buat:** draw.io.

### 4.4.6 Mapping Layer sebagai Penghubung Antar Tree

Mapping layer adalah lapisan yang menghubungkan tree satu dengan tree lain. Tanpa mapping layer, setiap tree hanya berupa daftar yang berdiri sendiri. Dengan mapping layer, KB dapat bernalar lintas domain, misalnya dari "keterangan mengandung keyword *bpjs tk*" (Tree Pola) menuju "akun BPJS Ketenagakerjaan 7.3.01.13" (Tree Kategori), atau dari "rekanan adalah vendor" (Tree Perusahaan) menuju "akun Trade Payable 2.1.01.01" (Tree Kategori).

Keuntungan memisahkan relasi ke dalam tabel tersendiri adalah setiap relasi dapat memiliki statistik keandalan sendiri. Dua relasi yang menuju kategori yang sama dapat memiliki confidence yang berbeda, tergantung seberapa sering masing-masing relasi dikonfirmasi benar oleh pengguna.

🖼️ **[GAMBAR 4.8 Ilustrasi Relasi Mapping Layer Antar Tree]**
> **Isi:** tiga kolom: Tree Pola (kiri), Tree Kategori (tengah), Tree Perusahaan (kanan). Garis penghubung dari grup pola ke leaf kategori diberi label `pola_ke_kategori` + contoh nilai (misal "4/4 = 1,00"), dan dari grup Customer/Vendor/Internal ke kategori diberi label `perusahaan_ke_kategori`.
> **Cara buat:** draw.io.

---

## 4.5 Arsitektur Perangkat Lunak KB Engine

### 4.5.1 Kelas `KBEngine` dan Pola Singleton

Mesin inferensi diimplementasikan dalam kelas `KBEngine` pada `kb_engine.py`. Kelas ini menggunakan pola singleton: hanya satu instance yang dibuat selama aplikasi berjalan, dan instance tersebut diperoleh melalui fungsi `get_engine()`. Pola ini dipilih agar data tree dan mapping cukup dimuat sekali ke memori dan dipakai bersama oleh seluruh permintaan, sehingga basis data tidak di-query ulang untuk setiap transaksi.

Fungsi `klasifikasi_kb_db()` menjadi pintu masuk yang dipanggil oleh pipeline. Fungsi ini menerima keterangan transaksi, jenis transaksi (CR/DB), nominal mutasi, dan output NLP, lalu meneruskannya ke metode `klasifikasi()` milik engine.

### 4.5.2 Pemuatan Data dan Mekanisme Cache

Metode `_load_all()` memuat data dari tabel `tree_nodes`, `mapping_layer`, dan `account_mapping` sekaligus, kemudian menyusunnya menjadi beberapa struktur data siap pakai dan menyimpannya di cache. Isi cache dirangkum pada Tabel 4.16.

📋 **[TABEL 4.16 Struktur Data pada Cache KB Engine]**

| Nama | Isi | Digunakan Untuk |
|---|---|---|
| `pola_rules` | Daftar aturan pola: ID grup, nama, keyword, ID node kategori tujuan, `mapping_id`, confidence, jumlah konfirmasi, dan total kemunculan | Tahap 1 |
| `kategori_lookup` | Indeks node kategori berdasarkan ID, berisi kode, nama, kode akun, dan jenis CR/DB | Penentuan kode akun |
| `kategori_by_kode` | Indeks node kategori berdasarkan kode node | Mencari kategori khusus (switching, receivable, payable) |
| `nodes_by_id` | Indeks seluruh node berdasarkan ID | Penelusuran tree bottom-up |
| `perusahaan` | Daftar entitas internal, customer, dan vendor | Tahap 2 |
| `mappings` | Seluruh baris mapping layer | Mengambil confidence relasi perusahaan |
| `account_mapping` | Pemetaan kode transaksi bank ke kode akun ERP | Tahap 3 |

Cache memiliki masa berlaku (TTL) 300 detik. Selama masih berlaku, engine tidak mengakses basis data. Selain kedaluwarsa karena TTL, cache diinvalidasi secara langsung melalui metode `invalidate_cache()` setiap kali pengguna memberikan konfirmasi atau koreksi. Dengan cara ini, aturan baru yang dipelajari dari feedback langsung berlaku untuk transaksi berikutnya, tanpa menunggu TTL habis dan tanpa me-restart server.

### 4.5.3 Mekanisme Fallback

Jika koneksi ke Supabase gagal, misalnya karena gangguan jaringan atau pemeliharaan server, engine beralih ke aturan statis pada `decision_tree_kb.py`. Aturan statis ini berisi pengetahuan yang sama dengan isi tree awal, termasuk 19 kode akun hasil konfirmasi mitra. Fallback terjadi pada dua level:

1. **Level pemuatan data.** Jika `_load_all()` gagal, metode `klasifikasi()` langsung menggunakan aturan statis.
2. **Level inisialisasi engine.** Jika engine tidak dapat dibuat sama sekali, misalnya modul basis data tidak tersedia, fungsi `klasifikasi_kb_db()` langsung menggunakan aturan statis.

Mekanisme ini menjamin sistem tetap memberikan rekomendasi walaupun basis data tidak dapat diakses (graceful degradation). Kekurangannya, selama fallback aktif, pengetahuan yang dipelajari dari feedback tidak ikut digunakan karena hanya tersimpan di basis data.

🖼️ **[GAMBAR 4.9 Diagram Alur Pemuatan Data, Cache, dan Fallback KB Engine]**
> **Isi:** flowchart: Permintaan klasifikasi → "Cache masih berlaku?" → Ya: pakai cache → Tidak: `_load_all()` dari Supabase → "Berhasil?" → Ya: simpan ke cache → klasifikasi; Tidak: aturan statis `decision_tree_kb.py`. Tambahkan cabang "Feedback pengguna → `invalidate_cache()`".
> **Cara buat:** draw.io, simbol flowchart standar.

### 4.5.4 Penelusuran Tree Secara Bottom-Up

Setiap rekomendasi KB dilengkapi jejak penalaran. Jejak ini dibuat oleh metode `_traverse_bottom_up()` yang berangkat dari sebuah leaf node, lalu naik ke node induk dengan mengikuti `parent_id`, sampai mencapai root. Hasilnya adalah dua bentuk jalur:

- `bottom_up_path`: urutan dari leaf ke root, misalnya `BPJS Ketenagakerjaan → BPJS & Jaminan Sosial → Expense`.
- `hierarchy_path`: urutan dari root ke leaf, misalnya `Expense > BPJS & Jaminan Sosial > BPJS Ketenagakerjaan`, yang ditampilkan pada antarmuka.

Penelusuran dilakukan pada dua tree sekaligus apabila tersedia: dari leaf keyword pada Tree Pola (keyword mana yang memicu aturan) dan dari leaf kategori pada Tree Kategori (akun mana yang dipilih). Untuk Tahap 2, penelusuran dilakukan dari leaf perusahaan (rekanan yang dikenali) dan leaf kategori. Jejak ini membuat setiap rekomendasi dapat dijelaskan dan diaudit (explainable), sesuatu yang tidak dimiliki oleh output model NLP saja.

🖼️ **[GAMBAR 4.10 Ilustrasi Penelusuran Tree Bottom-Up]**
> **Isi:** dua pohon kecil berdampingan. Kiri (Tree Pola): leaf "bpjs tk" → grup "BPJS Ketenagakerjaan" → root "Pola". Kanan (Tree Kategori): leaf "BPJS Ketenagakerjaan (7.3.01.13)" → "BPJS & Jaminan Sosial" → "Expense". Panah naik (bottom-up) diberi nomor 1, 2, 3. Panah horizontal dari grup pola ke leaf kategori bertuliskan "mapping layer".
> **Cara buat:** draw.io.

---

## 4.6 Mesin Inferensi Forward Chaining Empat Tahap

### 4.6.1 Alur Umum

Forward chaining adalah metode inferensi yang bergerak dari fakta menuju kesimpulan (data-driven). Pada SIREKON, fakta awal adalah keterangan transaksi, jenis transaksi (CR/DB), nominal, dan output NLP. Kesimpulan yang dicari adalah kode akun ERP. Sesuai perancangan pada Subbab 3.2.5, inferensi dilakukan dalam empat tahap berurutan. Begitu satu tahap berhasil menetapkan kode akun, tahap-tahap berikutnya tidak dijalankan.

Urutan tahap disusun berdasarkan tingkat kepastian pengetahuan: aturan pola yang eksplisit diperiksa lebih dahulu, kemudian data rekanan, kemudian label NLP yang bersifat probabilistik, dan terakhir pengguna (manual review).

🖼️ **[GAMBAR 4.11 Flowchart Forward Chaining Empat Tahap pada KB Engine]**
> **Isi:** flowchart vertikal:
> Mulai → Input (keterangan, jenis, nominal, output NLP) → Normalisasi jenis & siapkan teks →
> **Tahap 1:** "Keyword cocok dengan grup pola?" → Ya → ambil kategori dari mapping layer → (Switching? pilih leaf CR/DB) → traversal → KB_TEREALISASI → Selesai.
> Tidak → **Tahap 2:** ekstrak nama rekanan → "Internal?" → 1.1.02.98 / "Customer?" → CR 1.1.04.01, DB 2.1.01.01 / "Vendor?" → 2.1.01.01 / "Ada jalur transfer?" → CR 1.1.04.01, DB 2.1.01.01 → (cek open invoice ERP) → KB_TEREALISASI → Selesai.
> Tidak → **Tahap 3:** "Confidence NLP ≥ 0,72?" → Ya → petakan label ke kode akun → NLP_VALIDATED → Selesai.
> Tidak → **Tahap 4:** MANUAL_REVIEW (UNKNOWN) → Selesai.
> **Cara buat:** draw.io. Ini gambar paling penting di Bab 4, buat yang rapi.

### 4.6.2 Persiapan Fakta

Sebelum tahap pertama dijalankan, engine menyiapkan fakta sebagai berikut:

1. **Normalisasi jenis transaksi.** Berbagai penulisan jenis transaksi, seperti "CR", "KREDIT", "MASUK", atau "CASH_IN", diseragamkan menjadi `CR`. Penulisan seperti "DB", "DEBIT", "KELUAR", atau "CASH_OUT" diseragamkan menjadi `DB`.
2. **Teks keterangan asli** diubah ke huruf kecil untuk pencocokan.
3. **Teks hasil normalisasi NLP** juga digunakan apabila confidence NLP ≥ 0,72. Teks ini sudah melalui kamus istilah modul NLP, misalnya singkatan yang diperluas. Jika confidence NLP rendah, teks hasil normalisasi tidak digunakan agar kesalahan normalisasi tidak memicu aturan yang salah.

### 4.6.3 Tahap 1 – Aturan Deterministik Tree Pola

Pada Tahap 1, engine memeriksa setiap aturan pada `pola_rules` secara berurutan. Sebuah aturan dianggap cocok jika salah satu keyword-nya ditemukan pada teks asli atau pada teks hasil normalisasi NLP. Jika aturan cocok, engine melakukan langkah berikut:

1. **Membaca kategori tujuan** dari `target_node_id` pada relasi `pola_ke_kategori`.
2. **Menentukan kode akun.** Jika kategori tujuan adalah grup Switching/Transfer, engine menerapkan aturan konteks melalui `_resolve_switching()`, yaitu memilih leaf "masuk" untuk CR dan leaf "keluar" untuk DB. Untuk kategori lain, `_resolve_kode_akun()` mengambil kode akun dari leaf kategori. Jika target berupa grup yang memiliki beberapa leaf, engine memilih leaf yang atribut `jenis`-nya sesuai dengan jenis transaksi.
3. **Mencari leaf keyword** yang memicu aturan melalui `_match_pola_leaf_id()`.
4. **Membangun jejak penelusuran** dari leaf keyword dan leaf kategori melalui `_build_traversal_info()`.
5. **Menyertakan statistik aturan** dari mapping layer, yaitu `kb_confidence`, `kb_total_kemunculan`, dan `kb_konfirmasi_benar`, beserta `mapping_id`. Statistik ini digunakan untuk penentuan status pada Subbab 4.7.4 dan untuk pembaruan confidence ketika pengguna memberi feedback.

Hasil Tahap 1 diberi status `KB_TEREALISASI` dengan keterangan metode "KB Engine (nama grup pola)".

Selain aturan dari basis data, terdapat satu aturan tambahan untuk transaksi keluar (DB) yang mengandung "sewa gedung", "sewa kantor", atau "sewa ruko", yang dipetakan ke 6.2.10.01 (Rent-Building-3rd Party). Aturan ini berfungsi sebagai pengaman bila grup pola sewa gedung pada basis data tidak tersedia.

### 4.6.4 Tahap 2 – Resolusi Rekanan dan Pencocokan Faktur ERP

Tahap 2 dijalankan jika tidak ada pola yang cocok. Tahap ini menjawab pertanyaan "dengan siapa perusahaan bertransaksi?". Tahap 2 terdiri dari tiga langkah: ekstraksi nama rekanan, pencocokan nama dengan Tree Perusahaan, dan pencocokan faktur ERP.

**a. Ekstraksi nama rekanan**

Ekstraksi dilakukan oleh fungsi `ekstrak_nama_rekanan()` pada `rekanan_resolver.py`. Keterangan transaksi bank biasanya berisi campuran prefix jalur transaksi, kode referensi, angka, dan nama pihak. Fungsi ini membuang bagian yang bukan nama melalui langkah berikut:

1. Menghapus prefix bank. Prefix diurutkan dari yang terpanjang agar prefix panjang seperti "TRSF E-BANKING CR" dihapus utuh sebelum prefix pendek seperti "TRSF E-BANKING".
2. Menghapus kata noise, yaitu kata umum yang bukan bagian nama.
3. Menghapus token kode dan angka, yaitu angka murni, kode alfanumerik sepanjang 4–12 karakter (misalnya nomor referensi), dan token sangat pendek (≤ 2 huruf).
4. Sisa token digabung menjadi nama rekanan.

Daftar prefix bank dan kata penanda jalur transfer yang digunakan ditunjukkan pada Tabel 4.17.

📋 **[TABEL 4.17 Prefix Bank dan Penanda Jalur Transfer pada Resolusi Rekanan]**

| Jenis | Daftar |
|---|---|
| Prefix bank yang dihapus | TRSF E-BANKING CR, TRSF E-BANKING DB, TRSF E-BANKING, BYR VIA E-BANKING, SWITCHING TRANSFER DR, SWITCHING TRANSFER KE, SWITCHING TRANSFER, SWITCHING KE, SWITCHING DR, SWITCHING, BI-FAST TRANSFER, BI-FAST, BIF, SETORAN TUNAI, TRANSFER VIA LLG |
| Penanda jalur transfer | TRSF, SWITCHING, BI-FAST, BIFAST, BIF, LLG, RTGS, KBB, KLIRING |

Kata "TRANSFER" sengaja tidak dimasukkan sebagai penanda jalur transfer karena juga muncul pada keterangan biaya, misalnya "BIAYA TRANSFER SME". Jika kata tersebut dijadikan penanda, transaksi biaya transfer akan salah dianggap sebagai pembayaran ke rekanan.

Contoh proses ekstraksi ditunjukkan pada Tabel 4.18.

📋 **[TABEL 4.18 Contoh Langkah Ekstraksi Nama Rekanan]**

| Langkah | Transaksi A | Transaksi B |
|---|---|---|
| Keterangan asli | TRSF E-BANKING PUTU SADNYANA | SWITCHING TRANSFER KE 009 SENTOT PRABOWO |
| Setelah prefix dihapus | PUTU SADNYANA | KE 009 SENTOT PRABOWO |
| Setelah kode, angka, dan noise dihapus | PUTU SADNYANA | SENTOT PRABOWO |
| Hasil | PUTU SADNYANA | SENTOT PRABOWO |

Jika seluruh token habis terbuang, misalnya pada keterangan "TRSF E-BANKING BAYAR JASA TEMPAT 3 KALI" yang hanya berisi kata kerja, angka, dan kata umum, fungsi mengembalikan nama kosong dan Tahap 2 tidak menghasilkan rekomendasi.

**b. Pencocokan dengan Tree Perusahaan**

Nama yang diekstrak dicocokkan dengan daftar entitas pada Tree Perusahaan dengan urutan prioritas pada Tabel 4.19. Urutan ini ditetapkan berdasarkan arahan mitra: pemindahan dana internal diperiksa paling awal karena paling berisiko jika salah dicatat sebagai piutang atau utang.

📋 **[TABEL 4.19 Urutan Prioritas Resolusi Rekanan]**

| Prioritas | Kondisi | Kode Akun | Keterangan Metode |
|---|---|---|---|
| 1 | Nama cocok dengan entitas internal | 1.1.02.98 (Cross Account Bank) | Entitas Internal |
| 2a | Nama cocok dengan customer, transaksi CR | 1.1.04.01 (Account Receivable 3rd Party) | Master Customer |
| 2b | Nama cocok dengan customer, transaksi DB | 2.1.01.01 (Trade Payable - 3rd Party) | Master Customer → Vendor |
| 3 | Nama cocok dengan vendor | 2.1.01.01 (Trade Payable - 3rd Party) | Master Vendor |
| 4a | Nama tidak terdaftar, ada penanda jalur transfer, transaksi CR | 1.1.04.01 | Aturan Bisnis CR → Customer |
| 4b | Nama tidak terdaftar, ada penanda jalur transfer, transaksi DB | 2.1.01.01 | Aturan Bisnis DB → Vendor |

Prioritas 2b menangani kasus ketika perusahaan mengirim uang kepada pihak yang terdaftar sebagai customer. Uang keluar kepada pihak luar diperlakukan sebagai pembayaran utang, sehingga dicatat pada akun Trade Payable. Prioritas 4 adalah aturan bisnis default: transfer masuk dari pihak yang tidak dikenal paling mungkin adalah pembayaran dari customer, sedangkan transfer keluar paling mungkin adalah pembayaran kepada vendor.

Selain kode akun, hasil Tahap 2 juga membawa statistik relasi `perusahaan_ke_kategori` dari mapping layer, `perusahaan_node_id` sebagai referensi rekanan, dan jejak penelusuran dari leaf perusahaan ke kategori.

**c. Pencocokan faktur ERP**

Setelah rekanan dikenali, engine memanggil `match_invoice()` untuk mencari open invoice di ERP iDempiere. Fungsi ini mengambil hingga 20 open invoice milik Business Partner yang namanya mengandung nama rekanan, lalu memeriksa dua kriteria secara berurutan:

1. **Nomor invoice teridentifikasi:** nomor dokumen invoice tercantum pada keterangan transaksi.
2. **Nama rekanan dan nominal tepat:** nominal mutasi sama dengan sisa tagihan (selisih kurang dari Rp1).

Jika salah satu kriteria terpenuhi, nomor invoice, ID invoice, nominal, dan kriteria kecocokan ditambahkan ke hasil, serta keterangan metode diberi tambahan "+ Faktur ERP". Akun ditetapkan 1.1.04.01 untuk invoice penjualan dan 2.1.01.01 untuk invoice pembelian. Jika rekanan tidak dikenali tetapi nomor invoice ditemukan, engine tetap mengembalikan hasil berdasarkan invoice tersebut. Jika ERP tidak dapat diakses, fungsi ini tidak mengembalikan hasil dan klasifikasi tetap berjalan tanpa informasi faktur.

Hasil Tahap 2 diberi status `KB_TEREALISASI`.

### 4.6.5 Tahap 3 – Validasi Label NLP

Tahap 3 dijalankan jika Tahap 1 dan 2 tidak berhasil, tetapi confidence NLP ≥ τ (τ = 0,72). Pada tahap ini KB memvalidasi label NLP dengan memetakannya ke kode akun melalui `_resolve_nlp_kategori()`. Pencarian dilakukan berurutan pada empat sumber:

1. Pemetaan `MAPPING_LABEL_NLP_KE_COA` (39 label, Tabel 4.23).
2. Nama node pada Tree Kategori.
3. Tabel `account_mapping`.
4. Konversi statis sebagai cadangan terakhir.

Setelah kode akun diperoleh, engine mencari leaf kategori yang sesuai dan membangun jejak penelusurannya. Hasil Tahap 3 diberi status `NLP_VALIDATED`.

Ambang 0,72 ditetapkan oleh modul NLP berdasarkan kalibrasi model. Label dengan confidence di bawah ambang tersebut tidak digunakan secara langsung oleh KB, karena kemungkinan salahnya terlalu besar untuk dijadikan dasar posting akun.

### 4.6.6 Tahap 4 – Manual Review

Transaksi yang tidak cocok dengan pola, rekanannya tidak dikenali dan tidak mengandung penanda jalur transfer, serta confidence NLP-nya di bawah 0,72 diberi status `MANUAL_REVIEW` dengan kode akun `UNKNOWN`. Transaksi ini ditampilkan sebagai Not Found pada antarmuka. Pengguna kemudian melakukan pencocokan manual, dan hasil pencocokan tersebut menjadi bahan pembelajaran KB melalui feedback loop (Subbab 4.8).

### 4.6.7 Struktur Output KB Engine

Setiap hasil inferensi dikembalikan dalam struktur data yang seragam, apa pun tahap yang menghasilkannya. Field-field utama ditunjukkan pada Tabel 4.20.

📋 **[TABEL 4.20 Struktur Output KB Engine]**

| Field | Keterangan | Contoh |
|---|---|---|
| `kode_akun` | Kode akun hasil inferensi | 7.3.01.13 |
| `kategori_prediksi` | Kode dan nama akun | 7.3.01.13 - BPJS Ketenagakerjaan |
| `status` | `KB_TEREALISASI`, `NLP_VALIDATED`, atau `MANUAL_REVIEW` | KB_TEREALISASI |
| `metode` | Aturan yang menghasilkan rekomendasi | KB Engine (Pola BPJS Ketenagakerjaan) |
| `nama_pihak` | Nama rekanan hasil ekstraksi (Tahap 2) | Ciomas Adisatwa |
| `kategori_node_id`, `pola_node_id`, `perusahaan_node_id` | Referensi node yang terlibat | (UUID) |
| `mapping_id`, `mapping_relation` | Relasi mapping layer yang digunakan | pola_ke_kategori |
| `kb_confidence`, `kb_total_kemunculan`, `kb_konfirmasi_benar` | Statistik keandalan aturan | 1,00 / 4 / 4 |
| `invoice_no`, `invoice_id`, `invoice_kriteria` | Informasi faktur ERP (jika cocok) | – |
| `bottom_up_path`, `hierarchy_path` | Jejak penelusuran tree | Expense > BPJS & Jaminan Sosial > BPJS Ketenagakerjaan |

### 4.6.8 Contoh Penelusuran Inferensi

Untuk memperjelas cara kerja forward chaining, Tabel 4.21 menunjukkan empat transaksi riil BCA yang diselesaikan pada tahap berbeda.

📋 **[TABEL 4.21 Contoh Alur Inferensi pada Transaksi Riil BCA]**

| Keterangan Transaksi | Jenis | Label NLP (Confidence) | Tahap Penyelesaian | Kode Akun | Jejak Penelusuran Bottom-Up | Status |
|---|---|---|---|---|---|---|
| TRSF E-BANKING 89000/BPJS TK | DB | BPJSKET (0,81) | Tahap 1: Pola BPJS Ketenagakerjaan | 7.3.01.13 | BPJS Ketenagakerjaan → BPJS & Jaminan Sosial → Expense | Auto Match |
| TRSF E-BANKING CIOMAS ADISATWA | DB | PAYABLE_VENDOR (0,83) | Tahap 2: Master Vendor | 2.1.01.01 | Trade Payable - 3rd Party → Pembayaran Vendor → Expense | Auto Match |
| TRSF E-BANKING PUTU SADNYANA | CR | RECEIVABLE_CUSTOMER (0,64) | Tahap 2: Master Customer | 1.1.04.01 | Account Receivable 3rd Party → Penerimaan Customer → Income | Suggestion |
| TRSF E-BANKING BAYAR JASA TEMPAT 3 KALI | CR | REVENUE_OTHER (0,54) | Tahap 4: Manual Review | – | – | Not Found |

Penjelasan langkah demi langkah untuk masing-masing transaksi:

**Transaksi 1 – "TRSF E-BANKING 89000/BPJS TK" (DB).**
1. Tahap 1: teks diperiksa terhadap seluruh grup pola. Keyword "bpjs tk" cocok dengan grup Pola BPJS Ketenagakerjaan. Grup BPJS Kesehatan tidak cocok karena keyword-nya ("bpjs kesehat", "bpjs kesehatan") tidak muncul.
2. Mapping layer menunjuk ke leaf BPJS Ketenagakerjaan dengan kode akun 7.3.01.13.
3. Penelusuran bottom-up menghasilkan jalur "BPJS Ketenagakerjaan → BPJS & Jaminan Sosial → Expense".
4. Tahap 2–4 tidak dijalankan. Karena confidence NLP 0,81 ≥ 0,72, status akhirnya Auto Match.

**Transaksi 2 – "TRSF E-BANKING CIOMAS ADISATWA" (DB).**
1. Tahap 1: tidak ada keyword yang cocok.
2. Tahap 2: prefix "TRSF E-BANKING" dihapus sehingga nama rekanan "CIOMAS ADISATWA". Nama tidak ditemukan pada grup internal dan customer, tetapi ditemukan pada grup vendor.
3. Kode akun 2.1.01.01 (Trade Payable). Pencocokan open invoice dilakukan ke ERP.
4. Confidence NLP 0,83 ≥ 0,72, sehingga status Auto Match.

**Transaksi 3 – "TRSF E-BANKING PUTU SADNYANA" (CR).**
1. Tahap 1: tidak ada keyword yang cocok.
2. Tahap 2: nama rekanan "PUTU SADNYANA" ditemukan pada grup customer. Karena transaksi CR, kode akun 1.1.04.01.
3. Confidence NLP hanya 0,64, dan relasi customer belum memenuhi syarat aturan teruji. Status akhirnya Suggestion. KB tetap memberikan rekomendasi yang benar, tetapi pengguna diminta memverifikasinya.

**Transaksi 4 – "TRSF E-BANKING BAYAR JASA TEMPAT 3 KALI" (CR).**
1. Tahap 1: tidak ada keyword yang cocok. Keyword grup Jasa Sewa Umum adalah "jasa sewa" dan "sewa tempat", sedangkan keterangan berisi "jasa tempat".
2. Tahap 2: ekstraksi nama rekanan tidak menghasilkan nama, karena seluruh token setelah prefix dibuang dianggap kata umum atau angka. Karena tidak ada nama rekanan, aturan default jalur transfer juga tidak diterapkan.
3. Tahap 3: confidence NLP 0,54 < 0,72, sehingga label NLP tidak digunakan.
4. Tahap 4: status MANUAL_REVIEW, ditampilkan sebagai Not Found. Setelah pengguna mencocokkannya secara manual, KB mempelajari frasa "jasa tempat kali" sebagai pola baru (lihat Tabel 4.27 dan Skenario 1 pada Subbab 4.8.8).

---

## 4.7 Integrasi dengan Modul NLP dan Penentuan Status Rekonsiliasi

### 4.7.1 Kontrak Data NLP ke Knowledge Base

Agar dua modul yang dikembangkan oleh anggota berbeda dapat bekerja bersama, disepakati format data yang dikirim NLP ke KB. Format tersebut ditunjukkan pada Tabel 4.22.

📋 **[TABEL 4.22 Format Data Output NLP yang Diterima Knowledge Base]**

| Field | Tipe | Keterangan | Contoh |
|---|---|---|---|
| `teks_asli` | String | Keterangan transaksi asli | TRSF E-BANKING 89000/BPJS TK |
| `teks_bersih` | String | Keterangan setelah normalisasi kamus istilah | arahdb trsf ebanking bpjs tk |
| `kategori_nlp` | String | Label hasil klasifikasi (39 label) | BPJSKET |
| `confidence` | Float | Probabilitas label dari SVM terkalibrasi | 0,81 |
| `confidence_tinggi` | Boolean | `true` jika confidence ≥ 0,72 | true |

> ⚠️ Catatan untuk Mario: contoh `teks_bersih` di atas hanya ilustrasi; minta contoh persisnya ke Abror atau cetak dari `normalisasi_teks()`.

### 4.7.2 Alur Routing

Integrasi diimplementasikan pada fungsi `proses_transaksi_batch()` di `service.py`. Untuk setiap transaksi dalam satu dokumen, alurnya adalah:

1. **Pemeriksaan memori koreksi NLP.** Sebelum memanggil model, sistem memeriksa tabel `nlp_feedback`. Jika keterangan yang sama pernah dikoreksi pengguna, label hasil koreksi langsung digunakan dengan confidence 0,99.
2. **Klasifikasi NLP.** Jika tidak ada di memori, model NLP mengklasifikasikan teks dengan masukan berupa penanda arah (`arahdb` atau `arahcr`) yang digabung dengan teks hasil normalisasi. Penanda arah membantu model membedakan transaksi masuk dan keluar dengan keterangan yang mirip.
3. **Penerusan ke KB.** Seluruh output NLP, baik confidence tinggi maupun rendah, diteruskan ke KB Engine. Tidak ada transaksi yang langsung diputuskan oleh NLP.
4. **Forward chaining.** KB Engine menjalankan empat tahap seperti pada Subbab 4.6.
5. **Penentuan status.** Fungsi `tentukan_status_rekonsiliasi()` menetapkan status akhir (Subbab 4.7.4).
6. **Penyimpanan.** Transaksi beserta status, kode akun, confidence NLP, confidence KB, metode, referensi node, dan jejak penelusuran disimpan ke tabel `transaksi`.

Dengan alur ini, confidence NLP berperan dua kali: sebagai syarat penggunaan label NLP pada Tahap 3, dan sebagai salah satu gerbang penentuan status.

### 4.7.3 Pemetaan Label NLP ke Kode Akun

Pemetaan 39 label NLP ke kode akun CoA mitra disimpan pada `MAPPING_LABEL_NLP_KE_COA` dan ditunjukkan pada Tabel 4.23.

📋 **[TABEL 4.23 Pemetaan 39 Label NLP ke Kode Akun CoA Mitra]**

| No | Label NLP | Kode Akun | No | Label NLP | Kode Akun |
|---|---|---|---|---|---|
| 1 | RECEIVABLE_CUSTOMER | 1.1.04.01 | 21 | REPAIR_MAINT | 7.1.15.06 |
| 2 | PAYABLE_VENDOR | 2.1.01.01 | 22 | ADM | 7.3.01.10 |
| 3 | INTERNAL_TRANSFER | 1.1.02.98 | 23 | MTR | 7.3.01.11 |
| 4 | LOAN | 2.2.01.03 | 24 | BPJSKES | 7.3.01.12 |
| 5 | BANK_CHARGE | 7.3.01.10 | 25 | BPJSKET | 7.3.01.13 |
| 6 | BANK_INTEREST | 7.3.01.14 | 26 | PPH21 | 2.1.04.01 |
| 7 | TAX | 2.1.05.01 | 27 | PPH15 | 2.1.04.03 |
| 8 | SALARY | 7.1.01.01 | 28 | PPH23 | 2.1.04.04 |
| 9 | EMP_BENEFIT | 7.1.02.01 | 29 | PPH26 | 2.1.04.05 |
| 10 | UTILITIES | 7.1.05.01 | 30 | PPH4_2 | 2.1.04.06 |
| 11 | COMMUNICATION | 7.1.06.01 | 31 | PPH29 | 2.1.04.07 |
| 12 | TRANSPORT | 7.1.04.01 | 32 | PPNM | 1.1.08.09 |
| 13 | OFFICE_GENERAL | 7.1.07.03 | 33 | PPNK | 2.1.05.01 |
| 14 | OTHER_EXPENSE | 7.3.01.08 | 34 | TOLAKAN | 1.1.02.98 |
| 15 | PETTY_CASH | 1.1.1.97 | 35 | BUNGA | 7.3.01.14 |
| 16 | REVENUE_OTHER | 4.1.01.08 | 36 | SEWA_CS | 7.3.01.15 |
| 17 | CASH_DEPOSIT | 1.1.1.99 | 37 | COLD_STORAGE | 7.3.01.16 |
| 18 | TRAVEL | 7.1.03.01 | 38 | JASA_SEWA | 7.3.01.17 |
| 19 | INSURANCE | 7.1.09.01 | 39 | SALDO_MIN | 7.3.01.18 |
| 20 | RENT | 7.1.10.01 | | | |

Label nomor 1–21 merupakan 21 label awal modul NLP, sedangkan label nomor 22–39 merupakan 18 label tambahan hasil konfirmasi mitra (label PAJAK umum tidak dijadikan label tersendiri karena belum memiliki kode akun). Transaksi yang pada data acuan berlabel PERLU_REVIEW tidak termasuk dalam 39 label ini.

Perlu dicatat bahwa beberapa label umum dari 21 label awal (SALARY, UTILITIES, TRANSPORT) dipetakan ke Section 7, sedangkan grup pola yang sama pada Tree Kategori dipetakan ke Section 6. Perbedaan ini menjadi salah satu sumber ketidaksesuaian pada evaluasi dan dibahas pada Subbab 4.11.8.

### 4.7.4 Penentuan Status Rekonsiliasi dengan Mekanisme Dual-Gate

Setelah KB mengembalikan hasil inferensi, setiap transaksi diberi satu dari tiga status resmi: Auto Match, Suggestion, atau Not Found. Penentuan status menggunakan mekanisme dual-gate, yaitu dua gerbang yang dapat meloloskan transaksi menjadi Auto Match:

1. **Gerbang NLP:** confidence NLP ≥ 0,72.
2. **Gerbang KB:** aturan KB yang digunakan sudah teruji melalui feedback pengguna, yaitu sudah mendapat feedback minimal 3 kali (N ≥ 3) dengan confidence ≥ 0,80.

Kedua ambang KB didefinisikan sebagai konstanta `KB_MIN_OCCURRENCES = 3` dan `KB_CONFIDENCE_THRESHOLD = 0,80`. Ambang 0,80 sengaja dibuat lebih tinggi dari ambang NLP (0,72), dan syarat N ≥ 3 ditambahkan agar aturan yang baru dikonfirmasi satu atau dua kali tidak langsung dipercaya. Tanpa syarat N, satu kali konfirmasi saja sudah menghasilkan confidence 1/1 = 1,00 dan aturan langsung lolos.

Selain dua gerbang tersebut, terdapat pemeriksaan **aturan terdegradasi** (`kb_degraded`), yaitu aturan pola yang sudah pernah mendapat feedback (N ≥ 1) tetapi confidence-nya di bawah 0,80. Kondisi ini berarti aturan tersebut pernah dikoreksi pengguna. Aturan lengkap ditunjukkan pada Tabel 4.24 dan dievaluasi dari atas ke bawah.

📋 **[TABEL 4.24 Aturan Penentuan Status Rekonsiliasi (Dual-Gate)]**

| Urutan | Kondisi | Status UI | Warna | Penanda |
|---|---|---|---|---|
| 1 | KB tidak menemukan kode akun valid (status MANUAL_REVIEW), berapa pun confidence NLP | Not Found | Merah | – |
| 2 | Aturan pola KB terdegradasi: N ≥ 1 dan confidence KB < 0,80 | Suggestion | Kuning | `kb_degraded` |
| 3 | Confidence NLP ≥ 0,72 | Auto Match | Hijau | – |
| 4 | Confidence NLP < 0,72, aturan KB teruji: N ≥ 3 dan confidence KB ≥ 0,80 | Auto Match | Hijau | `kb_promoted` |
| 5 | Selain kondisi di atas (confidence NLP < 0,72 dan aturan belum teruji) | Suggestion | Kuning | – |

Urutan pemeriksaan ini memiliki alasan tersendiri:

- **Not Found diperiksa pertama** karena tanpa kode akun yang valid, transaksi tidak dapat diposting ke ERP walaupun NLP yakin terhadap labelnya.
- **Aturan terdegradasi diperiksa sebelum gerbang NLP.** Jika urutannya dibalik, aturan yang sudah pernah dikoreksi pengguna dapat kembali menjadi Auto Match hanya karena NLP memberi confidence tinggi. Hal ini berbahaya karena kesalahan yang sama akan terus terposting tanpa diperiksa.
- **Gerbang KB diperiksa setelah gerbang NLP** karena gerbang KB hanya dibutuhkan untuk menaikkan transaksi yang confidence NLP-nya rendah.

Contoh penerapan aturan ini pada beberapa kasus ditunjukkan pada Tabel 4.25.

📋 **[TABEL 4.25 Contoh Penentuan Status pada Beberapa Kasus]**

| Kasus | Confidence NLP | Hasil KB | Statistik Aturan (benar/N) | Aturan yang Berlaku | Status |
|---|---|---|---|---|---|
| Transaksi BPJS TK | 0,81 | 7.3.01.13 (Tahap 1) | 0/0 | Urutan 3 | Auto Match |
| Transaksi gaji, aturan Gaji/Payroll sudah dikonfirmasi 4 kali | 0,59 | 6.2.01.01 (Tahap 1) | 4/4 = 1,00 | Urutan 4 | Auto Match (dipromosikan) |
| Transaksi listrik, aturan PLN pernah dikoreksi | 0,56 | 6.2.05.01 (Tahap 1) | 0/1 = 0,00 | Urutan 2 | Suggestion (terdegradasi) |
| Penerimaan dari customer | 0,64 | 1.1.04.01 (Tahap 2) | belum teruji | Urutan 5 | Suggestion |
| Jasa tempat | 0,54 | UNKNOWN (Tahap 4) | – | Urutan 1 | Not Found |

🖼️ **[GAMBAR 4.12 Flowchart Penentuan Status Rekonsiliasi Dual-Gate]**
> **Isi:** flowchart belah ketupat berurutan: "Kode akun valid?" (Tidak → Not Found/merah) → "Aturan pola terdegradasi? (N≥1 & conf<0,80)" (Ya → Suggestion/kuning) → "Conf NLP ≥ 0,72?" (Ya → Auto Match/hijau) → "Aturan KB teruji? (N≥3 & conf≥0,80)" (Ya → Auto Match/hijau, label 'dipromosikan') → Suggestion/kuning.
> **Cara buat:** draw.io, kotak hasil diberi warna sesuai status di UI.

### 4.7.5 Penyimpanan Hasil Rekonsiliasi

Setelah status ditetapkan, transaksi disimpan ke tabel `transaksi`. Status UI dipetakan ke status basis data sebagai berikut: Auto Match → `auto_match`, Suggestion → `suggestion`, Not Found → `manual`. Setelah pengguna memberi feedback, statusnya berubah menjadi `confirmed` (Dikonfirmasi) atau `rejected` (Dikoreksi). Kolom `metadata` menyimpan informasi yang dibutuhkan untuk feedback loop dan audit, antara lain label NLP, status UI awal, `mapping_id`, penanda `kb_promoted` dan `kb_degraded`, informasi target ERP, serta `bottom_up_path` dan `hierarchy_path`.

---

## 4.8 Implementasi Feedback Loop (Feedback Learning)

### 4.8.1 Konsep Feedback Learning pada SIREKON

Feedback loop adalah mekanisme yang membuat knowledge base belajar dari keputusan pengguna. Setiap kali staf keuangan mengonfirmasi atau mengoreksi rekomendasi, sistem melakukan tiga hal: (1) memperbarui confidence aturan yang digunakan, (2) menambahkan pengetahuan baru ke tree jika diperlukan, dan (3) meneruskan koreksi ke modul NLP. Dengan mekanisme ini, sistem semakin akurat seiring penggunaan tanpa perlu pengembang menulis aturan baru secara manual.

🖼️ **[GAMBAR 4.13 Siklus Feedback Loop pada Knowledge Base]**
> **Isi:** diagram siklus melingkar: Rekomendasi KB → Pengguna (Konfirmasi / Koreksi / Pencocokan Manual) → Pembaruan confidence mapping layer → Kurasi tree (rekanan, pola, kategori baru) → Invalidasi cache → Rekomendasi KB berikutnya lebih akurat. Cabang samping: Koreksi → `nlp_feedback` → Model NLP.
> **Cara buat:** draw.io.

### 4.8.2 Alur Konfirmasi

Konfirmasi dilakukan melalui endpoint `POST /api/transaksi/{id}/konfirmasi`. Endpoint ini digunakan untuk dua keperluan: menyetujui rekomendasi Auto Match atau Suggestion, dan menyimpan hasil pencocokan manual transaksi Not Found. Data yang dikirim frontend ditunjukkan pada Tabel 4.26.

📋 **[TABEL 4.26 Data yang Dikirim pada Permintaan Konfirmasi]**

| Field | Keterangan |
|---|---|
| `kode_akun_baru` | Kode akun pilihan pengguna (opsional; jika kosong, kode akun rekomendasi dipakai) |
| `posting_mode` | Pola pencocokan: `charge`, `invoice`, atau `bank_transfer` |
| `bp_id`, `bp_name` | Business Partner ERP yang dipilih |
| `invoice_id`, `invoice_no` | Open invoice yang dipilih |
| `from_bank_id`, `to_bank_id` | Rekening asal dan tujuan (untuk transfer bank) |
| `catatan`, `dikonfirmasi_oleh` | Catatan dan identitas pengguna |

Langkah-langkah yang dijalankan backend:

1. **Menentukan kode akun final.** Jika pengguna memilih akun, akun tersebut dipakai. Jika tidak, kode akun ditentukan dari pola pencocokan: transfer bank → 1.1.02.98; invoice pada transaksi CR → 1.1.04.01 jika ada invoice atau 1.1.05.01 (Other Receivable, sebagai penerimaan yang belum dialokasikan) jika tidak ada invoice; invoice pada transaksi DB → 2.1.01.01. Jika bukan ketiganya, kode akun rekomendasi KB yang dipakai.
2. **Menjalankan feedback KB** melalui `catat_feedback_kb()`, yang memperbarui confidence dan melakukan kurasi otomatis (Subbab 4.8.5 dan 4.8.6).
3. **Memperbarui transaksi** menjadi `confirmed`, beserta kode akun final, data partner/invoice/rekening pada metadata, dan referensi node hasil kurasi.
4. **Mencatat audit** ke `feedback_log` dengan aksi `konfirmasi` (atau `manual_input` untuk transaksi Not Found), kode akun lama dan baru, serta catatan seperti mode posting, partner, invoice, dan pola baru yang dipelajari.
5. **Meneruskan koreksi ke NLP** jika kode akun final berbeda dari rekomendasi awal (Subbab 4.8.7).
6. **Memposting ke ERP** melalui `_post_payment_to_erp()` dan menyimpan `erp_payment_id` (Subbab 4.9).

🖼️ **[GAMBAR 4.14 Sequence Diagram Proses Konfirmasi Transaksi]**
> **Isi:** lifeline: Pengguna, Frontend, Backend (FastAPI), KBEngine, Supabase, Modul NLP, ERP iDempiere. Pesan berurutan: klik Konfirmasi → POST /konfirmasi → catat_feedback_kb → update mapping_layer & tree_nodes → invalidate_cache → update transaksi → insert feedback_log → (jika beda) catat_koreksi_tunggal ke NLP → post_payment ke ERP → return payment_id → update erp_payment_id → respons ke frontend → status "Dikonfirmasi".
> **Cara buat:** draw.io atau PlantUML/Mermaid sequence diagram.

### 4.8.3 Alur Koreksi

Koreksi dilakukan melalui endpoint `POST /api/transaksi/{id}/tolak`. Endpoint ini digunakan ketika pengguna menilai rekomendasi KB salah dan memilih kode akun yang benar. Langkahnya serupa dengan konfirmasi, dengan perbedaan utama pada pembaruan confidence: relasi yang menghasilkan rekomendasi salah hanya bertambah `total_kemunculan`-nya, sehingga confidence-nya turun. Transaksi ditandai Dikoreksi pada antarmuka, kode akun yang benar disimpan, dan koreksi dicatat ke `feedback_log` dengan aksi `tolak`. Pada saat yang sama, kode akun yang benar dipelajari sebagai pengetahuan baru melalui kurasi otomatis.

### 4.8.4 Alur Revisi

Revisi dilakukan melalui endpoint `POST /api/transaksi/{id}/revisi`. Fitur ini dibutuhkan karena pengguna dapat salah mengonfirmasi atau mengoreksi transaksi. Langkah-langkahnya adalah:

1. Jika transaksi sudah diposting ke ERP (memiliki `erp_payment_id`), backend membatalkan payment tersebut di iDempiere melalui `void_payment()` dengan doc-action `VO`.
2. Riwayat pembatalan disimpan pada metadata (`voided_erp_payment_ids`), beserta jumlah revisi, pelaku revisi, dan catatan revisi.
3. Status transaksi dikembalikan ke status awal sebelum dikonfirmasi (Auto Match, Suggestion, atau Not Found), dan `erp_payment_id` dikosongkan sehingga transaksi dapat diproses ulang.
4. Revisi dicatat ke `feedback_log` dengan penanda "REVISI".

Dengan alur ini, data pada SIREKON dan ERP tetap konsisten: tidak ada payment di ERP yang tertinggal ketika transaksi di SIREKON sudah dibuka kembali.

### 4.8.5 Pembaruan Frequency-Based Confidence

Sesuai Persamaan 2.2, confidence sebuah relasi dihitung sebagai:

```
confidence = jumlah_konfirmasi_benar / total_kemunculan
```

Pembaruan dilakukan oleh metode `_bump_mapping_row()`:

- **Konfirmasi (rekomendasi benar):** `jumlah_konfirmasi_benar` + 1 dan `total_kemunculan` + 1.
- **Koreksi (rekomendasi salah):** hanya `total_kemunculan` + 1.

Contoh: relasi dengan 3 konfirmasi dari 4 kemunculan memiliki confidence 3/4 = 0,75. Jika dikonfirmasi lagi menjadi 4/5 = 0,80. Jika justru dikoreksi menjadi 3/5 = 0,60.

Relasi yang diperbarui ditentukan dari `mapping_id` yang tersimpan pada metadata transaksi saat inferensi. Dengan demikian, feedback selalu diberikan kepada aturan yang benar-benar menghasilkan rekomendasi tersebut. Setelah pembaruan, cache engine langsung diinvalidasi.

### 4.8.6 Kurasi Otomatis Knowledge Base

Selain memperbarui confidence, metode `catat_feedback_kb()` juga menambahkan pengetahuan baru ke tree. Terdapat empat jenis kurasi:

**1. Penyelesaian leaf `PERLU_REVIEW`.** Jika transaksi berasal dari leaf kategori yang belum memiliki kode akun pasti, lalu dikonfirmasi pengguna dengan kode akun tertentu, kode akun pada leaf tersebut diperbarui secara permanen. Leaf tersebut tidak lagi berstatus `PERLU_REVIEW` untuk transaksi berikutnya.

**2. Penambahan rekanan baru.** Jika pengguna mencocokkan transaksi dengan Business Partner yang belum ada pada Tree Perusahaan, nama Business Partner (setelah dibersihkan dari kata seperti "PT" atau "CV") ditambahkan sebagai leaf baru. Rekanan ditempatkan pada grup customer untuk transaksi CR atau grup vendor untuk transaksi DB. Transaksi berikutnya dengan rekanan yang sama akan langsung dikenali pada Tahap 2.

**3. Pembelajaran pola baru.** Jika transaksi Not Found dicocokkan secara manual, atau rekomendasinya dikoreksi, sistem mengekstrak frasa pola dari keterangan transaksi melalui `_ekstrak_pola_feedback()`. Langkah ekstraksinya:
   - menghapus prefix bank;
   - mengganti tanda baca dengan spasi;
   - membuang angka murni dan kode referensi alfanumerik;
   - membuang token ≤ 2 huruf (kecuali singkatan penting seperti "ac", "hr", "atk");
   - membuang kata umum (stopword) seperti "trsf", "bayar", "pembayaran", "ke", "dari", "pt", "cv", nama bank, "biaya", dan "transaksi";
   - mengambil maksimal 4 kata pertama yang tersisa, dengan syarat panjang frasa minimal 4 huruf.

   Frasa tersebut ditambahkan sebagai keyword baru pada grup pola yang sudah terhubung ke kategori tujuan. Jika belum ada grup pola yang menuju kategori tersebut, sistem membuat grup pola baru dengan kode `POLA_FB_<kode akun>` beserta relasi baru pada mapping layer dengan statistik awal 1/1 (confidence 1,00).

**4. Pembuatan leaf kategori baru.** Jika kode akun yang dipilih pengguna belum ada pada Tree Kategori, sistem membuat leaf baru dengan kode `KAT_COA_<kode akun>` di bawah root Expense (untuk DB) atau Income (untuk CR).

Contoh ekstraksi frasa pola ditunjukkan pada Tabel 4.27.

📋 **[TABEL 4.27 Contoh Ekstraksi Frasa Pola dari Feedback Pengguna]**

| Keterangan Transaksi | Token Dibuang | Frasa Pola Hasil |
|---|---|---|
| TRSF E-BANKING BAYAR JASA TEMPAT 3 KALI | TRSF E-BANKING (prefix), BAYAR (stopword), 3 (angka) | jasa tempat kali |
| BYR VIA E-BANKING 0860 PLN JATIM | BYR VIA E-BANKING (prefix), 0860 (angka) | pln jatim |
| cleaning RestRoom JA DADANG SETIAWAN | JA (≤ 2 huruf) | cleaning restroom dadang setiawan |

Karena relasi baru dimulai dengan N = 1, aturan dual-gate (N ≥ 3) membuat transaksi serupa berikutnya tetap tampil sebagai Suggestion sampai pola tersebut dikonfirmasi minimal tiga kali. Dengan demikian, kurasi otomatis tidak langsung menghasilkan posting otomatis dari satu kali feedback.

🖼️ **[GAMBAR 4.15 Flowchart Kurasi Otomatis Knowledge Base]**
> **Isi:** flowchart dari "Feedback pengguna diterima": → perbarui confidence relasi lama (`_bump_mapping_row`) → "Leaf PERLU_REVIEW?" → Ya: isi kode akun leaf → "Ada Business Partner baru?" → Ya: tambah leaf Tree Perusahaan → "Not Found / dikoreksi?" → Ya: ekstrak frasa pola → "Ada grup pola ke kategori tujuan?" → Ya: tambah keyword; Tidak: buat grup POLA_FB_ + relasi baru 1/1 → "Kode akun ada di Tree Kategori?" → Tidak: buat leaf KAT_COA_ → invalidasi cache → selesai.
> **Cara buat:** draw.io.

### 4.8.7 Penerusan Koreksi ke Modul NLP

Jika kode akun final berbeda dari rekomendasi awal, koreksi tersebut juga diteruskan ke modul NLP melalui fungsi `catat_koreksi_tunggal()` milik Pool 2. Koreksi disimpan pada tabel `nlp_feedback`, lalu model NLP dimuat ulang melalui `reload_nlp_model()`. Pada pemrosesan berikutnya, keterangan yang sama akan langsung mendapat label hasil koreksi dari memori (confidence 0,99). Dengan demikian, satu tindakan pengguna memperbaiki dua modul sekaligus: aturan pada KB dan label pada NLP.

### 4.8.8 Simulasi Pertumbuhan dan Penurunan Confidence

Untuk menunjukkan perilaku feedback loop terhadap aturan dual-gate, dilakukan simulasi pada tiga skenario.

**Skenario 1 – Pola baru dari transaksi Not Found.** Pengguna mencocokkan transaksi "TRSF E-BANKING BAYAR JASA TEMPAT" ke akun 7.3.01.17. Sistem membuat pola baru dengan statistik awal 1/1.

📋 **[TABEL 4.28 Simulasi Skenario 1: Pola Baru dari Transaksi Not Found]**

| Iterasi | Konfirmasi Benar | Total Kemunculan (N) | Confidence | Status Transaksi Serupa Berikutnya |
|---|---|---|---|---|
| Pola dibuat | 1 | 1 | 1,00 | Suggestion (N < 3) |
| Konfirmasi ke-1 | 2 | 2 | 1,00 | Suggestion (N < 3) |
| Konfirmasi ke-2 | 3 | 3 | 1,00 | Auto Match (N ≥ 3, conf ≥ 0,80) |

**Skenario 2 – Relasi yang dikonfirmasi bertahap.** Sebuah relasi dimulai dengan 1 konfirmasi dari 2 kemunculan.

📋 **[TABEL 4.29 Simulasi Skenario 2: Relasi yang Dikonfirmasi Bertahap]**

| Iterasi | Konfirmasi Benar | Total Kemunculan (N) | Confidence | Status Transaksi Serupa Berikutnya |
|---|---|---|---|---|
| Awal | 1 | 2 | 0,50 | Suggestion (terdegradasi) |
| Konfirmasi ke-1 | 2 | 3 | 0,67 | Suggestion (conf < 0,80) |
| Konfirmasi ke-2 | 3 | 4 | 0,75 | Suggestion (conf < 0,80) |
| Konfirmasi ke-3 | 4 | 5 | 0,80 | Auto Match |

**Skenario 3 – Relasi yang dikoreksi.** Sebuah relasi dengan 4 konfirmasi dari 5 kemunculan dikoreksi dua kali.

📋 **[TABEL 4.30 Simulasi Skenario 3: Relasi yang Dikoreksi]**

| Iterasi | Konfirmasi Benar | Total Kemunculan (N) | Confidence | Status Transaksi Serupa Berikutnya |
|---|---|---|---|---|
| Awal | 4 | 5 | 0,80 | Auto Match |
| Koreksi ke-1 | 4 | 6 | 0,67 | Suggestion (terdegradasi) |
| Koreksi ke-2 | 4 | 7 | 0,57 | Suggestion (terdegradasi) |

Skenario 1 dan 2 menunjukkan bahwa aturan baru atau aturan yang pernah salah tidak langsung dipercaya, tetapi dipromosikan menjadi Auto Match setelah terbukti benar secara berulang. Skenario 3 menunjukkan bahwa satu koreksi sudah cukup untuk menurunkan aturan dari Auto Match menjadi Suggestion. Sifat ini disengaja: bagi sistem akuntansi, biaya memposting transaksi ke akun yang salah lebih besar daripada biaya meminta pengguna memeriksa satu transaksi tambahan. Oleh karena itu, kenaikan kepercayaan dibuat lambat dan penurunannya dibuat cepat.

🖼️ **[GAMBAR 4.16 Grafik Perubahan Confidence pada Tiga Skenario Simulasi]**
> **Isi:** line chart, sumbu X = iterasi, sumbu Y = confidence (0–1). Tiga garis untuk skenario 1–3. Garis horizontal putus-putus di 0,80 (ambang KB). Beri tanda titik di iterasi saat N mencapai 3.
> **Cara buat:** Excel / Google Sheets dari data Tabel 4.28–4.30.

### 4.8.9 Bukti Penerapan Feedback Loop pada Basis Data

Feedback loop telah diuji melalui aplikasi. Kondisi mapping layer setelah pengujian ditunjukkan pada Tabel 4.31.

📋 **[TABEL 4.31 Kondisi Mapping Layer Setelah Feedback Pengguna]**

| Relasi | Konfirmasi Benar | Total Kemunculan (N) | Confidence | Status Aturan |
|---|---|---|---|---|
| Pola Gaji/Payroll → Salary & Wages (6.2.01.01) | 4 | 4 | 1,00 | Teruji, dipromosikan menjadi Auto Match |
| Pola BBM/Transportasi → Transport-Transport Out (6.2.04.01) | 2 | 2 | 1,00 | Belum teruji (N < 3) |
| Pola PLN/Listrik → Utilities-Electricity (6.2.05.01) | 0 | 1 | 0,00 | Terdegradasi (dikoreksi ke 7.1.05.01) |
| Grup Customer → Account Receivable 3rd Party (1.1.04.01) | 0 | 1 | 0,00 | Pernah dikoreksi ke 1.1.04.02 |

Relasi Gaji/Payroll telah dikonfirmasi benar empat kali sehingga memenuhi syarat aturan teruji. Pada evaluasi (Subbab 4.11), satu transaksi gaji dengan confidence NLP 0,59 tetap berstatus Auto Match karena promosi ini. Sebaliknya, relasi PLN/Listrik pernah dikoreksi dari 6.2.05.01 ke 7.1.05.01, sehingga confidence-nya 0,00 dan transaksi listrik berikutnya ditampilkan sebagai Suggestion. Koreksi ini sejalan dengan penjelasan mitra bahwa listrik kantor dicatat pada Section 7.

Rekap aksi pada tabel `feedback_log` ditunjukkan pada Tabel 4.32.

📋 **[TABEL 4.32 Rekap Aksi Pengguna pada Tabel `feedback_log`]**

| Aksi | Jumlah | Keterangan |
|---|---|---|
| Konfirmasi | 10 | Rekomendasi disetujui |
| Tolak | 5 | 2 koreksi kode akun dan 3 revisi |
| Input manual | 1 | Pencocokan manual transaksi Not Found |
| **Jumlah** | **16** | |

🖼️ **[GAMBAR 4.17 Tabel `mapping_layer` Sebelum dan Sesudah Feedback Pengguna]**
> **Isi:** dua screenshot berdampingan (a) sebelum dan (b) sesudah, menampilkan baris relasi yang sama dengan kolom `jumlah_konfirmasi_benar`, `total_kemunculan`, `confidence`.
> **Cara buat:** di Supabase, catat/screenshot satu relasi (misal Pola BBM 2/2). Lalu di aplikasi, konfirmasi 1 transaksi BBM lagi → refresh Supabase → screenshot (3/3). Ini sekaligus membuktikan BBM naik jadi teruji.

🖼️ **[GAMBAR 4.18 Isi Tabel `feedback_log` pada Supabase]**
> **Isi:** screenshot tabel `feedback_log` yang menunjukkan kolom `aksi`, `kode_akun_lama`, `kode_akun_baru`, `catatan` (termasuk satu baris REVISI dan satu baris dengan `pola_baru=`).
> **Cara buat:** Supabase Table Editor → screenshot.

---

## 4.9 Integrasi Dua Arah dengan ERP iDempiere

### 4.9.1 Klien REST API dan Autentikasi

Integrasi dengan ERP mitra diimplementasikan pada kelas `IDempiereClient` di `erp_idempiere.py`, yang terhubung ke sandbox iDempiere milik Avolut. Autentikasi menggunakan Bearer token. Saat pertama kali dibutuhkan, klien meminta token dengan kredensial yang disimpan pada variabel lingkungan (tidak disimpan di kode). Token berlaku sekitar satu jam, sehingga klien memperbaruinya secara otomatis sekitar 55 menit setelah token diterbitkan. Jika pembaruan gagal, klien meminta token baru dari awal. Dengan mekanisme ini, pengguna tidak pernah mengalami kegagalan karena token kedaluwarsa.

Integrasi bersifat dua arah: **menarik** data dari ERP (Business Partner, open invoice, rekening bank, charge) untuk inferensi dan antarmuka, serta **mengirim** hasil rekonsiliasi ke ERP (payment, bank transfer, void). Endpoint ERP yang digunakan ditunjukkan pada Tabel 4.33.

📋 **[TABEL 4.33 Endpoint REST API ERP iDempiere yang Digunakan]**

| Fungsi | Metode | Endpoint iDempiere | Kegunaan di SIREKON |
|---|---|---|---|
| Autentikasi | POST | `/auth/tokens`, `/auth/refresh` | Memperoleh dan memperbarui token |
| Business Partner | GET | `/models/c_bpartner` | Daftar rekanan pada modal pencocokan manual |
| Open invoice | GET | `/models/sirekon_openinvoice` | Pencocokan faktur Tahap 2 dan pilihan invoice pada modal |
| Rekening bank | GET | `/models/c_bankaccount` | Pilihan rekening asal/tujuan |
| Charge | GET | `/models/c_charge` | Referensi kategori biaya ERP |
| Posting payment | POST | `/models/c_payment` | Membuat AR Receipt atau AP Payment (doc-action CO) |
| Bank transfer | POST | `/processes/c_bankstatement-banktransfer` | Transfer antar rekening perusahaan |
| Void payment | PUT | `/models/c_payment/{id}` | Membatalkan payment (doc-action VO) saat revisi |

### 4.9.2 Pemetaan Kode Akun ke Charge ERP

Di iDempiere, transaksi biaya dan pendapatan yang tidak berkaitan dengan invoice diposting menggunakan charge (`C_Charge_ID`). Setiap charge sudah terhubung dengan akun tertentu di ERP. Oleh karena itu, kode akun hasil rekonsiliasi harus diterjemahkan menjadi ID charge. Penerjemahan dilakukan oleh fungsi `_resolve_charge_from_coa()` dengan tiga lapis pencarian:

1. **Pemetaan khusus** untuk akun hasil konfirmasi mitra dan sub-varian pajak (Tabel 4.34).
2. **Pemetaan persis** dari kode akun ke charge utama per kategori.
3. **Pemetaan berdasarkan prefix** kelompok akun, misalnya semua akun berawalan 6.2.01 atau 7.1.01 dipetakan ke charge SALARY. Lapis ini membuat akun Section 6 maupun Section 7 tetap dapat diposting.

📋 **[TABEL 4.34 Contoh Pemetaan Kode Akun ke C_Charge_ID ERP]**

| Kode Akun | Charge ERP | C_Charge_ID |
|---|---|---|
| 7.3.01.10 (ADM), 7.3.01.11 (MTR), 7.3.01.18 (SALDO_MIN) | BANK_CHARGE | 1000013 |
| 7.3.01.12 (BPJSKES), 7.3.01.13 (BPJSKET) | EMP_BENEFIT | 1000022 |
| 7.3.01.14 (Bunga) – CR | BANK_INTEREST | 1000014 |
| 7.3.01.14 (Bunga) – DB | BANK_INTEREST_TAX | 1000015 |
| 7.3.01.15 (SEWA_CS), 7.3.01.17 (JASA_SEWA) | RENT | 1000034 |
| 7.3.01.16 (COLD_STORAGE) | OTHER_EXPENSE | 1000027 |
| 2.1.04.01 (PPh 21) | TAX_PPH21 | 1000017 |
| 2.1.04.04 (PPh 23) | TAX_PPH23 | 1000018 |
| 2.1.04.06 (PPh 4(2)) | TAX_PPH4_2 | 1000019 |
| 2.1.05.01 (PPN Keluaran), 1.1.08.09 (PPN Masukan), PPh 15/26/29 | TAX (PPN) | 1000016 |
| 1.1.02.98 (Cross Account Bank) | INTERNAL_TRANSFER | 1000010 |
| 1.1.05.01 (penerimaan customer tanpa invoice) | RECEIVABLE_CUSTOMER | 1000009 |
| 6.2.01.xx / 7.1.01.xx (gaji) | SALARY | 1000021 |
| 6.2.05.xx / 7.1.05.xx (utilitas) | UTILITIES | 1000023 |

Untuk PPh Pasal 15, 26, dan 29 serta PPN Masukan, ERP sandbox belum memiliki charge khusus sehingga digunakan charge pajak umum sebagai fallback.

### 4.9.3 Tiga Pola Posting ke ERP

Setelah transaksi dikonfirmasi, fungsi `_post_payment_to_erp()` memposting transaksi ke ERP dengan salah satu dari tiga pola pada Tabel 4.35.

📋 **[TABEL 4.35 Tiga Pola Posting Transaksi ke ERP iDempiere]**

| Pola | Digunakan Untuk | Dokumen ERP yang Dibuat | Data Utama yang Dikirim |
|---|---|---|---|
| Charge | Biaya dan pendapatan lain (admin bank, BPJS, pajak, gaji, dan sebagainya) | AR Receipt (CR) atau AP Payment (DB) dengan charge | Rekening bank, Business Partner, nominal, `C_Charge_ID`, tanggal, keterangan |
| Invoice | Pembayaran vendor atau penerimaan customer | AR Receipt atau AP Payment yang dialokasikan ke invoice | Rekening bank, Business Partner, nominal, `C_Invoice_ID`; jika CR tanpa invoice dipakai charge penerimaan customer belum teralokasi |
| Transfer bank | Pemindahan dana antar rekening/kas perusahaan | Bank Transfer (AP Payment di rekening asal dan AR Receipt di rekening tujuan) | Rekening asal, rekening tujuan, nominal, charge Cross Account Bank |

Beberapa aturan tambahan diterapkan saat posting:

- **Jenis dokumen** ditentukan dari arah transaksi: CR menjadi AR Receipt (`C_DocType_ID` 1000008), DB menjadi AP Payment (`C_DocType_ID` 1000009).
- **Rekening bank** ditentukan dari bank asal dokumen (BCA → 1000002, Mandiri → 1000003, Kas → 1000001), kecuali pengguna memilih rekening lain.
- **Business Partner default** adalah entitas internal perusahaan (`BP_SW_INTERNAL`) apabila transaksi charge tidak memiliki lawan transaksi yang spesifik. Hal ini memenuhi arahan mitra bahwa posting harus mencantumkan Business Partner.
- **Charge dan invoice tidak boleh diisi bersamaan** dalam satu payment, sesuai aturan iDempiere.
- **Rekening asal dan tujuan transfer tidak boleh sama.**
- Seluruh dokumen langsung diselesaikan (doc-action `CO`) dan diberi keterangan berawalan "SIREKON" agar mudah ditelusuri di ERP.

🖼️ **[GAMBAR 4.19 Sequence Diagram Posting Transaksi ke ERP iDempiere]**
> **Isi:** Backend → "Sudah ada erp_payment_id?" (Ya → lewati) → tentukan pola (charge / invoice / transfer) → resolve charge/rekening/BP → POST ke iDempiere → terima ID payment → simpan `erp_payment_id`. Tambahkan alur revisi: PUT doc-action VO.
> **Cara buat:** draw.io atau Mermaid.

### 4.9.4 Pencegahan Posting Ganda dan Konsistensi Data

Sebelum memposting, sistem memeriksa apakah transaksi sudah memiliki `erp_payment_id`. Jika sudah, posting dilewati sehingga satu transaksi rekening koran tidak pernah menghasilkan dua payment di ERP, misalnya ketika pengguna menekan tombol konfirmasi dua kali. ID payment dari ERP disimpan sebagai bukti posting. Jika transaksi kemudian direvisi, payment tersebut dibatalkan (void) di ERP dan `erp_payment_id` dikosongkan, sehingga transaksi dapat diposting ulang dengan data yang benar. Jika posting gagal, misalnya karena koneksi ERP terputus, transaksi tetap tersimpan sebagai Dikonfirmasi di SIREKON dan pesan kesalahan dikembalikan ke antarmuka.

🖼️ **[GAMBAR 4.20 Payment Hasil Posting SIREKON pada ERP iDempiere]**
> **Isi:** screenshot jendela Payment di iDempiere (sandbox Avolut) yang menunjukkan dokumen dengan Description "SIREKON …", Business Partner, rekening bank, charge/invoice, nominal, dan status Completed. Kalau bisa tambahkan satu screenshot dokumen berstatus Voided hasil revisi.
> **Cara buat:** login ke web iDempiere sandbox → Payment → cari Description "SIREKON".

---

## 4.10 Implementasi Suggestion System pada Aplikasi Web

### 4.10.1 Arsitektur Deployment

Aplikasi web SIREKON terdiri dari empat komponen yang terpisah: frontend React di Vercel, backend FastAPI di Azure App Service, basis data Supabase, dan ERP iDempiere milik mitra. Frontend tidak pernah mengakses basis data maupun ERP secara langsung; seluruh akses melalui REST API backend. Pemisahan ini menjaga kredensial basis data dan ERP tetap berada di sisi server. Backend di Azure diperbarui secara otomatis setiap ada pembaruan kode pada repositori.

🖼️ **[GAMBAR 4.21 Arsitektur Deployment Aplikasi SIREKON]**
> **Isi:** Browser pengguna → Vercel (React frontend) → HTTPS → Azure App Service (FastAPI: Pool 1 + Pool 2 + Pool 3) → (a) Supabase PostgreSQL, (b) ERP iDempiere sandbox Avolut. Tambahkan GitHub → (auto-deploy) → Azure dan Vercel.
> **Cara buat:** draw.io dengan ikon resmi Azure/Vercel/Supabase (opsional).

### 4.10.2 Endpoint REST API Backend

Endpoint backend yang berkaitan dengan modul KB ditunjukkan pada Tabel 4.36.

📋 **[TABEL 4.36 Endpoint REST API Backend SIREKON]**

| No | Endpoint | Metode | Fungsi |
|---|---|---|---|
| 1 | `/api/health` | GET | Memeriksa status layanan |
| 2 | `/api/reconcile-pdf` | POST | Mengunggah PDF rekening koran lalu menjalankan ekstraksi tabel, NLP, dan KB |
| 3 | `/api/reconcile-transactions` | POST | Memproses daftar transaksi dalam format JSON |
| 4 | `/api/transaksi` | GET | Mengambil riwayat transaksi, dapat difilter berdasarkan status |
| 5 | `/api/transaksi/{id}` | GET | Mengambil detail satu transaksi |
| 6 | `/api/transaksi/{id}/konfirmasi` | POST | Mengonfirmasi rekomendasi atau menyimpan pencocokan manual, lalu posting ke ERP |
| 7 | `/api/transaksi/{id}/tolak` | POST | Mengoreksi kode akun |
| 8 | `/api/transaksi/{id}/revisi` | POST | Membuka kembali transaksi dan membatalkan payment di ERP |
| 9 | `/api/coa` | GET | Mengambil daftar akun dari `coa_master` |
| 10 | `/api/erp/partners` | GET | Mengambil Business Partner dari ERP |
| 11 | `/api/erp/invoices` | GET | Mengambil open invoice dari ERP |
| 12 | `/api/erp/bank-accounts` | GET | Mengambil rekening bank dari ERP |
| 13 | `/api/tree/{tree_type}` | GET | Mengambil struktur tree tertentu |
| 14 | `/api/stats` | GET | Mengambil statistik rekonsiliasi |

### 4.10.3 Pencegahan Unggah Dokumen Ganda

Saat dokumen PDF diunggah, backend menghitung hash SHA-256 dari isi file dan mencocokkannya dengan tabel `dokumen_upload`. Jika hash yang sama sudah ada, backend menolak permintaan dengan kode HTTP 409 dan pesan yang menyebutkan nama file serta tanggal dokumen tersebut pernah diunggah. Pemeriksaan berdasarkan isi file, bukan nama file, sehingga dokumen yang sama dengan nama berbeda tetap terdeteksi. Fitur ini mencegah transaksi yang sama tercatat dua kali di SIREKON dan terposting dua kali ke ERP.

🖼️ **[GAMBAR 4.22 Pesan Penolakan Dokumen yang Sudah Pernah Diunggah]**
> **Cara buat:** unggah ulang PDF yang sama di aplikasi → screenshot pesan error yang muncul.

### 4.10.4 Alur Penggunaan Aplikasi

Aplikasi terdiri dari tiga langkah yang ditampilkan pada indikator di bagian atas halaman:

1. **01 Upload Dokumen.** Pengguna memilih atau menyeret file PDF rekening koran.
2. **02 Ekstraksi & NLP.** Sistem menampilkan hasil ekstraksi tabel dan pratinjau klasifikasi NLP. Transaksi dipisahkan menjadi dua kelompok: confidence ≥ 0,72 dan < 0,72.
3. **03 Rekonsiliasi ERP.** Sistem menampilkan hasil akhir forward chaining beserta status setiap transaksi.

🖼️ **[GAMBAR 4.23 Halaman Upload Dokumen]**
> **Cara buat:** screenshot halaman langkah 01.

🖼️ **[GAMBAR 4.24 Halaman Pratinjau Ekstraksi dan NLP]**
> **Cara buat:** screenshot langkah 02 setelah unggah PDF BCA, terlihat pemisahan confidence ≥ 0,72 dan < 0,72.

### 4.10.5 Halaman Hasil Rekonsiliasi

Halaman hasil menampilkan kartu ringkasan jumlah transaksi per status (Auto Match, Suggestion, Not Found, Dikonfirmasi, dan Dikoreksi) dan tabel transaksi. Tabel memuat tanggal, keterangan, nominal, akun CoA ERP, confidence, dan status berwarna (hijau, kuning, merah). Pengguna dapat memfilter tabel berdasarkan status, sehingga dapat memfokuskan pemeriksaan pada transaksi Suggestion dan Not Found. Untuk transaksi yang diselesaikan oleh aturan KB, sistem menampilkan jejak penelusuran tree, misalnya "Expense > BPJS & Jaminan Sosial > BPJS Ketenagakerjaan", dan metode yang digunakan, sehingga pengguna memahami alasan rekomendasi sebelum menyetujuinya.

🖼️ **[GAMBAR 4.25 Halaman Hasil Rekonsiliasi dengan Status Auto Match, Suggestion, dan Not Found]**
> **Cara buat:** screenshot langkah 03 yang menampilkan kartu ringkasan dan tabel dengan ketiga warna status sekaligus.

🖼️ **[GAMBAR 4.26 Detail Transaksi dengan Jejak Penelusuran Tree]**
> **Cara buat:** buka satu transaksi Tahap 1 (misal BPJS TK) → screenshot bagian yang memperlihatkan hierarchy path dan metode.

### 4.10.6 Modal Validasi dan Pencocokan Manual

Ketika pengguna membuka sebuah transaksi, sistem menampilkan modal validasi.

**a. Transaksi Auto Match dan Suggestion.** Pengguna dapat menekan tombol konfirmasi jika rekomendasi sudah benar, atau memilih akun CoA pengganti jika rekomendasi salah. Daftar akun diambil dari `coa_master` dan dapat dicari berdasarkan kode atau nama.

**b. Transaksi Not Found.** Pengguna memilih salah satu dari tiga pola pencocokan sesuai arahan mitra:

1. **Akun CoA / Charge**, untuk biaya dan pendapatan. Pengguna memilih akun dari daftar CoA, lalu sistem memetakan akun tersebut ke charge ERP.
2. **Rekanan & Open Invoice**, untuk pembayaran vendor atau penerimaan customer. Pengguna memilih Business Partner dari ERP, lalu memilih open invoice milik partner tersebut. Untuk transaksi masuk tanpa invoice, penerimaan dicatat sebagai penerimaan customer yang belum dialokasikan dan dapat dialokasikan ke invoice kemudian di ERP.
3. **Transfer Bank**, untuk pemindahan dana antar rekening atau kas perusahaan. Pengguna memilih rekening asal dan tujuan dari daftar rekening ERP.

Setiap pilihan pengguna pada modal ini menjadi bahan feedback learning (Subbab 4.8.6): rekanan baru masuk ke Tree Perusahaan, dan frasa keterangan masuk ke Tree Pola.

🖼️ **[GAMBAR 4.27 Modal Validasi Transaksi Suggestion]**
> **Cara buat:** screenshot modal saat membuka transaksi kuning.

🖼️ **[GAMBAR 4.28 Modal Pencocokan Manual Transaksi Not Found dengan Tiga Pola ERP]**
> **Isi:** idealnya 3 sub-gambar (a) tab Akun CoA/Charge, (b) tab Rekanan & Open Invoice dengan daftar invoice dari ERP, (c) tab Transfer Bank.
> **Cara buat:** screenshot masing-masing tab.

### 4.10.7 Modal Revisi

Transaksi yang sudah Dikonfirmasi atau Dikoreksi dapat dibuka kembali melalui tombol revisi. Modal revisi menampilkan peringatan bahwa payment di ERP akan dibatalkan (void) apabila transaksi sudah terposting, dan menyediakan kolom catatan alasan revisi. Setelah revisi, transaksi kembali ke status awal dan dapat divalidasi ulang.

🖼️ **[GAMBAR 4.29 Modal Revisi Transaksi dan Pembatalan Payment ERP]**
> **Cara buat:** screenshot modal revisi pada transaksi yang sudah dikonfirmasi dan terposting.

---

## 4.11 Evaluasi Kinerja Sistem

### 4.11.1 Dataset Evaluasi

Evaluasi menggunakan 606 transaksi riil dari perusahaan mitra. Komposisi dataset ditunjukkan pada Tabel 4.37.

📋 **[TABEL 4.37 Komposisi Dataset Evaluasi]**

| Bank | CR (Masuk) | DB (Keluar) | Jumlah |
|---|---|---|---|
| BCA | 139 | 198 | 337 |
| Mandiri | 76 | 193 | 269 |
| **Jumlah** | **215** | **391** | **606** |

Setiap transaksi memiliki label acuan (ground truth) yang disusun oleh tim dan divalidasi bersama mitra. Label acuan kemudian dipetakan ke kode akun melalui `MAPPING_LABEL_NLP_KE_COA` (Tabel 4.23) untuk dibandingkan dengan kode akun hasil sistem. Distribusi label acuan ditunjukkan pada Tabel 4.38.

📋 **[TABEL 4.38 Distribusi Label Acuan pada Dataset Evaluasi]**

| Label | Jumlah | Label | Jumlah |
|---|---|---|---|
| PAYABLE_VENDOR | 164 | ADM | 10 |
| RECEIVABLE_CUSTOMER | 150 | EMP_BENEFIT | 7 |
| LOAN | 44 | CASH_DEPOSIT | 5 |
| PERLU_REVIEW | 40 | TRANSPORT | 5 |
| SALARY | 36 | OTHER_EXPENSE | 5 |
| BPJSKES | 24 | OFFICE_GENERAL | 4 |
| INTERNAL_TRANSFER | 24 | BANK_INTEREST | 3 |
| BPJSKET | 22 | BUNGA | 3 |
| BANK_CHARGE | 21 | TOLAKAN, UTILITIES, REVENUE_OTHER, MTR, REPAIR_MAINT | 2 per label |
| PETTY_CASH | 14 | SALDO_MIN, COMMUNICATION, TRAVEL | 1 per label |
| TAX | 12 | **Jumlah** | **606** |

Dataset didominasi transaksi pembayaran vendor (27,1%) dan penerimaan customer (24,8%). Sebanyak 40 transaksi berlabel PERLU_REVIEW karena keterangannya tidak cukup untuk menentukan akun tanpa informasi tambahan. Transaksi ini diikutkan dalam perhitungan distribusi status, tetapi tidak diikutkan dalam perhitungan akurasi karena tidak memiliki kode akun acuan.

🖼️ **[GAMBAR 4.30 Grafik Distribusi Label Acuan Dataset Evaluasi]** *(opsional)*
> **Cara buat:** bar chart horizontal dari Tabel 4.38 di Excel.

### 4.11.2 Skenario dan Metrik Evaluasi

Evaluasi dilakukan secara end-to-end menggunakan pipeline yang sama dengan aplikasi, yaitu model NLP 39 label, KB Engine yang membaca tree dan mapping layer dari Supabase (termasuk hasil feedback pada Tabel 4.31), dan aturan dual-gate. Evaluasi dijalankan tanpa menulis ke basis data agar tidak mengubah knowledge base. Pencocokan faktur ERP tidak diaktifkan agar hasil evaluasi dapat diulang dan tidak bergantung pada kondisi faktur di ERP saat evaluasi dijalankan. Evaluasi dilakukan pada 6 Desember 2026.

Metrik yang digunakan didefinisikan pada Tabel 4.39.

📋 **[TABEL 4.39 Definisi Metrik Evaluasi]**

| Metrik | Rumus | Makna |
|---|---|---|
| Proporsi status | jumlah transaksi berstatus X / total transaksi | Seberapa banyak transaksi yang dapat diproses otomatis, perlu verifikasi, atau perlu pencocokan manual |
| Coverage | (Auto Match + Suggestion) / total transaksi | Seberapa banyak transaksi yang mendapat rekomendasi kode akun |
| Akurasi | jumlah rekomendasi dengan kode akun = kode akun acuan / jumlah rekomendasi yang dievaluasi | Ketepatan rekomendasi; dihitung hanya pada transaksi yang mendapat rekomendasi dan memiliki kode akun acuan |
| Akurasi per status | akurasi yang dihitung terpisah untuk Auto Match dan Suggestion | Apakah pemisahan status sesuai dengan tingkat risiko kesalahan |
| Kontribusi per tahap | jumlah transaksi yang diselesaikan tahap k / total transaksi | Peran setiap tahap forward chaining |

**Catatan validitas.** Model NLP dilatih menggunakan data riil yang sama. Oleh karena itu, akurasi Tahap 3, yang sepenuhnya bergantung pada label NLP, kemungkinan lebih tinggi daripada kinerja pada data baru. Sebaliknya, aturan Tahap 1 dan Tahap 2 disusun dari analisis pola dan daftar rekanan, bukan dilatih dari label acuan, sehingga akurasinya lebih mencerminkan kinerja sebenarnya.

### 4.11.3 Distribusi Status Rekonsiliasi

Distribusi status hasil evaluasi ditunjukkan pada Tabel 4.40.

📋 **[TABEL 4.40 Distribusi Status Rekonsiliasi]**

| Status | BCA (n = 337) | Mandiri (n = 269) | Total (n = 606) |
|---|---|---|---|
| Auto Match | 297 (88,13%) | 202 (75,09%) | 499 (82,34%) |
| Suggestion | 37 (10,98%) | 7 (2,60%) | 44 (7,26%) |
| Not Found | 3 (0,89%) | 60 (22,30%) | 63 (10,40%) |
| **Coverage** | **334 (99,11%)** | **209 (77,70%)** | **543 (89,60%)** |

Secara keseluruhan, 89,60% transaksi memperoleh rekomendasi kode akun dan 82,34% dapat langsung diproses sebagai Auto Match. Artinya, dari 606 transaksi, staf keuangan hanya perlu memverifikasi 44 transaksi Suggestion dan mencocokkan secara manual 63 transaksi Not Found, tanpa perlu memeriksa satu per satu seluruh transaksi.

Perbedaan antar bank cukup besar. Pada BCA, hanya 3 transaksi (0,89%) yang Not Found. Pada Mandiri, 60 transaksi (22,30%) Not Found. Seluruh 60 transaksi tersebut memiliki confidence NLP di bawah 0,72, dan tidak satu pun transaksi Mandiri yang diselesaikan pada Tahap 2. Penyebabnya adalah format keterangan Mandiri yang berupa catatan bebas tanpa prefix jalur transfer (Tabel 4.4), sehingga aturan resolusi rekanan yang disusun dari pola BCA tidak dapat diterapkan. Sebanyak 28 dari 60 transaksi Not Found Mandiri juga berlabel PERLU_REVIEW pada data acuan, yang berarti keterangannya memang tidak cukup untuk menentukan akun tanpa informasi tambahan. Dengan kata lain, hampir setengah transaksi Not Found Mandiri memang seharusnya diperiksa manual.

🖼️ **[GAMBAR 4.31 Grafik Distribusi Status Rekonsiliasi per Bank]**
> **Isi:** stacked bar chart (100%), dua batang (BCA, Mandiri) + satu batang Total; segmen hijau Auto Match, kuning Suggestion, merah Not Found, beri label persentase.
> **Cara buat:** Excel dari Tabel 4.40.

### 4.11.4 Distribusi Confidence NLP per Status

Untuk memastikan bahwa status yang diberikan sejalan dengan keyakinan model, dihitung distribusi confidence NLP pada setiap status (Tabel 4.41).

📋 **[TABEL 4.41 Distribusi Confidence NLP per Status Rekonsiliasi]**

| Rentang Confidence NLP | Auto Match | Suggestion | Not Found |
|---|---|---|---|
| 0,00 – < 0,30 | 0 | 0 | 19 |
| 0,30 – < 0,50 | 0 | 7 | 12 |
| 0,50 – < 0,60 | 1 | 13 | 24 |
| 0,60 – < 0,72 | 0 | 24 | 8 |
| 0,72 – < 0,80 | 134 | 0 | 0 |
| 0,80 – < 0,90 | 364 | 0 | 0 |
| **Rata-rata** | **0,816** | **0,583** | **0,445** |
| **Minimum – maksimum** | 0,587 – 0,857 | 0,375 – 0,719 | 0,195 – 0,705 |

Tabel 4.41 menunjukkan tiga hal. Pertama, seluruh transaksi dengan confidence ≥ 0,72 berstatus Auto Match. Kedua, satu-satunya Auto Match dengan confidence di bawah 0,72 (confidence 0,587) adalah transaksi gaji yang dipromosikan oleh gerbang KB (Tabel 4.31), yang membuktikan bahwa gerbang kedua dual-gate berfungsi pada data riil. Ketiga, sebanyak 44 transaksi dengan confidence < 0,72 tetap mendapat rekomendasi berupa Suggestion berkat aturan KB. Tanpa KB, transaksi-transaksi ini akan berstatus Not Found.

🖼️ **[GAMBAR 4.32 Histogram Confidence NLP per Status Rekonsiliasi]**
> **Isi:** histogram berkelompok atau stacked dari Tabel 4.41, dengan garis vertikal di 0,72.
> **Cara buat:** Excel dari Tabel 4.41 (atau minta saya buatkan grafiknya dari CSV hasil evaluasi).

### 4.11.5 Akurasi Rekomendasi

Akurasi dihitung pada 531 transaksi yang mendapat rekomendasi dan memiliki kode akun acuan (543 transaksi ber-rekomendasi dikurangi 12 transaksi PERLU_REVIEW). Hasilnya ditunjukkan pada Tabel 4.42.

📋 **[TABEL 4.42 Akurasi Rekomendasi Kode Akun]**

| Kelompok | Benar / Dievaluasi | Akurasi |
|---|---|---|
| Auto Match | 407 / 489 | 83,23% |
| Suggestion | 23 / 42 | 54,76% |
| **Seluruh rekomendasi** | **430 / 531** | **80,98%** |
| BCA | 273 / 334 | 81,74% |
| Mandiri | 157 / 197 | 79,70% |

Akurasi Auto Match (83,23%) jauh lebih tinggi daripada akurasi Suggestion (54,76%). Hal ini menunjukkan bahwa pemisahan status berfungsi sesuai tujuannya: transaksi yang lebih berisiko salah cenderung diarahkan ke Suggestion sehingga diperiksa pengguna sebelum diposting. Akurasi BCA dan Mandiri relatif seimbang (81,74% dan 79,70%), meskipun keduanya dicapai melalui jalur yang berbeda (Subbab 4.11.6).

### 4.11.6 Kontribusi dan Akurasi per Tahap Forward Chaining

Kontribusi setiap tahap per bank ditunjukkan pada Tabel 4.43, dan akurasinya pada Tabel 4.44.

📋 **[TABEL 4.43 Jumlah Transaksi yang Diselesaikan per Tahap dan per Bank]**

| Tahap | BCA | Mandiri | Total | Proporsi |
|---|---|---|---|---|
| Tahap 1 – Pola KB | 88 | 76 | 164 | 27,06% |
| Tahap 2 – Rekanan/Faktur | 245 | 0 | 245 | 40,43% |
| Tahap 3 – Validasi NLP | 1 | 133 | 134 | 22,11% |
| Tahap 4 – Manual Review | 3 | 60 | 63 | 10,40% |
| **Jumlah** | **337** | **269** | **606** | **100%** |

📋 **[TABEL 4.44 Status dan Akurasi per Tahap Forward Chaining]**

| Tahap | Auto Match | Suggestion | Akurasi |
|---|---|---|---|
| Tahap 1 – Pola KB | 136 | 28 | 67 / 162 (41,36%) |
| Tahap 2 – Rekanan/Faktur | 229 | 16 | 240 / 245 (97,96%) |
| Tahap 3 – Validasi NLP | 134 | 0 | 123 / 124 (99,19%) |
| Tahap 4 – Manual Review | 0 | 0 | – |

Tahap 2 memberikan kontribusi terbesar (40,43%) dengan akurasi tertinggi di antara aturan KB (97,96%). Hasil ini menunjukkan bahwa Tree Perusahaan sangat efektif untuk transaksi pembayaran vendor dan penerimaan customer, yang merupakan jenis transaksi terbanyak pada rekening koran mitra. Rincian Tahap 2 per aturan ditunjukkan pada Tabel 4.45.

📋 **[TABEL 4.45 Rincian Penyelesaian Tahap 2 per Aturan]**

| Aturan | Jumlah | Benar | Akurasi |
|---|---|---|---|
| Master Customer (termasuk 1 kasus customer → vendor untuk DB) | 117 | 117 | 100% |
| Master Vendor | 97 | 97 | 100% |
| Aturan bisnis DB → Vendor (rekanan belum terdaftar) | 17 | 14 | 82,35% |
| Aturan bisnis CR → Customer (rekanan belum terdaftar) | 11 | 11 | 100% |
| Entitas Internal | 3 | 1 | 33,33% |
| **Jumlah** | **245** | **240** | **97,96%** |

Pencocokan dengan rekanan yang sudah terdaftar menghasilkan akurasi 100% (214 transaksi). Aturan bisnis default untuk rekanan yang belum terdaftar juga cukup andal (25 dari 28 benar). Kesalahan pada entitas internal terjadi karena keterangan seperti "pemindahbukuan DARBE INTI NUSANTA" terpotong sehingga nama tidak cocok sempurna dengan entitas internal dan justru jatuh ke aturan default vendor (dibahas pada Subbab 4.11.7).

Tahap 3 menyelesaikan 22,11% transaksi dan hampir seluruhnya (133 dari 134) adalah transaksi Mandiri. Tahap 1 menyelesaikan 27,06% transaksi, tetapi akurasinya paling rendah (41,36%). Rincian akurasi Tahap 1 per grup pola ditunjukkan pada Tabel 4.46.

📋 **[TABEL 4.46 Akurasi Tahap 1 per Grup Pola]**

| Grup Pola | Benar / Dievaluasi | Akurasi | Penyebab Utama Kesalahan |
|---|---|---|---|
| Switching/Transfer | 2 / 39 | 5,13% | Pembayaran vendor/customer via switching dianggap transfer internal |
| Gaji/Payroll | 0 / 31 | 0,00% | Tree memakai Section 6, label acuan Section 7 |
| BPJS Kesehatan | 24 / 28 | 85,71% | Sebagian berlabel EMP_BENEFIT pada data acuan |
| Biaya Admin Bank | 18 / 22 | 81,82% | "biaya txn" pada transfer ke vendor |
| Pajak / Setoran Negara | 12 / 15 | 80,00% | Kata "pajak" pada keterangan non-pajak |
| BPJS Ketenagakerjaan | 6 / 6 | 100% | – |
| Setoran Tunai | 0 / 5 | 0,00% | Perbedaan kode 1.1.1.01 dan 1.1.1.99 |
| Tolakan Kliring | 2 / 4 | 50,00% | "ND-LAINNYA" bukan selalu tolakan |
| BBM/Transportasi | 0 / 4 | 0,00% | Section 6 vs Section 7 |
| Biaya Saldo Minimum | 1 / 3 | 33,33% | "pengisian saldo min" adalah transfer antar rekening sendiri |
| Biaya Materai | 2 / 2 | 100% | – |
| PLN/Listrik | 0 / 2 | 0,00% | Section 6 vs Section 7 |
| Sewa Cold Storage | 0 / 1 | 0,00% | Jasa sewa vs sewa cold storage |
| **Jumlah** | **67 / 162** | **41,36%** | |

Tabel 4.46 menunjukkan bahwa rendahnya akurasi Tahap 1 terkonsentrasi pada empat grup pola, yaitu Switching/Transfer, Gaji/Payroll, Setoran Tunai, dan BBM/Transportasi. Grup pola yang menandai tujuan transaksi secara jelas, seperti BPJS, biaya admin, pajak, dan materai, memiliki akurasi 80–100%.

🖼️ **[GAMBAR 4.33 Grafik Kontribusi Tahap Forward Chaining per Bank]**
> **Isi:** grouped/stacked bar: sumbu X = BCA, Mandiri; segmen = Tahap 1, 2, 3, 4.
> **Cara buat:** Excel dari Tabel 4.43.

### 4.11.7 Analisis Kesalahan

Terdapat 101 rekomendasi yang tidak sesuai dengan kode akun acuan. Penyebabnya dikelompokkan pada Tabel 4.47.

📋 **[TABEL 4.47 Penyebab Kesalahan Rekomendasi]**

| No | Penyebab | Jumlah | Proporsi | Contoh |
|---|---|---|---|---|
| 1 | Aturan pola Switching/Transfer diperiksa sebelum resolusi rekanan | 37 | 36,6% | "SWITCHING TRANSFER KE 009 SENTOT PRABOWO" → 1.1.02.98, seharusnya 2.1.01.01 (Sentot Prabowo terdaftar sebagai vendor) |
| 2 | Perbedaan Section 6 dan Section 7 antara Tree Kategori dan label acuan | 37 | 36,6% | "payroll Jakarta SANTOSA JAYA MAKMUR" → 6.2.01.01, label acuan 7.1.01.01 (31 gaji, 4 transportasi, 2 listrik) |
| 3 | Keyword yang tumpang tindih atau ambigu | 16 | 15,8% | "TRSF E-BANKING pengisian saldo min DARBE JAYA ABADI" → 7.3.01.18 (biaya saldo minimum), seharusnya transfer ke rekening sendiri |
| 4 | Perbedaan kode akun setoran tunai antara Tree Kategori (1.1.1.01) dan pemetaan label NLP (1.1.1.99) | 5 | 5,0% | "SETORAN TUNAI 0465 PANCA BERSAUDARA" |
| 5 | Kesalahan resolusi rekanan pada Tahap 2 | 5 | 5,0% | "TRSF E-BANKING pemindahbukuan DARBE INTI NUSANTA" → 2.1.01.01, seharusnya 1.1.02.98 |
| 6 | Kesalahan label NLP pada Tahap 3 | 1 | 1,0% | – |
| | **Jumlah** | **101** | **100%** | |

Pembahasan setiap penyebab adalah sebagai berikut.

**1. Urutan aturan switching.** Keyword "switching", "llg", dan "bi-fast" menunjukkan **jalur** transfer, bukan **tujuan** transaksi. Karena grup Pola Switching/Transfer berada di Tahap 1, transaksi yang sebenarnya merupakan pembayaran ke vendor atau penerimaan dari customer langsung dipetakan ke 1.1.02.98 sebelum Tahap 2 sempat mengenali nama rekanannya. Kesalahan ini bersifat sistematis dan dapat diperbaiki dengan memeriksa nama rekanan terlebih dahulu pada transaksi yang hanya cocok dengan pola jalur transfer.

**2. Section 6 dan Section 7.** Tree Kategori memetakan gaji, BBM, dan listrik ke Section 6, sedangkan label acuan (melalui pemetaan label NLP) memakai Section 7. Berdasarkan penjelasan mitra (Subbab 4.2.4), keduanya merupakan akun yang sah, dan pilihan yang tepat bergantung pada fungsi biaya yang tidak tercantum di keterangan rekening koran. Kesalahan ini bukan kesalahan penalaran, melainkan keterbatasan informasi pada data masukan. Dampaknya dianalisis pada Subbab 4.11.8.

**3. Keyword ambigu.** Contohnya: "biaya txn" yang muncul pada keterangan transfer ke vendor (4 kasus), "pengisian saldo min" yang sebenarnya adalah pengisian saldo rekening sendiri, bukan biaya saldo minimum (2 kasus), "ND-LAINNYA" yang tidak selalu berarti tolakan (2 kasus), kata "pajak" pada keterangan Mandiri yang bukan setoran pajak (3 kasus), jasa sewa yang terdeteksi sebagai sewa cold storage (1 kasus), dan pembayaran BPJS yang pada data acuan dilabeli sebagai tunjangan karyawan (4 kasus). Kesalahan jenis ini merupakan keterbatasan umum aturan berbasis keyword dan dapat dikurangi melalui feedback loop.

**4. Kode setoran tunai.** Tree Kategori memakai 1.1.1.01 (Cash on Hand:IDR), sedangkan pemetaan label NLP memakai 1.1.1.99 (Cash In Transit). Ini adalah ketidakkonsistenan pemetaan antar komponen yang perlu diselaraskan.

**5. Resolusi rekanan.** Keterangan bank sering memotong nama, misalnya "DARBE INTI NUSANTA". Pencocokan nama yang tidak sempurna menyebabkan entitas internal tidak dikenali dan transaksi jatuh ke aturan default.

**6. Label NLP.** Hanya satu kesalahan berasal dari Tahap 3.

🖼️ **[GAMBAR 4.34 Grafik Penyebab Kesalahan Rekomendasi]**
> **Isi:** bar chart horizontal / pie chart dari Tabel 4.47.
> **Cara buat:** Excel.

### 4.11.8 Analisis Sensitivitas Section 6 dan Section 7

Karena 37 kesalahan disebabkan oleh perbedaan Section 6 dan Section 7 yang menurut mitra sama-sama sah, dihitung pula akurasi apabila perbedaan tersebut tidak dihitung sebagai kesalahan. Hasilnya ditunjukkan pada Tabel 4.48.

📋 **[TABEL 4.48 Akurasi dengan dan tanpa Perbedaan Section 6/7 Dihitung sebagai Kesalahan]**

| Kelompok | Ketat (Section harus sama) | Longgar (Section 6/7 dianggap setara) |
|---|---|---|
| Seluruh rekomendasi | 430 / 531 (80,98%) | 467 / 531 (87,95%) |
| Tahap 1 – Pola KB | 67 / 162 (41,36%) | 104 / 162 (64,20%) |

Dengan perhitungan longgar, akurasi seluruh rekomendasi naik menjadi 87,95%, dan akurasi Tahap 1 naik menjadi 64,20%. Kasus ini juga menunjukkan peran feedback loop. Koreksi pengguna pada transaksi listrik dari 6.2.05.01 ke 7.1.05.01 (Tabel 4.31) membuat aturan tersebut terdegradasi menjadi Suggestion. Dengan demikian, untuk kategori yang section-nya bergantung pada konteks, sistem secara otomatis meminta pengguna menentukan section yang tepat.

---

## 4.12 Pembahasan

### 4.12.1 Efektivitas Representasi Tree dan Mapping Layer

Penyimpanan pengetahuan dalam bentuk tree pada basis data relasional terbukti memudahkan pemeliharaan knowledge base. Ketika mitra mengonfirmasi 19 kode akun baru, perubahan cukup dilakukan pada data tree, mapping layer, dan account mapping, lalu langsung berlaku setelah cache diperbarui tanpa mengubah logika inferensi. Hal yang sama berlaku untuk pengetahuan yang ditambahkan melalui kurasi otomatis.

Hasil evaluasi juga menunjukkan bahwa efektivitas pendekatan ini bergantung pada jenis pengetahuan yang disimpan:

- **Pengetahuan faktual** (siapa rekanan perusahaan) pada Tree Perusahaan menghasilkan akurasi 97,96%, dan 100% untuk rekanan yang sudah terdaftar.
- **Pengetahuan berbasis keyword yang menunjukkan tujuan transaksi** (BPJS, admin bank, pajak, materai) menghasilkan akurasi 80–100%.
- **Keyword yang menunjukkan jalur transaksi** (switching, LLG) dan **kategori yang bergantung konteks** (Section 6/7) menjadi sumber kesalahan terbesar.

Temuan ini memberi pelajaran perancangan: keyword pada Tree Pola sebaiknya menandai tujuan transaksi, sedangkan penanda jalur transaksi lebih tepat digunakan sebagai syarat pendukung pada Tahap 2.

### 4.12.2 Penalaran yang Dapat Dijelaskan (Explainability)

Setiap rekomendasi KB disertai metode yang digunakan dan jejak penelusuran tree, misalnya "Expense > BPJS & Jaminan Sosial > BPJS Ketenagakerjaan" atau "KB Engine (Master Vendor DB: Ciomas Adisatwa)". Informasi ini tidak dapat diberikan oleh model NLP saja, yang hanya menghasilkan label dan angka confidence. Bagi staf keuangan dan auditor, kemampuan menjelaskan alasan pencatatan sangat penting, karena setiap jurnal harus dapat dipertanggungjawabkan. Jejak ini juga memudahkan pengembang menemukan aturan yang salah, seperti yang dilakukan pada analisis kesalahan Subbab 4.11.7.

### 4.12.3 Komplementaritas Knowledge Base dan NLP

Hasil evaluasi menunjukkan bahwa KB dan NLP saling melengkapi:

- Pada **BCA**, KB menyelesaikan 333 dari 337 transaksi melalui Tahap 1 dan 2. Sebanyak 37 transaksi dengan confidence NLP rendah tetap mendapat rekomendasi berupa Suggestion. Tanpa KB, transaksi tersebut akan langsung berstatus Not Found.
- Pada **Mandiri**, aturan KB tidak dapat mengenali sebagian besar keterangan yang berupa catatan bebas, sehingga Tahap 3 yang memanfaatkan label NLP menjadi penyelesai utama (133 dari 269 transaksi). Tanpa NLP, sebagian besar transaksi Mandiri tidak dapat diklasifikasikan.

Selain itu, KB berperan sebagai pengendali akhir terhadap NLP. Label NLP hanya digunakan bila confidence-nya ≥ 0,72 dan tidak ada aturan KB yang lebih spesifik. Sebaliknya, aturan KB yang pernah dikoreksi akan menahan transaksi sebagai Suggestion meskipun NLP sangat yakin. Dengan demikian, kedua modul saling menutupi kelemahan masing-masing.

### 4.12.4 Efektivitas Mekanisme Dual-Gate

Mekanisme dual-gate terbukti bekerja sesuai rancangan pada data riil. Gerbang NLP meloloskan 498 transaksi dengan confidence ≥ 0,72 sebagai Auto Match. Gerbang KB mempromosikan satu transaksi gaji dengan confidence NLP 0,587 menjadi Auto Match karena aturannya sudah dikonfirmasi empat kali. Pemeriksaan aturan terdegradasi menahan transaksi listrik sebagai Suggestion setelah aturannya dikoreksi. Perbedaan akurasi Auto Match (83,23%) dan Suggestion (54,76%) menunjukkan bahwa transaksi yang lebih berisiko memang diarahkan ke pemeriksaan pengguna.

### 4.12.5 Validasi Feedback Loop

Feedback loop telah diuji melalui aplikasi dan terbukti memperbarui knowledge base sesuai rancangan: confidence relasi naik ketika dikonfirmasi dan turun ketika dikoreksi, aturan yang teruji dipromosikan, dan aturan yang dikoreksi didegradasi (Tabel 4.31). Kurasi otomatis juga menambah rekanan, pola, dan kategori baru dari pencocokan manual pengguna, sehingga transaksi Not Found yang sama tidak perlu dicocokkan ulang dari awal di kemudian hari.

Meski demikian, jumlah feedback yang terkumpul selama pengujian masih sedikit (16 aksi). Oleh karena itu, peningkatan akurasi jangka panjang akibat feedback loop belum dapat diukur secara kuantitatif dalam penelitian ini. Simulasi pada Subbab 4.8.8 menunjukkan bahwa, berdasarkan aturan dual-gate, sebuah pola baru membutuhkan tiga kali konfirmasi untuk menjadi Auto Match.

### 4.12.6 Validasi oleh Mitra (Expert Judgement)

Rancangan dan hasil knowledge base telah divalidasi oleh [nama dan jabatan perwakilan mitra], perwakilan Avolut selaku mitra penyedia ERP. Validasi mencakup:

1. Konfirmasi kode akun untuk 19 label transaksi (Tabel 4.5).
2. Penjelasan pembedaan akun Section 6 dan Section 7 berdasarkan fungsi biaya (Subbab 4.2.4).
3. Mekanisme penanganan transaksi Not Found, yaitu tetap diposting ke ERP dengan mencantumkan Business Partner dan rekening bank/kas (Subbab 4.2.5).
4. Persetujuan pencantuman nama dan peran mitra sebagai validator dalam dokumen tugas akhir ini.

Bukti diskusi dengan mitra dilampirkan pada Lampiran [X].

🖼️ **[GAMBAR 4.35 Bukti Diskusi Validasi dengan Mitra]** *(bisa ditaruh di Lampiran saja)*
> **Isi:** screenshot percakapan WhatsApp dengan perwakilan Avolut dan/atau halaman dokumen tanggapan tertulis tanggal 3 Desember.
> **Cara buat:** screenshot, sensor nomor telepon.

### 4.12.7 Kesesuaian dengan Kebutuhan Awal Mitra

Pada tahap awal penelitian, tim dan mitra (Avolut) mengadakan diskusi untuk menyepakati kebutuhan sistem. Hasil diskusi tersebut mencakup empat hal: kebutuhan data sampel, pembagian sistem menjadi tiga modul (Pool 1, Pool 2, Pool 3), logika pembayaran cicilan, serta integrasi ERP dan keamanan. Subbab ini membandingkan kesepakatan awal tersebut dengan sistem yang diimplementasikan. Statusnya dibagi menjadi empat kategori:

- **Terpenuhi**: diimplementasikan sesuai kesepakatan.
- **Dikembangkan**: diimplementasikan dengan cakupan yang lebih luas dari kesepakatan.
- **Disesuaikan**: diimplementasikan dengan bentuk yang berbeda, disertai alasan.
- **Belum terpenuhi**: belum diimplementasikan dan menjadi bahan konfirmasi lanjutan atau saran pengembangan.

Hasil perbandingannya disajikan pada Tabel 4.49.

📋 **[TABEL 4.49 Kesesuaian Implementasi dengan Kebutuhan Awal Mitra]**

| No | Kebutuhan Awal Mitra | Implementasi pada SIREKON | Status |
|---|---|---|---|
| 1 | Pool 3 menarik data tagihan aktif (*open invoice*) dari ERP | Data *open invoice* diambil dari iDempiere melalui *endpoint* `sirekon_openinvoice` (Subbab 4.9) | Terpenuhi |
| 2 | Pool 3 memadankan *payment* dengan tagihan di ERP secara otomatis (*auto allocation*) | Pencocokan faktur berdasarkan nomor faktur pada keterangan atau nama rekanan dan nominal, lalu *payment* diposting ke ERP dengan referensi faktur (Subbab 4.6.4 dan 4.9.3) | Terpenuhi |
| 3 | *Payment* tanpa pasangan tagihan dikategorikan Not Found dan dibiarkan terbuka | Status Not Found tidak diposting otomatis; pengguna dapat mencocokkannya secara manual (Subbab 4.7.4 dan 4.10) | Terpenuhi |
| 4 | Keputusan manual pengguna disimpan ke *knowledge base* sebagai bahan pembelajaran | *Feedback loop* memperbarui *confidence* relasi, menambah rekanan, pola, dan kategori baru secara otomatis, serta meneruskan koreksi ke modul NLP (Subbab 4.8) | Dikembangkan |
| 5 | Transaksi uang keluar dikategorikan sebagai *payable vendor*/biaya operasional dan uang masuk sebagai *receivable customer* | Selain *payable*/*receivable*, transaksi non-faktur (biaya admin, pajak, BPJS, gaji, sewa, transfer antar rekening) diklasifikasikan ke kode akun CoA dan diposting sebagai *charge* atau *bank transfer* (Subbab 4.6 dan 4.9.3) | Dikembangkan |
| 6 | Lapisan konfirmasi di UI untuk transaksi dengan *confidence* rendah (di bawah 0,7) | Halaman pratinjau NLP dengan penyaring *confidence*; ambang dikalibrasi menjadi 0,72, ditambah mekanisme *dual-gate* yang juga mempertimbangkan kematangan KB (Subbab 4.7) | Dikembangkan |
| 7 | Proses dua tahap, tidak dieksekusi serentak tanpa kontrol | *Draft* hasil klasifikasi ditampilkan lebih dulu; posting ke ERP hanya dilakukan setelah pengguna mengonfirmasi tiap transaksi, dengan pencegahan posting ganda dan *void* saat revisi (Subbab 4.9.4) | Terpenuhi |
| 8 | Riwayat tindakan disimpan lengkap | Setiap konfirmasi, koreksi, dan revisi dicatat pada `feedback_log`; dokumen unggahan dicatat beserta *hash* SHA-256 (Subbab 4.3 dan 4.10) | Terpenuhi |
| 9 | API dua arah dan akses *sandbox* ERP | Integrasi REST API iDempiere untuk menarik data (rekanan, faktur, rekening, *charge*) dan mengirim data (*payment*, *bank transfer*, *void*) pada *sandbox* mitra (Subbab 4.9) | Terpenuhi |
| 10 | Pool 1 sebagai halaman admin untuk mengelola dan melakukan *versioning* templat format bank | Pool 1 difokuskan pada ekstraksi tabel rekening koran; aturan format tiap bank disimpan sebagai profil berbasis data sehingga penambahan bank cukup menambah satu profil, tanpa halaman admin dan *versioning* | Disesuaikan |
| 11 | Tiga modul ditampilkan sebagai tiga halaman terpisah | Ketiga modul dijalankan dalam satu alur halaman berurutan: unggah → proses → pratinjau NLP → hasil rekonsiliasi (Subbab 4.10) | Disesuaikan |
| 12 | Pembayaran cicilan: satu faktur dibayar beberapa kali dan sisa tagihan berkurang terakumulasi | Setelah konfirmasi ke mitra, pencocokan faktur mendukung tiga skenario: (a) pembayaran penuh, (b) pembayaran sebagian — sistem menyarankan faktur tertua dari rekanan yang sama dengan `OpenAmt` ≥ nominal transfer, lalu mengisi `OverUnderAmt` sebagai sisa tagihan, dan (c) kelebihan bayar — `OverUnderAmt` diisi negatif. Skenario (b) dan (c) berstatus *Suggestion* agar pengguna tetap mengonfirmasi. Satu transfer untuk beberapa faktur belum didukung | Terpenuhi sebagian |
| 13 | Autentikasi token/SSO dari ERP mitra ke halaman admin dan operasional | Token baru digunakan untuk komunikasi *server* SIREKON ke ERP; aplikasi web belum memiliki autentikasi pengguna maupun SSO | Belum terpenuhi (saran pengembangan) |
| 14 | Mendukung rekening koran dari berbagai bank (BCA, Mandiri, BNI, BSI) | KB dan pemetaan rekening ERP baru mencakup BCA dan Mandiri | Belum terpenuhi sebagian (saran pengembangan) |

Penyesuaian pada poin 10 dan 11 dilakukan karena penelitian ini berfokus pada ketepatan klasifikasi dan rekonsiliasi transaksi, bukan pada pengelolaan templat oleh admin. Penyimpanan format bank sebagai profil berbasis data tetap memenuhi tujuan awal, yaitu penambahan atau perubahan format bank tanpa mengubah logika program. Untuk poin 12, setelah konfirmasi dengan mitra, pembayaran sebagian (cicilan) dan kelebihan bayar telah diimplementasikan menggunakan field `OverUnderAmt` pada dokumen *Payment* iDempiere. Sistem menyarankan faktur tertua dari rekanan yang sama apabila tidak ditemukan faktur dengan nominal yang persis sama, dan pengguna tetap mengonfirmasi sebelum posting. Satu transfer yang melunasi beberapa faktur sekaligus belum didukung karena mekanisme alokasi multi-faktur di iDempiere masih dikonfirmasi. Poin 13 dan 14 dibahas sebagai saran pengembangan pada Bab 5.

### 4.12.8 Keterbatasan Penelitian

Keterbatasan penelitian beserta rencana perbaikannya dirangkum pada Tabel 4.50.

📋 **[TABEL 4.50 Keterbatasan Penelitian dan Rencana Perbaikan]**

| No | Keterbatasan | Dampak | Rencana Perbaikan |
|---|---|---|---|
| 1 | Aturan pola Switching/Transfer diperiksa sebelum resolusi rekanan | 37 rekomendasi salah (36,6% kesalahan) | Memeriksa nama rekanan terlebih dahulu pada transaksi yang hanya cocok dengan pola jalur transfer |
| 2 | Keterangan rekening koran tidak memuat fungsi biaya (produksi atau operasional) | 37 rekomendasi berbeda section | Menyelaraskan section default dengan kebiasaan pencatatan mitra dan mengandalkan feedback pengguna untuk kasus khusus |
| 3 | Aturan resolusi rekanan disusun dari format BCA | 22,30% transaksi Mandiri Not Found; tidak ada transaksi Mandiri yang selesai di Tahap 2 | Menambah aturan khusus format Mandiri dan memperluas Tree Perusahaan melalui feedback |
| 4 | Keyword ambigu pada Tree Pola | 16 rekomendasi salah | Memperbaiki keyword berdasarkan analisis kesalahan dan feedback pengguna |
| 5 | Ketidakkonsistenan kode akun setoran tunai antar komponen | 5 rekomendasi salah | Menyamakan kode akun pada Tree Kategori dan pemetaan label NLP |
| 6 | Label PAJAK umum belum memiliki akun khusus dari mitra | Pajak tanpa jenis jelas memakai akun fallback 2.1.05.01 | Menunggu ketetapan akun dari mitra |
| 7 | Jumlah feedback pengguna masih sedikit (16 aksi) | Dampak feedback loop jangka panjang belum terukur | Uji penggunaan berkelanjutan oleh staf keuangan mitra |
| 8 | Evaluasi tanpa pencocokan faktur ERP | Akurasi pencocokan faktur belum terukur terpisah | Evaluasi khusus pencocokan faktur dengan data open invoice yang dibekukan |
| 9 | Model NLP dilatih pada data yang sama dengan data evaluasi | Akurasi Tahap 3 kemungkinan terlalu optimistis | Evaluasi pada rekening koran periode baru |
| 10 | Satu transfer untuk beberapa faktur belum didukung | Pengguna harus memilih faktur satu per satu secara manual jika satu pembayaran melunasi lebih dari satu faktur | Menunggu konfirmasi mitra mengenai pencatatan alokasi multi-faktur di iDempiere, lalu menambah mekanisme *split allocation* |

---

---

# LAMPIRAN UNTUK MARIO (jangan disalin ke dokumen)

## A. Daftar Gambar yang Perlu Disiapkan

Total 35 gambar. Prioritas: ★★★ wajib, ★★ sangat disarankan, ★ opsional.

| No | Judul | Jenis | Cara Membuat | Prioritas |
|---|---|---|---|---|
| 4.1 | Arsitektur Pipeline SIREKON dan Posisi Modul KB | Diagram blok | draw.io (bisa pakai ulang gambar Bab 3) | ★★★ |
| 4.2 | Arsitektur Komponen Internal Modul KB | Diagram komponen | draw.io | ★★ |
| 4.3 | ERD Basis Data Modul KB | ERD | Supabase Schema Visualizer / dbdiagram.io | ★★★ |
| 4.4 | Isi Tabel `tree_nodes` | Screenshot | Supabase Table Editor | ★★ |
| 4.5 | Visualisasi Tree Kategori | Diagram pohon | draw.io | ★★★ |
| 4.6 | Visualisasi Tree Perusahaan | Diagram pohon | draw.io | ★★ |
| 4.7 | Potongan Visualisasi Tree Pola | Diagram pohon | draw.io | ★★ |
| 4.8 | Ilustrasi Relasi Mapping Layer | Diagram | draw.io | ★★ |
| 4.9 | Alur Pemuatan Data, Cache, dan Fallback | Flowchart | draw.io | ★ |
| 4.10 | Ilustrasi Penelusuran Tree Bottom-Up | Diagram | draw.io | ★★★ |
| 4.11 | Flowchart Forward Chaining Empat Tahap | Flowchart | draw.io | ★★★ |
| 4.12 | Flowchart Penentuan Status Dual-Gate | Flowchart | draw.io | ★★★ |
| 4.13 | Siklus Feedback Loop | Diagram siklus | draw.io | ★★★ |
| 4.14 | Sequence Diagram Konfirmasi Transaksi | Sequence diagram | draw.io / Mermaid | ★★ |
| 4.15 | Flowchart Kurasi Otomatis KB | Flowchart | draw.io | ★★ |
| 4.16 | Grafik Perubahan Confidence Tiga Skenario | Line chart | Excel | ★★ |
| 4.17 | `mapping_layer` Sebelum dan Sesudah Feedback | Screenshot | Supabase + aplikasi | ★★★ |
| 4.18 | Isi Tabel `feedback_log` | Screenshot | Supabase | ★★ |
| 4.19 | Sequence Diagram Posting ke ERP | Sequence diagram | draw.io / Mermaid | ★★ |
| 4.20 | Payment Hasil Posting SIREKON di iDempiere | Screenshot | iDempiere sandbox | ★★★ |
| 4.21 | Arsitektur Deployment | Diagram | draw.io | ★★★ |
| 4.22 | Pesan Penolakan Dokumen Duplikat | Screenshot | Aplikasi | ★ |
| 4.23 | Halaman Upload Dokumen | Screenshot | Aplikasi | ★★★ |
| 4.24 | Halaman Pratinjau Ekstraksi dan NLP | Screenshot | Aplikasi | ★★ |
| 4.25 | Halaman Hasil Rekonsiliasi | Screenshot | Aplikasi | ★★★ |
| 4.26 | Detail Transaksi dengan Jejak Penelusuran | Screenshot | Aplikasi | ★★ |
| 4.27 | Modal Validasi Transaksi Suggestion | Screenshot | Aplikasi | ★★★ |
| 4.28 | Modal Pencocokan Manual Not Found (3 pola) | Screenshot (3 sub-gambar) | Aplikasi | ★★★ |
| 4.29 | Modal Revisi dan Void ERP | Screenshot | Aplikasi | ★★ |
| 4.30 | Grafik Distribusi Label Acuan | Bar chart | Excel | ★ |
| 4.31 | Grafik Distribusi Status per Bank | Stacked bar | Excel | ★★★ |
| 4.32 | Histogram Confidence NLP per Status | Histogram | Excel | ★★ |
| 4.33 | Grafik Kontribusi Tahap per Bank | Bar chart | Excel | ★★ |
| 4.34 | Grafik Penyebab Kesalahan | Bar/pie chart | Excel | ★★ |
| 4.35 | Bukti Diskusi Validasi dengan Mitra | Screenshot | WhatsApp / dokumen tanggapan | ★★★ (boleh di Lampiran) |

Kalau ingin, grafik 4.16 dan 4.30–4.34 bisa saya buatkan langsung dari CSV hasil evaluasi (PNG siap tempel).

## B. Daftar Tabel

Total 50 tabel. Semua isinya sudah tersedia di dokumen ini, kecuali yang diberi ⚠️ (perlu dicek/dilengkapi):

| No | Judul | Status Isi |
|---|---|---|
| 4.1 | Lingkungan dan Teknologi Implementasi | Siap |
| 4.2 | Struktur Berkas Modul KB | Siap |
| 4.3 | Sumber Pengetahuan KB | Siap |
| 4.4 | Karakteristik Format Keterangan BCA dan Mandiri | Siap |
| 4.5 | Kode Akun Hasil Konfirmasi Mitra | Siap |
| 4.6 | Contoh Pasangan Akun Section 6 dan 7 | Siap |
| 4.7 | Ringkasan Tabel Basis Data | Siap (angka per 6 Des 2026; cek ulang kalau masih testing) |
| 4.8 | Struktur Kolom `tree_nodes` | Siap |
| 4.9 | Isi Kolom `metadata` per Jenis Node | ⚠️ Cocokkan nama atribut dengan Supabase |
| 4.10 | Struktur Kolom `mapping_layer` | Siap |
| 4.11 | Isi `account_mapping` | Siap (kolom bank opsional) |
| 4.12 | Kolom Penting `transaksi` | Siap |
| 4.13 | Struktur `feedback_log` | Siap |
| 4.14 | Komposisi Node Tree | Siap |
| 4.15 | Daftar Grup Pola | Siap |
| 4.16 | Struktur Data Cache KB Engine | Siap |
| 4.17 | Prefix Bank dan Penanda Jalur Transfer | Siap |
| 4.18 | Contoh Langkah Ekstraksi Nama Rekanan | Siap (sudah dijalankan pada fungsi asli) |
| 4.19 | Urutan Prioritas Resolusi Rekanan | Siap |
| 4.20 | Struktur Output KB Engine | Siap |
| 4.21 | Contoh Alur Inferensi BCA | Siap |
| 4.22 | Format Data Output NLP | ⚠️ Cek contoh `teks_bersih` ke Abror |
| 4.23 | Pemetaan 39 Label NLP ke CoA | Siap (sudah dicocokkan dengan `coa.py`) |
| 4.24 | Aturan Dual-Gate | Siap |
| 4.25 | Contoh Penentuan Status | Siap |
| 4.26 | Data Permintaan Konfirmasi | Siap |
| 4.27 | Contoh Ekstraksi Frasa Pola | Siap (sudah dijalankan pada fungsi asli) |
| 4.28–4.30 | Simulasi Skenario 1–3 | Siap |
| 4.31 | Mapping Layer Setelah Feedback | Siap (cek ulang kalau sudah testing lagi) |
| 4.32 | Rekap `feedback_log` | Siap (cek ulang kalau sudah testing lagi) |
| 4.33 | Endpoint ERP iDempiere | Siap |
| 4.34 | Pemetaan Kode Akun ke Charge | Siap |
| 4.35 | Tiga Pola Posting ERP | Siap |
| 4.36 | Endpoint REST API Backend | Siap |
| 4.37 | Komposisi Dataset Evaluasi | Siap |
| 4.38 | Distribusi Label Acuan | Siap |
| 4.39 | Definisi Metrik | Siap |
| 4.40 | Distribusi Status | Siap |
| 4.41 | Distribusi Confidence per Status | Siap |
| 4.42 | Akurasi Rekomendasi | Siap |
| 4.43 | Transaksi per Tahap per Bank | Siap |
| 4.44 | Status dan Akurasi per Tahap | Siap |
| 4.45 | Rincian Tahap 2 per Aturan | Siap |
| 4.46 | Akurasi Tahap 1 per Grup Pola | Siap |
| 4.47 | Penyebab Kesalahan | Siap |
| 4.48 | Analisis Sensitivitas Section 6/7 | Siap |
| 4.49 | Kesesuaian dengan Kebutuhan Awal Mitra | Siap (update poin 12 setelah jawaban mitra soal cicilan) |
| 4.50 | Keterbatasan dan Rencana Perbaikan | Siap |

## C. Catatan Lain

1. Semua angka evaluasi berasal dari evaluasi ulang 6 Des 2026 dengan pipeline terbaru (NLP 39 label + KB Engine Supabase + dual-gate) pada 606 transaksi `data/data_riil_berlabel_coa.csv`. Angka lama di draft (308 Jalur Otomatis, 558 transaksi, 99,57%) tidak dipakai lagi.
2. Nomor Subbab 3.2.4, 3.2.5 dan Persamaan 2.2 mengikuti draft lama; cek kesesuaiannya dengan Bab 2–3.
3. Lengkapi nama dan jabatan mitra di Subbab 4.12.6 serta nomor lampiran.
4. Kalau dua bug terbesar (urutan switching dan Section 6/7 + kode setoran tunai) diperbaiki di kode, Subbab 4.11, 4.12.1, dan Tabel 4.50 harus diperbarui dengan angka evaluasi baru.
5. Kalau dokumen terasa terlalu panjang, subbab yang paling aman diringkas/dipindah ke lampiran: 4.3.6 (detail tabel pendukung), 4.5.3, Tabel 4.11, Tabel 4.23, dan Tabel 4.38.
