# Pipeline Translasi Novel Master (`TL_script_novel`)

Engine translasi **Web Novel** dan **Light Novel** multibahasa (`Korean / Japanese / English -> Indonesian / lainnya`) berbasis Python CLI & TUI interaktif. Didesain dengan konfigurasi tunggal `.env`, database SQLite terpusat (`data/novels_cache.db`), kaskade **3-Tier LLM Fallback + Circuit Breaker**, serta pelestarian struktur prosa dan ilustrasi novel.

---

## 1. Arsitektur & Struktur Direktori

```text
TL_script_novel/
├── .env                # Konfigurasi global (Tier 1/2/3, default workers/chunk/bahasa, DB) — di-ignore Git
├── .env.example        # Template konfigurasi .env (aman untuk repositori publik)
├── .gitignore          # Mengabaikan .env, data/, *.db*, *.epub, *.txt, *.log, __pycache__
├── translate.py        # Entry point utama: CLI flags (argparse) & Menu Interaktif TUI bertingkat
├── core/
│   ├── __init__.py     # Ekspor modul utama (NovelCache, TranslationEngine, NovelParser, EbookBuilder)
│   ├── engine.py       # Klien LLM 3-Tier, Rate Limiter, Auto-Tune (/v1/models), Glosarium, & Inferensi Advance
│   ├── parser.py       # Ekstraktor EPUB/TXT, filter junk Bunkobon, ruby sanitizer, & anti-clumping stitching
│   ├── cache.py        # Manajemen SQLite WAL tunggal (tabel novels, chapters, dan glossaries)
│   └── builder.py      # Assembler EPUB 3 (nav.xhtml, toc.ncx, cover, ilustrasi) & kompilasi TXT
├── data/
│   └── novels_cache.db # Database SQLite tunggal untuk seluruh koleksi novel — di-ignore Git
└── README.md           # Dokumentasi arsitektur, CLI, TUI, dan konfigurasi
```

---

## 2. Alur Kerja Pipeline & Penjelasan Modul

### A. `translate.py` (Orkestrator CLI & TUI)
1. Memuat variabel lingkungan dari `.env` (`load_env_file()`).
2. Menyiapkan komponen inti per novel lewat `load_novel_objects()`: `NovelCache`, `TranslationEngine`, `NovelParser`, dan `EbookBuilder`.
3. Memproses bab target secara paralel memakai `ThreadPoolExecutor` (`execute_translation_job()` -> `process_single_chapter()`):
   * Mengecek cache SQLite terlebih dahulu (dilewati jika bab sudah selesai, kecuali memakai `--force`).
   * Memecah paragraf bab menjadi chunk (`NovelParser.chunk_paragraphs()`, atau 1 bab utuh jika mode `--auto-tune` aktif dan jumlah paragraf berada di bawah ambang batas).
   * Mengirim chunk ke `TranslationEngine.translate_chunk_info()`, membersihkan hasil dengan `NovelParser.sanitize_translated_lines()`, lalu menyimpan bab ke SQLite begitu selesai.
   * Jika seluruh 3 tier gagal (`AllModelsFailedException`), **Circuit Breaker** langsung menghentikan antrean kerja agar kuota tidak terbuang dan otomatis merakit EPUB/TXT parsial dari bab-bab yang sudah tersimpan aman.

### B. `core/engine.py` (Klien LLM 3-Tier, Rate Limiter, & Auto-Tune)
* **Kaskade 3-Tier Independen** (masing-masing tier punya `URL`, `API_KEY`, dan `MODEL` terpisah):
  1. **Tier 1 (Primary Model)**: Penerjemah utama cepat & berkualitas sastra. Jika terkena penolakan filter konten (*refusal*), otomatis mencoba ulang sekali dengan *adult framing prompt* (`is_adult=True`).
  2. **Tier 2 (Secondary Cloud Fallback)**: Dipanggil jika Tier 1 gagal/refusal, menggunakan model Tier 2 dari `.env` lengkap dengan percobaan ulang *softened prompt* via URL Tier 2.
  3. **Tier 3 (Tertiary / Local LLM Fallback)**: Fallback terakhir ke server lokal (misal LM Studio / Ollama di `http://127.0.0.1:1234/v1/chat/completions`).
