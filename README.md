# Pipeline Translasi Novel Master (Universal CLI & Single .env)

Engine translasi web novel & light novel profesional (Korea / Jepang / English -> Bahasa Indonesia / Lainnya) dengan arsitektur bersih, 100% bebas berkas konfigurasi ganda (tanpa YAML), menggunakan 1 konfigurasi `.env`, database SQLite terpadu di dalam proyek, serta pemisahan mutlak antara format **Web Novel (Continuous)** dan **Novel Buku / Light Novel (Multi-Volume)**.

---

## 1. Struktur Direktori Proyek

```text
TL_script_novel/
├── .env                # SATU-SATUNYA berkas konfigurasi global (Model AI, Router, Workers)
├── .env.example        # Template konfigurasi environment (aman publik)
├── translate.py        # SATU-SATUNYA script CLI eksekutor & TUI Interactive Manager
├── core/               # Modul mesin translasi
│   ├── cache.py        # Database SQLite terpadu (data/novels_cache.db)
│   ├── engine.py       # Klien LLM (3-Tier Fallback & Circuit Breaker)
│   ├── parser.py       # Parser EPUB / TXT, Ruby Sanitizer, & Filter Sampah Bunkobon
│   └── builder.py      # Assembler EPUB 3 & TXT berstandar publikasi resmi
├── data/
│   └── novels_cache.db # SATU-SATUNYA database SQLite untuk SEMUA novel
└── README.md           # Dokumentasi lengkap TUI & perintah CLI Headless
```

---

## 2. Referensi Lengkap Argumen CLI (`translate.py`)

| Opsi / Flag | Argumen | Fungsi & Keterangan |
| :--- | :--- | :--- |
| **`-n`**, **`--novel`** | `<slug>` | Nama slug novel yang sudah terdaftar di database (contoh: `bonjin_tensei_ln_vol01`, `wolf_slave`). |
| **`-i`**, **`--input`** | `<path>` | Lokasi naskah sumber (berkas `.epub`, folder `.txt`, atau berkas tunggal `.txt`). |
| **`-o`**, **`--output`** | `<path>` | Lokasi folder/berkas penyimpanan hasil translasi (default: `~/Documents/list_novel/<slug>/indo/`). |
| **`-t`**, **`--title`** | `"<judul>"` | Judul novel (opsional, otomatis diekstrak jika dikosongkan). |
| **`-a`**, **`--author`** | `"<penulis>"` | Nama penulis novel (default: `"Unknown"`). |
| **`--slug`** | `<slug>` | Pengenal unik novel di dalam database SQLite. |
| **`--series`** | `<slug/nama>` | **[Khusus Light Novel]** Slug atau judul serial induk novel bertingkat per-volume. |
| **`--volume`**, **`--vol`** | `<angka>` | **[Khusus Light Novel]** Nomor volume/jilid buku (misal: `1`, `2`, `6`). |
| **`--append-chapters`** | `<path>` | **[Khusus Web Novel]** Path ke berkas/folder bab baru untuk di-append ke web novel yang sudah ada secara headless. |
| **`--cover`** | `<path>` | Berkas gambar sampul (`.jpg` / `.png`) untuk disematkan ke berkas EPUB. |
| **`-sl`**, **`--source-lang`**| `<bahasa>` | Bahasa asal naskah (contoh: `Korean`, `English`, `Japanese`). |
| **`-tl`**, **`--target-lang`**| `<bahasa>` | Bahasa tujuan terjemahan (contoh: `Indonesian`, `English`, `French`). |
| **`-f`**, **`--format`** | `epub`/`txt`/`both` | Format ekspor berkas: `epub` (EPUB 3 saja), `txt` (TXT saja), atau `both` (keduanya). Default: `both`. |
| **`-m`**, **`--menu`** | *(Flag)* | Membuka Menu Interaktif Terminal (TUI) bertingkat (Library -> Series/Volume -> Novel Actions). |
| **`--add-novel`** | *(Flag)* | Mendaftarkan novel baru ke database proyek via CLI flag tanpa langsung menerjemahkan. |
| **`-s`**, **`--status`** | *(Flag)* | Menampilkan tabel status bab per bab (nomor, status `[DONE]`/`[TODO]`, rasio paragraf, judul). |
| **`--audit`** | *(Flag)* | Menjalankan audit mutu linguistik terhadap seluruh bab yang tersimpan di cache. |
| **`-v`**, **`--view`** | `<nomor_bab>`| Membaca isi lengkap teks terjemahan bab tertentu langsung di layar terminal (1-indexed). |
| **`-ch`**, **`--chapters`**| `<range>` | Memproses hanya bab tertentu (contoh: `1-13`, `14-30`, atau bab acak `5,12,20-25`). |
| **`--build-only`** | *(Flag)* | Hanya merakit berkas EPUB & TXT dari database cache tanpa memanggil API AI (super cepat). |
| **`-w`**, **`--workers`** | `<angka>` | Jumlah worker/thread paralel untuk menerjemahkan (default: dari `.env`, disarankan `3` atau `4`). |
| **`--force`** | *(Flag)* | Memaksa menerjemahkan ulang bab yang sudah tersimpan di database cache. |
| **`--limit`** | `<angka>` | Membatasi jumlah bab yang diproses dalam satu sesi eksekusi. |
| **`-l`**, **`--list-novels`**| *(Flag)* | Menampilkan ringkasan daftar seluruh novel beserta total bab dan progres di database. |
| **`-h`**, **`--help`** | *(Flag)* | Menampilkan ringkasan bantuan perintah CLI. |

