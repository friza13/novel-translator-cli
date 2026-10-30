# Pipeline Translasi Novel Master (Universal CLI & Single .env)

Engine translasi web novel & light novel profesional (Korea / Jepang / English -> Bahasa Indonesia / Lainnya) dengan arsitektur bersih, 100% bebas berkas konfigurasi ganda (tanpa YAML), menggunakan 1 konfigurasi `.env`, dan database SQLite terpadu di dalam proyek.

---

## 1. Struktur Direktori Proyek

```text
TL_script_novel/
├── .env                # SATU-SATUNYA berkas konfigurasi global (Model AI, Router, Workers)
├── .env.example        # Template konfigurasi environment
├── translate.py        # SATU-SATUNYA biner script CLI eksekutor
├── core/               # Modul mesin translasi
│   ├── cache.py        # Manajemen cache SQLite terpadu (data/novels_cache.db)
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
| **`-i`**, **`--input`** | `<path>` | **(Wajib)** Lokasi naskah sumber. Bisa berkas `.epub`, folder berisi berkas `.txt` bab, atau berkas `.txt` tunggal. |
| **`-o`**, **`--output`** | `<path>` | Lokasi tujuan penyimpanan berkas hasil translasi (folder atau path berkas `.epub`). Jika dikosongkan, otomatis disimpan ke `~/Documents/list_novel/<slug>/indo/`. |
| **`-t`**, **`--title`** | `"<judul>"` | Judul novel. Jika dikosongkan, otomatis diekstrak dari metadata EPUB atau nama folder/berkas input. |
| **`-a`**, **`--author`** | `"<penulis>"` | Nama penulis novel (default: `"Unknown"`). |
| **`--slug`** | `<nama_slug>` | Pengenal unik novel di dalam database SQLite (default: otomatis diturunkan dari judul novel). |
| **`--cover`** | `<path_gambar>` | Lokasi berkas gambar sampul (`.jpg` atau `.png`) untuk disematkan ke dalam berkas EPUB. |
| **`-sl`**, **`--source-lang`** | `<bahasa>` | Bahasa asal naskah (contoh: `Korean`, `English`, `Japanese`). Default diambil dari `.env`. |
| **`-tl`**, **`--target-lang`** | `<bahasa>` | Bahasa tujuan terjemahan (contoh: `Indonesian`, `English`, `French`). Default diambil dari `.env`. |
| **`-m`**, **`--menu`** | *(Flag)* | **Mode Interaktif Terminal (TUI/Menu):** Membuka menu navigasi interaktif (ketik `1` lihat status, `2` view bab, `3` pilih bab, `0` keluar). |
| **`-s`**, **`--status`** | *(Flag)* | Menampilkan tabel status bab per bab (seperti Calibre: nomor, status `[DONE]`/`[TODO]`, rasio paragraf, dan judul bab). |
| **`--audit`** | *(Flag)* | Menjalankan audit mutu linguistik terhadap seluruh bab yang sudah diterjemahkan di database. |
| **`-v`**, **`--view`** | `<nomor_bab>` | Membaca isi lengkap teks terjemahan bab tertentu langsung di layar terminal (1-indexed). |
| **`-ch`**, **`--chapters`** | `<range>` | Memproses hanya bab tertentu (contoh: `1-13`, `14-30`, atau bab acak `5,12,20-25`). |
| **`--build-only`** | *(Flag)* | Hanya merakit ulang berkas EPUB & TXT dari database cache tanpa memanggil API AI (super cepat). |
| **`-w`**, **`--workers`** | `<angka>` | Jumlah worker/thread paralel untuk menerjemahkan (default: diambil dari `.env`, biasanya `4`). |
| **`--force`** | *(Flag)* | Memaksa menerjemahkan ulang bab yang sudah tersimpan di database cache. |
| **`--limit`** | `<angka>` | Membatasi jumlah bab yang diproses dalam satu sesi eksekusi. |
| **`-l`**, **`--list-novels`** | *(Flag)* | Menampilkan daftar seluruh novel beserta total bab dan paragraf yang tersimpan di `novels_cache.db`. |
| **`-h`**, **`--help`** | *(Flag)* | Menampilkan ringkasan bantuan perintah CLI. |

---

## 3. Contoh Penggunaan Perintah Sehari-hari

### A. Menjalankan Mode Menu Interaktif (TUI Menu: 1, 2, 3, 0 Kembali)
Cukup arahkan input naskah tanpa argumen aksi tambahan, atau gunakan flag `-m` / `--menu`:
```bash
python translate.py -i "/home/priz/Downloads/[TS] Vita Won’t Lose! c1~100" --menu
```
Di dalam menu ini Anda cukup mengetik angka:
* `1` : Menampilkan tabel status seluruh bab (ala Calibre).
* `2` : Membaca isi teks bab tertentu langsung di layar.
* `3` : Memilih bab tertentu untuk diterjemahkan (misal `14-30`).
* `4` : Menerjemahkan otomatis seluruh bab yang belum selesai (*Auto-TODO*).
* `5` : Menjalankan audit mutu teks (cek refusal / kebocoran teks / kejanggalan).
* `6` : Merakit ulang berkas EPUB 3 & TXT dari cache.
* `0` : Keluar kembali ke terminal.

### B. Melihat Daftar Novel di Database Proyek
```bash
python translate.py --list-novels
```

### C. Memeriksa Status Bab (Satu Perintah Langsung)
```bash
python translate.py -i "/home/priz/Downloads/[TS] Vita Won’t Lose! c1~100" --status
```

### C. Menerjemahkan Bab Tertentu (Batch Bertahap)
```bash
# Menerjemahkan bab 1 sampai 13 dari English ke Indonesian
python translate.py -i "/home/priz/Downloads/[TS] Vita Won’t Lose! c1~100" \
                   -o "/home/priz/Documents/list_novel/vita_wont_lose/indo" \
                   --title "[TS] Vita Takkan Kalah!" \
                   -sl English -tl Indonesian \
                   --chapters 1-13 -w 4