* **Global Rate Limiter (`SlidingWindowRateLimiter`)**:
  * Opsional lewat `--rpm <N>` atau menu TUI `[9]`. Mengatur batas request per menit secara thread-safe menggunakan jendela geser 60 detik lintas seluruh worker pada endpoint remote (endpoint lokal `127.0.0.1`/`localhost` otomatis dilewati).
  * Saat `rpm > 0` dan menerima **HTTP 429**, otomatis menjalankan *exponential backoff* (menghormati header `Retry-After` bila tersedia) serta cooldown global hingga 5 kali percobaan.
* **Glosarium Ringkas & Normalisasi Istilah**:
  * Setiap novel dapat menyimpan daftar istilah wajib (`glossaries`) yang disuntikkan secara super ringan ke *system prompt* (`<= 35` entri, ~150–250 token sehingga tetap ramah untuk model lokal 7B/8B) serta normalisasi alias deterministik (`0` token tambahan) agar nama tokoh, gelar, dan sapaan konsisten di seluruh bab.
* **Streaming SSE & Deteksi Kualitas**:
  * Mendukung streaming SSE maupun JSON biasa, menghitung kecepatan (`tokens/s`) dari `timings` atau `usage.completion_tokens`, menghapus blok `<think>...</think>`, membersihkan basa-basi pembuka AI dan catatan penerjemah liar.
  * Mendeteksi *refusal*, batas reasoning habis (`No visible answer was produced`), output terpotong/duplikasi, loop repetisi, clumping raksasa, serta kebocoran karakter asing (`has_foreign_leak()` untuk Hanzi, Hangul, dan English stopwords saat target Bahasa Indonesia).

### C. `core/parser.py` (Parser & Sanitizer Naskah)
* Mendukung sumber input **`.epub`**, **folder berisi berkas `.txt`** (opsional `titles.json`), dan **berkas `.txt` tunggal**.
* **Anti-Junk Bunkobon**: Menyaring berkas non-cerita seperti halaman sampul lipat (`p-fmatter`), lisensi (`p-caution`), kolofon (`p-colophon`), iklan toko (`p-bookwalker`), dsb., sambil meloloskan bab cerita, prolog (`序章`), interlude (`幕間`), fragmen (`断章`), dan kata penutup (`あとがき`).
* **Ruby/Furigana & Tanda Baca Khusus**: Menghapus tag `<rt>`/`<rp>` sebelum tag HTML standar, membersihkan karakter *zero-width* & watermark angka acak scraper, tanpa merusak tanda baca dialog/telepati/sistem (`<...>`, `〈...〉`, `《...》`, `『...』`, `「...」`, em-dash `—`/`--`, `~`).
* **Preservasi Ilustrasi & Anti-Clumping Stitching**: Mempertahankan penanda `[ILUSTRASI: nama_file]` pada posisi aslinya serta menyatukan kembali baris dialog/kalimat yang terbelah secara aman (`sanitize_translated_lines()`), lengkap dengan pengaman agar kutip ganjil/campuran tidak menggumpalkan paragraf beruntun.

### D. `core/cache.py` & `core/builder.py`
* `NovelCache` menyimpan tabel `novels` (metadata serial/volume/progres), `chapters` (`PRIMARY KEY (novel_slug, filename)`), dan `glossaries` (`PRIMARY KEY (novel_slug, source_term)`) dalam satu berkas `data/novels_cache.db` mode **WAL** (`timeout=60s`) agar aman diakses paralel multi-worker.
* `EbookBuilder` merakit **EPUB 3** (`nav.xhtml`, `toc.ncx`, halaman judul, cover, CSS tipografi, dan aset gambar ilustrasi) serta berkas **`.txt`** kompilasi, sekaligus menyalin salinan cepat EPUB ke `/home/priz/<slug>_ID.epub`.

---

## 3. Pengaturan Advance (`OFF` / `Otomatis` / `Manual`) & Glosarium Konsisten