---

## 3. Mode Menu Interaktif Terminal (Interactive TUI Menu)

Jalankan perintah tanpa argumen apa pun:
```bash
python3 translate.py
# atau
python3 translate.py -m
```

### Level 1: Library Manager
* Menampilkan daftar koleksi novel terdaftar dengan pengelompokan cerdas:
  * **`📖 Judul Web Novel`**: Web novel mandiri dengan progres bab flat (misal: 1..196).
  * **`📚 Judul Serial [X Volume]`**: Light Novel berbentuk buku dikelompokkan rapi per serial.
* Ketik **nomor item** untuk membuka detail/aksi novel tersebut.
* Ketik **`A`** untuk mendaftarkan novel baru (dengan wizard pemilih format: Web Novel vs Light Novel).
* Ketik **`0`** untuk keluar ke terminal.

### Level 1.5: Volume Selection Sub-Menu (Khusus Serial Light Novel)
Jika memilih serial Light Novel (bertanda `📚`), akan terbuka daftar volume:
* Menampilkan daftar volume: `[1] Volume 1`, `[2] Volume 2`, dst. beserta progres masing-masing.
* **`[A]`** : **Tambah Volume Baru ke Serial Ini** (Cukup masukkan path EPUB volume berikutnya; nomor volume, slug, dan judul otomatis diatur).
* **`[B]`** : Kembali ke Menu Perpustakaan Utama.

### Level 2: Novel Action Menu
Menu aksi operasional untuk novel/volume yang sedang aktif:
* **`[1]`** : Melihat tabel status seluruh bab (ala Calibre).
* **`[2]`** : Membaca teks hasil terjemahan bab tertentu langsung di layar terminal.
* **`[3]`** : Menerjemahkan bab tertentu berdasarkan nomor/rentang (misal `1-10`).
* **`[4]`** : Menerjemahkan otomatis seluruh bab yang belum selesai (*Auto-TODO*).
* **`[5]`** : Menjalankan audit mutu linguistik (cek refusal AI, karakter bocor).
* **`[6]`** : Ekspor berkas hasil terjemahan (pilih: EPUB saja, TXT saja, atau Keduanya).
* **`[7]`** : Mengatur jumlah worker thread paralel (1–8 thread).
* **`[8]`** : **Tambah Bab Baru / Lanjutan (Ongoing Append)** — Khusus web novel on-going untuk menyambung bab baru dari berkas TXT / folder tanpa merusak cache yang ada.
* **`[0]`** : Kembali ke menu sebelumnya.

---

## 4. Perintah Headless CLI (Khusus Eksekusi Otomasi & Agent AI)

Semua operasi TUI dapat dipicu secara headless melalui terminal satu baris tanpa dialog interaktif:

### A. Novel Berbentuk Buku / Light Novel (Multi-Volume)
```bash
# 1. Daftarkan volume baru ke dalam serial buku (otomatis filter sampah Bunkobon)
python3 translate.py --add-novel \
  -i "/home/priz/Bonjin_Tensei_LN_Vol_06.epub" \
  --series bonjin_tensei_ln \
  --volume 6 \
  -sl Japanese -tl Indonesian

# 2. Jalankan translasi paralel 3 worker
python3 translate.py --novel bonjin_tensei_ln_vol06 -w 3

# 3. Rakit ulang berkas deliverable EPUB & TXT bersih dari database
python3 translate.py --novel bonjin_tensei_ln_vol06 --build-only
```