# Melanjutkan bab 14 sampai 30
python translate.py -i "/home/priz/Downloads/[TS] Vita Won’t Lose! c1~100" \
                   --chapters 14-30
```

### D. Audit Kualitas Terjemahan
Memeriksa apakah ada bab yang terkena penolakan AI, kebocoran teks asing, atau kode HTML bocor:
```bash
python translate.py -i "/home/priz/Downloads/[TS] Vita Won’t Lose! c1~100" --audit
```

### E. Membaca/Inspeksi Bab Tertentu di Terminal
```bash
# Membaca isi Bab 5 langsung di terminal
python translate.py -i "/home/priz/Downloads/[TS] Vita Won’t Lose! c1~100" --view 5
```

### F. Menerjemahkan Ulang Bab yang Bermasalah
```bash
# Menimpa ulang bab 82 dan 92 saja
python translate.py -i "/home/priz/Wolf_Beastkin_Slave_RAW.epub" --chapters 82,92 --force
```

### G. Merakit Ulang EPUB & TXT Tanpa Panggil AI
```bash
python translate.py -i "/home/priz/Downloads/[TS] Vita Won’t Lose! c1~100" \
                   -o "/home/priz/Documents/list_novel/vita_wont_lose/indo" \
                   --build-only
```

---

## 4. Konfigurasi Lingkungan Global (`.env`)

Seluruh pengaturan sistem dikontrol melalui satu berkas `.env` di root folder proyek. Setiap tier model memiliki endpoint URL dan API key independen:

```ini
# TIER 1 (Primary Model & Endpoint)
TIER1_MODEL=ag/gemini-3.8-flash-high
TIER1_URL=https://api.example-router.com/v1/chat/completions
TIER1_API_KEY=your_tier1_api_key

# TIER 2 (Secondary Model & Endpoint - 18+ Uncensored Fallback)
TIER2_MODEL=cf/@cf/meta/llama-3.3-70b-instruct-fp8-fast
TIER2_URL=https://api.example-router.com/v1/chat/completions
TIER2_API_KEY=your_tier2_api_key

# TIER 3 (Tertiary Model & Endpoint - Local Offline Fallback)
TIER3_MODEL=local-model
TIER3_URL=http://127.0.0.1:1234/v1/chat/completions
TIER3_API_KEY=lm-studio

# Pengaturan Eksekusi & Database
DEFAULT_WORKERS=4
DEFAULT_CHUNK_SIZE=35
DEFAULT_SOURCE_LANG=Korean
DEFAULT_TARGET_LANG=Indonesian
DATABASE_PATH=data/novels_cache.db
```

---

## 5. Fitur Unggulan Sistem

1. **3-Tier Cascade Fallback:**
   * **Tier 1:** Gemini 3.8 Flash High (Primary via 9router).
   * **Tier 2:** Cloudflare Llama 3.3 70B Fast (Fallback adegan 18+ tanpa sensor).
   * **Tier 3:** LM Studio Lokal (`127.0.0.1:1234`) untuk pemrosesan offline tanpa internet.
2. **Circuit Breaker:** Jika ketiga model mengalami gangguan (limit/refusal/offline), pipeline otomatis **berhenti dengan aman (*graceful halt*)**, mendiagnosis error per model di terminal, dan langsung merakit EPUB/TXT dari bab yang telah selesai.
3. **Preservasi Sastra Khusus:**
   * Melindungi tanda baca novel khusus seperti `<telepati/roh>`, em-dash (`--` / `—`), dan tilde (`~`).
   * Membersihkan sampah watermark scraper (karakter zero-width & deretan angka acak).
   * Menjahit tuturan percakapan panjang agar tidak terpotong atau menghasilkan spasi kosong buatan di e-reader.
4. **Penyimpanan Terpusat:** Seluruh progres terjemahan tersimpan aman di `data/novels_cache.db`. Tidak ada berkas sementara yang mengotori perpustakaan novel.