### A. 3 Mode Pengaturan Advance
1. **`OFF` (Default Aman — `.env`)**:
   * Tanpa flag tambahan (atau `--advance off`), perilaku skrip **100% memakai setelan default `.env`**: `chunk_size=35`, `workers=4`, `rpm=0`, tanpa batas 1-bab, judul terpisah, `max_tokens` bawaan, `reasoning_effort=auto`, dan `temperature=0.3`.
2. **`Otomatis / Rekomendasi` (`--advance auto` atau `--auto-tune`)**:
   * Membaca metadata model Tier 1 dari `/v1/models` (`context_length`, `max_tokens`, keluarga model `deepseek`/`gemini`/`llama`/`qwen`/dll.; fallback ke heuristik keluarga model jika tidak tercantum).
   * Menyetel `chunk_size` di rentang aman **60–90 paragraf/chunk** dan mode **1 bab penuh = 1 request** untuk bab pendek ($\le 80$–$130$ paragraf tergantung context/keluarga model) agar prosa tetap tajam 1:1 tanpa degradasi kualitas atau *clumping*.
   * Mengaktifkan **Hemat Request Judul** (`[[JUDUL_BAB]]: ...` digabung ke chunk ke-1) dan menyesuaikan `workers` bila `--rpm` aktif.
3. **`Manual` (`--advance manual` atau atur langsung spek di CLI/TUI)**:
   * Anda mengontrol penuh seluruh parameter TL tanpa ditimpa Auto-Tune: `RPM`, `Chunk Size`, `Batas 1 Bab = 1 Req`, `Hemat Judul`, `Max Output Tokens`, `Reasoning Effort` (`auto`/`off`/`none`/`minimal`/`low`/`medium`/`high`), `Temperature`, `Workers`, dan `Model Tier 1`.

### B. Konsistensi Istilah Berulang Per-Novel (Berlaku di Semua Mode)
* **Berlaku di mode `OFF`, `auto`, maupun `manual`** (serta di Tier 1, 2, dan 3).
* Saat novel sudah memiliki $\ge 2$ bab terjemahan dan belum memiliki glosarium, skrip dapat mengekstrak hingga 20 istilah kunci (nama tokoh, gelar, marga, panggilan kekerabatan) secara otomatis—atau Anda dapat mengelolanya langsung lewat menu TUI `[G]` dan flag `--auto-glossary`.

---

## 4. Referensi Lengkap Argumen CLI (`translate.py`)