### B. Web Novel Biasa (Continuous / Bab Mengalir Panjang)
```bash
# 1. Daftarkan web novel baru dari 1 EPUB atau folder TXT
python3 translate.py --add-novel \
  -i "/home/priz/I_Will_Never_Be_Conquered_RAW.epub" \
  --slug conquered_heroine_ts \
  --title "I Will Never, Ever, Ever Be Conquered by Someone Like You!" \
  -sl Korean -tl Indonesian

# 2. Append bab baru lanjutan (misal update Bab 197–210 dari folder TXT baru)
python3 translate.py --novel conquered_heroine_ts --append-chapters "/path/to/new_chapters/"

# 3. Terjemahkan hanya bab-bab baru tersebut
python3 translate.py --novel conquered_heroine_ts -w 3
```

### C. Operasi Pemeliharaan & Ekspor Bersih
```bash
# Cek tabel status progres bab:
python3 translate.py --novel bonjin_tensei_ln_vol01 --status

# Audit mutu linguistik:
python3 translate.py --novel bonjin_tensei_ln_vol01 --audit

# Ekspor format tertentu:
python3 translate.py --novel bonjin_tensei_ln_vol01 --build-only --format epub
python3 translate.py --novel bonjin_tensei_ln_vol01 --build-only --format txt
```

---

## 5. Konfigurasi Lingkungan Global (`.env`)

Seluruh pengaturan sistem dikontrol melalui satu berkas `.env` di root folder proyek:

```ini
# ==============================================================================
# TIER 1: PRIMARY MODEL (Penerjemah Utama Berkecepatan & Berkualitas Tinggi)
# ==============================================================================
TIER1_MODEL=ag/gemini-3.8-flash-high
TIER1_URL=http://127.0.0.1:20130/v1/chat/completions
TIER1_API_KEY=dummy-local

# ==============================================================================
# TIER 2: SECONDARY MODEL (Fallback Khusus Adegan Dewasa 18+ Tanpa Sensor)
# ==============================================================================
TIER2_MODEL=cf/@cf/meta/llama-3.3-70b-instruct-fp8-fast
TIER2_URL=https://router.prizftm.my.id/v1/chat/completions
TIER2_API_KEY=[REDACTED]

# ==============================================================================
# TIER 2.5: SAFETY NET (Zero-Refusal Fallback DeepSeek)
# ==============================================================================
TIER2_5_MODEL=oc/deepseek-v4.1-flash-free
TIER2_5_URL=https://router.prizftm.my.id/v1/chat/completions
TIER2_5_API_KEY=[REDACTED]

# ==============================================================================
# TIER 3: TERTIARY MODEL (Fallback Offline / Local LLM LM Studio / Ollama)
# ==============================================================================
TIER3_MODEL=local-model
TIER3_URL=http://127.0.0.1:1234/v1/chat/completions
TIER3_API_KEY=lm-studio

# ==============================================================================
# PENGATURAN DEFAULT PIPELINE & DATABASE
# ==============================================================================
DEFAULT_WORKERS=3
DEFAULT_CHUNK_SIZE=35
DEFAULT_SOURCE_LANG=Japanese
DEFAULT_TARGET_LANG=Indonesian
DATABASE_PATH=data/novels_cache.db
```

---

## 6. Protokol Kualitas & Anti-Junk Bunkobon

1. **Anti-Junk Spine Pruning:**
   * Menyingkirkan secara otomatis berkas cover lipat (`p-fmatter`), halaman lisensi (`p-caution`), imprint desainer/penerbit (`装丁者`, `p-colophon`), dan iklan toko (`p-bookwalker`).
   * Hanya meloloskan bab cerita asli, prolog (`序章`), interlude (`幕間`), fragmen (`断章`), dan kata penutup (`あとがき`).
2. **Japanese Ruby/Furigana Sanitization:**
   * Menghapus tag `<ruby>`, `<rt>`, dan `<rp>` secara regex sebelum tag HTML umum agar tidak menghasilkan kana ganda pada kanji (misal `貧ひん困こん`).
3. **Penyelarasan Struktur Otomatis:**
   * Judul `あとがき` otomatis diterjemahkan menjadi `Kata Penutup`.
   * Judul bab cerita tidak ditumpuk menjadi `Bab 4: Bab Dua...`, melainkan ditampilkan alami dan luwes.
4. **Preservasi Aset Ilustrasi:**
   * Tag gambar `[ILUSTRASI: ...]` dipreservasi di posisi aslinya di antara alinea teks cerita dan di-embed ke dalam EPUB 3 dengan tata letak responsif.
