# Pipeline Translasi Novel Master (Universal CLI & Single .env)

Engine translasi web novel & light novel profesional (Korea / Jepang / English -> Bahasa Indonesia / Lainnya) dengan arsitektur bersih, 100% bebas berkas konfigurasi ganda (tanpa YAML), menggunakan 1 konfigurasi `.env`, dan database SQLite terpadu di dalam proyek.

---

## 1. Struktur Direktori Proyek

```text
TL_script_novel/
├── .env                # SATU-SATUNYA berkas konfigurasi global (Model AI, Router, Workers)
├── .env.example        # Template konfigurasi environment (aman publik)
├── translate.py        # SATU-SATUNYA script CLI eksekutor
├── core/               # Modul mesin translasi
│   ├── cache.py        # Database SQLite terpadu (data/novels_cache.db)
│   ├── engine.py       # Klien LLM (3-Tier Fallback & Circuit Breaker)
│   ├── parser.py       # Parser EPUB / TXT & preservasi tanda baca novel
│   └── builder.py      # Assembler EPUB 3 & TXT berstandar publikasi
├── data/
│   └── novels_cache.db # SATU-SATUNYA database SQLite untuk SEMUA novel
└── README.md           # Dokumentasi lengkap perintah CLI
```

---

## 2. Referensi Lengkap Argumen CLI (`translate.py`)

| Opsi / Flag | Argumen | Fungsi & Keterangan |
| :--- | :--- | :--- |
| **`-n`**, **`--novel`** | `<slug>` | Nama slug novel yang sudah terdaftar di database (contoh: `vita_wont_lose`, `wolf_slave`). Jika menggunakan flag ini, path input dan setting otomatis dimuat dari database. |
| **`-i`**, **`--input`** | `<path>` | Lokasi naskah sumber (berkas `.epub`, folder `.txt`, atau berkas tunggal `.txt`). |
| **`-o`**, **`--output`** | `<path>` | Lokasi folder/berkas penyimpanan hasil translasi (default: `~/Documents/list_novel/<slug>/indo/`). |
| **`-t`**, **`--title`** | `"<judul>"` | Judul novel (opsional, otomatis diekstrak jika dikosongkan). |
| **`-a`**, **`--author`** | `"<penulis>"` | Nama penulis novel (default: `"Unknown"`). |
| **`--slug`** | `<slug>` | Pengenal unik novel di dalam database SQLite. |
| **`--cover`** | `<path>` | Berkas gambar sampul (`.jpg` / `.png`) untuk disematkan ke berkas EPUB. |
| **`-sl`**, **`--source-lang`**| `<bahasa>` | Bahasa asal naskah (contoh: `Korean`, `English`, `Japanese`). |
| **`-tl`**, **`--target-lang`**| `<bahasa>` | Bahasa tujuan terjemahan (contoh: `Indonesian`, `English`, `French`). |
| **`-f`**, **`--format`** | `epub`/`txt`/`both` | Format ekspor berkas: `epub` (EPUB 3 saja), `txt` (TXT saja), atau `both` (keduanya). Default: `both`. |
| **`-m`**, **`--menu`** | *(Flag)* | Membuka Menu Interaktif Terminal (TUI) bertingkat (Library -> Novel Actions). |
| **`--add-novel`** | *(Flag)* | Mendaftarkan novel baru ke database proyek via CLI flag tanpa langsung menerjemahkan. |
| **`-s`**, **`--status`** | *(Flag)* | Menampilkan tabel status bab per bab (seperti Calibre: nomor, status `[DONE]`/`[TODO]`, rasio paragraf, judul). |
| **`--audit`** | *(Flag)* | Menjalankan audit mutu linguistik terhadap seluruh bab yang tersimpan di cache. |
| **`-v`**, **`--view`** | `<nomor_bab>`| Membaca isi lengkap teks terjemahan bab tertentu langsung di layar terminal (1-indexed). |
| **`-ch`**, **`--chapters`**| `<range>` | Memproses hanya bab tertentu (contoh: `1-13`, `14-30`, atau bab acak `5,12,20-25`). |
| **`--build-only`** | *(Flag)* | Hanya merakit berkas EPUB & TXT dari database cache tanpa memanggil API AI (super cepat). |
| **`-w`**, **`--workers`** | `<angka>` | Jumlah worker/thread paralel untuk menerjemahkan (default: dari `.env`, disarankan `4`). |
| **`--force`** | *(Flag)* | Memaksa menerjemahkan ulang bab yang sudah tersimpan di database cache. |
| **`--limit`** | `<angka>` | Membatasi jumlah bab yang diproses dalam satu sesi eksekusi. |
| **`-l`**, **`--list-novels`**| *(Flag)* | Menampilkan ringkasan daftar seluruh novel beserta total bab dan paragraf di database proyek. |
| **`-h`**, **`--help`** | *(Flag)* | Menampilkan ringkasan bantuan perintah CLI. |

---

## 3. Mode Menu Interaktif Terminal (Interactive TUI Menu)

Cukup jalankan perintah tanpa argumen apa pun:
```bash
python translate.py
```
atau:
```bash
python translate.py --menu
```

### Level 1: Library Manager
Menampilkan daftar seluruh novel yang ada di database proyek:
* Ketik **nomor novel** (misal `1`, `2`, `3`) untuk membuka menu aksi novel tersebut.
* Ketik **`A`** untuk mendaftarkan novel baru (input path naskah, judul, bahasa, dan folder output).
* Ketik **`0`** untuk keluar ke terminal.