| Opsi / Flag | Argumen | Fungsi & Keterangan |
| :--- | :--- | :--- |
| **`-n`**, **`--novel`** | `<slug>` | Slug novel yang sudah terdaftar di database SQLite. |
| **`-i`**, **`--input`** | `<path>` | Lokasi naskah sumber (`.epub`, folder `.txt`, atau berkas `.txt`). |
| **`-o`**, **`--output`** | `<path>` | Direktori output hasil translasi (default: `/home/priz/Documents/list_novel/<slug>/indo`). |
| **`-t`**, **`--title`** | `"<judul>"` | Judul novel (opsional, otomatis diturunkan jika kosong). |
| **`-a`**, **`--author`** | `"<penulis>"` | Nama penulis novel (default: `"Unknown"`). |
| **`--slug`** | `<slug>` | Identifier unik novel di database SQLite. |
| **`--series`** | `<slug/nama>` | **[Light Novel]** Slug atau nama serial induk multi-volume. |
| **`--volume`**, **`--vol`** | `<angka>` | **[Light Novel]** Nomor volume/jilid (misal `1`, `2`, `6`). |
| **`--append-chapters`** | `<path>` | **[Web Novel]** Tambah bab baru dari berkas/folder tanpa menimpa cache lama. |
| **`--cover`** | `<path>` | Berkas gambar sampul (`.jpg` / `.png`) untuk EPUB. |
| **`-sl`**, **`--source-lang`** | `<bahasa>` | Bahasa asal naskah (`Korean`, `Japanese`, `English`, dll.). |
| **`-tl`**, **`--target-lang`** | `<bahasa>` | Bahasa tujuan terjemahan (`Indonesian`, `English`, dll.). |
| **`-f`**, **`--format`** | `epub`/`txt`/`both` | Format ekspor hasil: `epub`, `txt`, atau `both` (default: `both`). |
| **`-m`**, **`--menu`** | *(Flag)* | Membuka Menu Interaktif Terminal (TUI) bertingkat. |
| **`--add-novel`** | *(Flag)* | Mendaftarkan novel baru ke database via CLI tanpa langsung menerjemahkan. |
| **`-s`**, **`--status`** | *(Flag)* | Menampilkan tabel status seluruh bab (`[DONE]`/`[TODO]`, rasio paragraf, judul). |
| **`--audit`** | *(Flag)* | Audit mutu linguistik di cache (refusal AI, Hanzi/Hangul, entitas HTML, calque, rasio paragraf < 38%). |
| **`-v`**, **`--view`** | `<nomor_bab>` | Menampilkan isi terjemahan bab tertentu di terminal (1-indexed). |
| **`-ch`**, **`--chapters`** | `<range>` | Memilih bab tertentu (contoh: `'1-13'`, `'14-30'`, `'5,12,20-25'`). |
| **`--build-only`** | *(Flag)* | Merakit ulang EPUB/TXT dari database cache tanpa memanggil AI. |
| **`-w`**, **`--workers`** | `<angka>` | Override jumlah worker paralel untuk sesi ini. |
| **`--advance`** | `off`/`auto`/`manual` | Mode Pengaturan Advance: `off` (default `.env`), `auto` (rekomendasi `/v1/models`), atau `manual` (spek diatur user). |
| **`--rpm`** | `<angka>` | Batas request per menit global lintas seluruh worker (`0` = tanpa batas). |
| **`--auto-tune`** | *(Flag)* | Alias `--advance auto`: baca `/v1/models` untuk optimasi `chunk_size`, hemat judul, dan worker. |
| **`--chunk-size`** | `<angka>` | Override jumlah paragraf per chunk untuk sesi ini. |
| **`--single-chapter-max`** | `<angka>` | Batas paragraf untuk 1 bab = 1 request (`0` = nonaktif, misal `90` / `150`). |
| **`--merge-title`** / **`--no-merge-title`** | *(Flag)* | Gabung atau pisahkan terjemahan judul bab ke chunk ke-1. |
| **`--max-tokens`** | `<angka>` | Override batas `max_tokens` output API (`0` = bawaan skrip). |
| **`--reasoning-effort`** | `auto`/`off`/`none`/`minimal`/`low`/`medium`/`high` | Override parameter `reasoning_effort` API. |
| **`--temperature`** | `<desimal>` | Override `temperature` model (`0.0`–`2.0`, default `0.3`). |
| **`--model`** | `<nama>` | Override nama model Tier 1 untuk sesi ini (tidak mengubah `.env`). |
| **`--auto-glossary`** | *(Flag)* | Ekstrak/perbarui glosarium istilah konsisten per-novel dari bab yang sudah diterjemahkan. |
| **`--force`** | *(Flag)* | Paksa menerjemahkan ulang bab yang sudah tersimpan di cache. |
| **`--limit`** | `<angka>` | Batasi jumlah bab yang diproses dalam satu kali eksekusi. |
| **`-l`**, **`--list-novels`** | *(Flag)* | Menampilkan daftar seluruh novel dan progres di database. |
| **`-h`**, **`--help`** | *(Flag)* | Menampilkan bantuan lengkap argumen CLI. |

---

## 5. Mode Menu Interaktif Terminal (TUI) & Ilustrasi Alur

Jalankan tanpa argumen atau dengan `-m`:

```bash
python3 translate.py
# atau langsung membuka TUI dengan mode Advance tertentu:
python3 translate.py -m --advance auto --rpm 27
```

