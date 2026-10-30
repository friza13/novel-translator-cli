# Pipeline Translasi Novel Master (Universal CLI & Single .env)

Engine translasi web novel & light novel profesional (Korea / Jepang / English -> Bahasa Indonesia / Lainnya) dengan arsitektur bersih, bebas berkas konfigurasi ganda, dan terintegrasi dalam 1 folder proyek.

## Struktur Direktori Proyek
```text
TL_script_novel/
├── .env                # SATU-SATUNYA berkas konfigurasi global (Model AI, Router, Workers)
├── .env.example        # Template konfigurasi environment
├── translate.py        # SATU-SATUNYA script CLI eksekutor
├── core/               # Modul mesin translasi
│   ├── cache.py        # Manajemen cache SQLite terpadu
│   ├── engine.py       # Klien LLM (3-Tier Fallback & Circuit Breaker)
│   ├── parser.py       # Parser EPUB / TXT & preservasi tanda baca novel
│   └── builder.py      # Assembler EPUB 3 & TXT berstandar publikasi
├── data/
│   └── novels_cache.db # SATU-SATUNYA database SQLite untuk SEMUA novel
└── README.md
```

## Penggunaan (Manual I/O CLI)

### 1. Menentukan Input Naskah & Output Terjemahan Bebas
Anda dapat mengarahkan input (baik berkas `.epub`, folder `.txt`, maupun berkas tunggal) dan menentukan folder output secara manual:
```bash
# Contoh 1: Menerjemahkan folder episode TXT
python translate.py -i "/home/priz/Downloads/Vita_Novel_TXT" -o "/home/priz/Documents/list_novel/vita_wont_lose/indo" --title "Vita Takkan Kalah!" -sl English -tl Indonesian

# Contoh 2: Menerjemahkan berkas EPUB mentah
python translate.py -i "/home/priz/Wolf_Slave_RAW.epub" -o "/home/priz/Documents/list_novel/wolf_slave/indo" -sl Korean -tl Indonesian
```

### 2. Memeriksa Status Bab & Audit Kualitas
```bash
# Melihat tabel bab selesai/belum (seperti Calibre)
python translate.py -i "/path/to/raw_or_eng" -s

# Audit linguistik (deteksi refusal, kebocoran teks asing, entitas HTML)
python translate.py -i "/path/to/raw_or_eng" --audit

# Melihat teks terjemahan bab tertentu langsung di terminal
python translate.py -i "/path/to/raw_or_eng" -v 5
```

### 3. Seleksi Bab Tertentu
```bash
# Hanya bab 14 sampai 30
python translate.py -i "/path/to/raw_or_eng" --chapters 14-30
```

### 4. Melihat Semua Novel di Database Proyek
```bash
python translate.py --list-novels
```