### Level 2: Novel Action Menu
Setelah memilih novel, muncul menu aksi khusus novel tersebut:
* **`[1]`** : Melihat tabel status seluruh bab (list & progress ala Calibre).
* **`[2]`** : Membaca teks hasil terjemahan bab tertentu langsung di layar terminal.
* **`[3]`** : Menerjemahkan bab tertentu berdasarkan nomor/rentang (misal `14-30`).
* **`[4]`** : Menerjemahkan otomatis seluruh bab yang belum selesai (*Auto-TODO*).
* **`[5]`** : Menjalankan audit mutu linguistik (cek refusal AI, karakter asing, kode HTML bocor).
* **`[6]`** : Ekspor berkas hasil terjemahan (bisa pilih: EPUB saja, TXT saja, atau Keduanya).
* **`[0]`** : Kembali ke Level 1 (Library Manager).

---

## 4. Contoh Penggunaan Flag Mode (Untuk Skrip Otomasi / Agent)

### A. Melihat Daftar Koleksi Novel di Database
```bash
python translate.py --list-novels
```

### B. Mendaftarkan Novel Baru ke Database
```bash
python translate.py --add-novel \
                   -i "/home/priz/Downloads/[TS] Vita Won’t Lose! c1~100" \
                   -o "/home/priz/Documents/list_novel/vita_wont_lose/indo" \
                   --title "[TS] Vita Takkan Kalah!" \
                   --slug vita_wont_lose \
                   -sl English -tl Indonesian
```

### C. Memeriksa Status Bab (Cukup Sebutkan Nama Slug Novel)
```bash
python translate.py --novel vita_wont_lose --status
```

### D. Menerjemahkan Bab Tertentu Secara Fleksibel
```bash
# Menerjemahkan bab 14 sampai 30
python translate.py --novel vita_wont_lose --chapters 14-30

# Menerjemahkan langsung menggunakan path input bebas
python translate.py -i "/home/priz/Wolf_Beastkin_Slave_RAW.epub" \
                   -o "/home/priz/Documents/list_novel/wolf_slave/indo" \
                   --chapters 1-10 -w 4
```

### E. Memilih Format Ekspor (EPUB saja, TXT saja, atau Keduanya)
```bash
# Ekspor hanya EPUB 3:
python translate.py --novel vita_wont_lose --build-only --format epub

# Ekspor hanya TXT:
python translate.py --novel vita_wont_lose --build-only --format txt

# Ekspor keduanya (default):
python translate.py --novel vita_wont_lose --build-only --format both
```

### F. Membaca/Inspeksi Bab Tertentu Langsung di Terminal
```bash
python translate.py --novel vita_wont_lose --view 5
```

### G. Audit Kualitas Terjemahan di Database
```bash
python translate.py --novel vita_wont_lose --audit
```

### H. Menerjemahkan Ulang Bab yang Bermasalah (Force Re-translate)
```bash
python translate.py --novel vita_wont_lose --chapters 11 --force
```

---

## 5. Konfigurasi Lingkungan Global (`.env`)

Seluruh pengaturan sistem dikontrol melalui satu berkas `.env` di root folder proyek. Setiap tier model memiliki endpoint URL dan API key independen:

```ini
# ==============================================================================
# TIER 1: PRIMARY MODEL (Penerjemah Utama Berkecepatan & Berkualitas Tinggi)
# ==============================================================================
TIER1_MODEL=ag/gemini-3.8-flash-high
TIER1_URL=https://api.example-router.com/v1/chat/completions
TIER1_API_KEY=your_tier1_api_key

# ==============================================================================
# TIER 2: SECONDARY MODEL (Fallback Khusus Adegan Dewasa 18+ Tanpa Sensor)
# ==============================================================================
TIER2_MODEL=cf/@cf/meta/llama-3.3-70b-instruct-fp8-fast
TIER2_URL=https://api.example-router.com/v1/chat/completions
TIER2_API_KEY=your_tier2_api_key

# ==============================================================================
# TIER 3: TERTIARY MODEL (Fallback Offline / Local LLM LM Studio / Ollama)
# ==============================================================================
TIER3_MODEL=local-model
TIER3_URL=http://127.0.0.1:1234/v1/chat/completions
TIER3_API_KEY=lm-studio

# ==============================================================================
# PENGATURAN DEFAULT PIPELINE & DATABASE
# ==============================================================================
DEFAULT_WORKERS=4
DEFAULT_CHUNK_SIZE=35
DEFAULT_SOURCE_LANG=Korean
DEFAULT_TARGET_LANG=Indonesian
DATABASE_PATH=data/novels_cache.db
```

---

## 6. Fitur Unggulan Sistem

1. **3-Tier Cascade Fallback:**
   * **Tier 1:** Gemini 3.8 Flash High (Primary via Router).
   * **Tier 2:** Cloudflare Llama 3.3 70B Fast (Fallback adegan 18+ tanpa sensor).
   * **Tier 3:** LM Studio Lokal (`127.0.0.1:1234`) untuk pemrosesan offline tanpa internet.
2. **Circuit Breaker:** Jika ketiga model mengalami gangguan (limit/refusal/offline), pipeline otomatis **berhenti dengan aman (*graceful halt*)**, mendiagnosis error per model di terminal, dan langsung merakit EPUB/TXT dari bab yang telah selesai.
3. **Preservasi Sastra Khusus:**
   * Melindungi tanda baca novel khusus seperti `<telepati/roh>`, em-dash (`--` / `—`), dan tilde (`~`).
   * Membersihkan sampah watermark scraper (karakter zero-width & deretan angka acak).
   * Menjahit tuturan percakapan panjang agar tidak terpotong atau menghasilkan spasi kosong buatan di e-reader.
4. **Penyimpanan Terpusat:** Seluruh progres terjemahan tersimpan aman di `data/novels_cache.db`. Tidak ada berkas sementara yang mengotori perpustakaan novel.