### Ilustrasi 1: Level 1 (`Library Manager`) & Level 2 (`Novel Action Menu`)
```text
================================================================================
 NOVEL TRANSLATOR CLI - LIBRARY MANAGER
 Database Proyek: /path/to/TL_script_novel/data/novels_cache.db
================================================================================
 Daftar Novel Terdaftar di Database:
  [1] 📖 Contoh Web Novel (contoh_web_novel)
      Bahasa: [Korean -> Indonesian] | Progres: 10 / 210 Bab (4.8% Selesai)
  [2] 📚 Contoh Light Novel [5 Volume]
      Bahasa: [Japanese -> Indonesian] | Progres Serial: 122 / 122 Bab (100.0%)
--------------------------------------------------------------------------------
  [A] Tambah Novel Baru (Daftarkan naskah raw/eng baru)
  [0] Keluar (Exit)
================================================================================
```

Setelah memilih novel (atau volume Light Novel pada **Level 1.5**), masuk ke **Novel Action Menu**:

```text
================================================================================
 NOVEL TRANSLATOR CLI - ACTION MENU
 Judul Novel : Contoh Web Novel (contoh_web_novel)
 Bahasa      : [Korean -> Indonesian]
 Progres     : 10 / 210 Bab (4.8% Selesai)
 Workers     : 2 Thread | Chunk: 120 | RPM: 27 RPM | Advance: ON (Otomatis)
 Model T1    : primary-model | Glosarium: 10 istilah
 Lokasi Out  : /path/to/output/indo
================================================================================
  [1] Lihat Tabel Status Seluruh Bab (List & Progress Ala Calibre)
  [2] Baca / View Isi Bab Terjemahan di Layar Terminal
  [3] Terjemahkan Bab Tertentu (Pilih Range, misal: 14-30)
  [4] Terjemahkan Seluruh Bab yang Belum Selesai (Auto-TODO)
  [5] Jalankan Audit Mutu & Validasi Linguistik
  [6] Ekspor Berkas Hasil Terjemahan (Pilih: EPUB saja / TXT saja / Keduanya)
  [7] Atur Jumlah Worker Paralel (Saat Ini: 2)
  [8] Tambah Bab Baru / Lanjutan (Append Bab dari File TXT / Folder / EPUB Baru)
  [9] Pengaturan Advance (OFF / Otomatis Rekomendasi / Manual Spek TL)
  [G] Kelola Glosarium Istilah Novel (Konsistensi Nama/Gelar/Sapaan)
  [0] Kembali ke Daftar Novel (Library)
================================================================================
```

### Ilustrasi 2: Sub-Menu `[9]` Pengaturan Advance (`OFF` / `Otomatis` / `Manual`)
```text
================================================================================
 PENGATURAN ADVANCE SESI (TIDAK MENGUBAH .ENV)
================================================================================
  Mode Advance      : ON - Manual (Diatur User)
  Batas RPM Global  : 27 RPM
  Chunk Size        : 80 paragraf/chunk
  1 Bab = 1 Request : <= 100 paragraf
  Hemat Judul Bab   : AKTIF (gabung ke chunk 1)
  Max Output Tokens : 16,384
  Reasoning Effort  : minimal
  Temperature       : 0.3
  Workers Paralel   : 2 Thread
  Model Tier 1      : primary-model
--------------------------------------------------------------------------------
  [1] Pilih Mode Advance (OFF / Otomatis Rekomendasi / Manual)
  [2] Atur Batas RPM Global (0 = bebas, misal 27)
  [3] Atur Chunk Size & Batas 1 Bab = 1 Request
  [4] Nyalakan / Matikan Hemat Request Judul
  [5] Atur Max Output Tokens (0 = bawaan skrip, misal 16384 / 32768)
  [6] Atur Reasoning Effort (auto / off / none / minimal / low / medium / high)
  [7] Atur Temperature (0.0 - 2.0, default 0.3)
  [8] Ubah Model Tier 1 & Jumlah Workers
  [9] Reset Semua Pengaturan Advance ke Default (.env)
  [0] Kembali ke Action Menu
================================================================================
```

### Ilustrasi 3: Sub-Menu `[G]` Glosarium Istilah Konsisten Per-Novel
```text
================================================================================
 GLOSARIUM ISTILAH KONSISTEN PER-NOVEL (10 istilah aktif)
================================================================================
   1. 남부제독 -> Admiral Selatan  [Alias diseragamkan: Laksamana Selatan]
   2. 리카르도 -> Ricardo  [Alias diseragamkan: Rikardo]
   3. 델 마르 -> Del Mar
--------------------------------------------------------------------------------
  [1] Tambah / Ubah Istilah (Sumber -> Target + Alias Opsional)
  [2] Ekstrak / Lengkapi Otomatis dari Bab yang Sudah Di-TL
  [3] Hapus Satu Istilah
  [4] Terapkan Normalisasi Alias ke Semua Bab di Cache & Rebuild EPUB/TXT
  [0] Kembali ke Action Menu
================================================================================
```

---

## 6. Contoh Perintah Headless CLI

### A. Translasi Standar (Default `.env` — Advance OFF)
```bash
python3 translate.py --novel <slug_novel> --chapters 1-10
# atau memaksa seluruh override dimatikan:
python3 translate.py --novel <slug_novel> --chapters 1-10 --advance off
```

### B. Translasi Advance Otomatis / Rekomendasi (`/v1/models` & Rate Limiter)
```bash
# Cocok untuk provider dengan batas RPM (misal 30 RPM): aman di 27-28 RPM
python3 translate.py --novel <slug_novel> --chapters 1-20 --advance auto --rpm 27 --workers 2
# Alias kompatibilitas lama:
python3 translate.py --novel <slug_novel> --chapters 1-20 --auto-tune --rpm 27 --workers 2
```

### C. Translasi Advance Manual (User Mengatur Sendiri Semua Spek TL)
```bash
python3 translate.py --novel <slug_novel> --chapters 14-18 --advance manual \
  --rpm 27 --chunk-size 80 --single-chapter-max 100 --merge-title \
  --max-tokens 16384 --reasoning-effort minimal --temperature 0.3 --workers 2
```

### D. Ekstrak / Terapkan Glosarium Istilah Konsisten
```bash
# Ekstrak glosarium otomatis dari bab awal yang sudah di-TL & normalisasi cache
python3 translate.py --novel <slug_novel> --auto-glossary
```

### E. Daftarkan Novel Baru, Append Bab Ongoing, Audit, & Rakit Ulang
```bash
# Daftarkan Light Novel multi-volume
python3 translate.py --add-novel -i "/path/to/vol_06.epub" --series my_ln --volume 6 -sl Japanese -tl Indonesian

# Daftarkan Web Novel baru
python3 translate.py --add-novel -i "/path/to/raw.epub" --slug my_webnovel -sl Korean -tl Indonesian

# Tambah bab lanjutan web novel
python3 translate.py --novel my_webnovel --append-chapters "/path/to/new_chapters/"

# Cek status, audit kualitas, baca bab 14, dan rakit ulang EPUB saja
python3 translate.py --novel my_webnovel --status
python3 translate.py --novel my_webnovel --audit
python3 translate.py --novel my_webnovel --view 14
python3 translate.py --novel my_webnovel --build-only --format epub
```

---

## 7. Konfigurasi Global (`.env`)

Salin [.env.example](.env.example) menjadi `.env` di root proyek, lalu isi endpoint dan API key Anda:

```ini
# TIER 1: Primary Model
TIER1_MODEL=your_primary_model_here
TIER1_URL=https://api.example-router.com/v1/chat/completions
TIER1_API_KEY=your_tier1_api_key_here

# TIER 2: Secondary Fallback (untuk refusal / failover cloud)
TIER2_MODEL=your_secondary_uncensored_model_here
TIER2_URL=https://api.example-router.com/v1/chat/completions
TIER2_API_KEY=your_tier2_api_key_here

# TIER 3: Tertiary Fallback (Local LLM LM Studio / Ollama)
TIER3_MODEL=local-model
TIER3_URL=http://127.0.0.1:1234/v1/chat/completions
TIER3_API_KEY=lm-studio

# Default Pipeline & Database
DEFAULT_WORKERS=4
DEFAULT_CHUNK_SIZE=35
DEFAULT_SOURCE_LANG=Korean
DEFAULT_TARGET_LANG=Indonesian
DATABASE_PATH=data/novels_cache.db
```
