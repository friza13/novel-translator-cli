#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
translate.py
Pipeline Translasi Novel Master Multibahasa Terpadu:
- Mode Interaktif Bertingkat (Library Manager -> Novel Action Menu).
  * Level 1: Pilih novel dari daftar database, atau tekan [A] untuk Tambah Novel Baru.
  * Level 2: Menu aksi novel (Status bab, Baca bab, Terjemahkan TODO/Range, Audit, Ekspor format).
- Pilihan Ekspor Format Bebas: Bisa pilih ekspor EPUB 3 saja, TXT saja, atau Keduanya.
- Flag Mode Penuh: Mendukung otomasi via CLI (--novel <slug>, -i, -o, --chapters, --format, dll.).
- 1 Konfigurasi Global (.env) & 1 Database SQLite Terpadu (data/novels_cache.db).
- 3-Tier Fallback Independen (Gemini -> Cloudflare Llama -> LM Studio Lokal) & Circuit Breaker.
- Preservasi Sastra Penuh (Semantic fidelity, tanda baca khusus <telepati>, em-dash, anti-clumping).
"""

import os
import sys
import re
import json
import argparse
import time
import sqlite3
import shutil
from typing import List, Dict, Any, Set, Tuple, Optional
from concurrent.futures import ThreadPoolExecutor, as_completed

from core import NovelCache, TranslationEngine, AllModelsFailedException, NovelParser, EbookBuilder

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ENV_FILE = os.path.join(PROJECT_DIR, ".env")
DEFAULT_DB_FILE = os.path.join(PROJECT_DIR, "data", "novels_cache.db")

REFUSAL_TERMS = [
    "tidak dapat menerjemahkan", "konten seksual", "kebijakan keamanan",
    "kebijakan keselamatan", "memuat deskripsi aktivitas seksual", "seksual eksplisit",
    "pornografi", "materi dewasa", "i cannot translate", "as an ai", "i apologize",
    "cannot fulfill", "safety constraints"
]
BAD_CALQUES = ["dua detik", "menekukkan tangan", "seperti ini terkena", "berkedip-kedip cepat"]

def load_env_file(env_path: str = DEFAULT_ENV_FILE) -> Dict[str, str]:
    """Memuat variabel dari berkas .env tunggal."""
    env_vars = {}
    if os.path.exists(env_path):
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    k, v = k.strip(), v.strip()
                    env_vars[k] = v
                    if k not in os.environ:
                        os.environ[k] = v
    return env_vars

def log(msg: str):
    ts = time.strftime("[%Y-%m-%d %H:%M:%S]")
    print(f"{ts} {msg}", flush=True)

def derive_slug(input_path: str, title: str = "") -> str:
    """Menurunkan identifier slug dari judul atau nama folder/file input."""
    base = title if title else os.path.basename(os.path.abspath(input_path))
    base = re.sub(r'\.(?:epub|txt|zip)$', '', base, flags=re.IGNORECASE)
    base = re.sub(r'\[.*?\]|\(.*?\)', '', base).strip()
    slug = re.sub(r'[^a-zA-Z0-9]+', '_', base).strip('_').lower()
    return slug if slug else "novel"

def find_cover_image(novel_slug: str, input_path: str = "", out_dir: str = "", explicit: str = "") -> str:
    """Mencari berkas gambar sampul secara cerdas dari berbagai direktori."""
    if explicit and os.path.exists(explicit):
        return os.path.abspath(explicit)

    candidates = [
        f"/home/priz/Documents/list_novel/{novel_slug}/cover.jpg",
        f"/home/priz/Documents/list_novel/{novel_slug}/cover.png",
        f"/home/priz/Documents/list_novel/{novel_slug}/cover.webp",
        os.path.join(out_dir, "..", "cover.jpg") if out_dir else "",
        os.path.join(out_dir, "..", "cover.png") if out_dir else "",
        os.path.join(out_dir, "..", "assets", "cover.jpg") if out_dir else "",
        os.path.join(out_dir, "..", "assets", "1.webp") if out_dir else "",
        os.path.join(out_dir, "cover.jpg") if out_dir else "",
        os.path.join(input_path, "cover.jpg") if input_path and os.path.isdir(input_path) else "",
        os.path.join(input_path, "cover.png") if input_path and os.path.isdir(input_path) else "",
        "/tmp/cover.jpg"
    ]
    for c in candidates:
        if c and os.path.exists(c):
            return os.path.abspath(c)
    return ""

def parse_chapter_selection(selection_str: str, max_count: int) -> Set[int]:
    """Mengurai seleksi bab seperti '1,3,5-8,20' menjadi set indeks bab (1-indexed)."""
    selected = set()
    if not selection_str:
        return set(range(1, max_count + 1))
    
    parts = selection_str.split(",")
    for p in parts:
        p = p.strip()
        if "-" in p:
            sub = p.split("-")
            start, end = int(sub[0]), int(sub[1])
            for i in range(start, end + 1):
                if 1 <= i <= max_count:
                    selected.add(i)
        elif p.isdigit():
            val = int(p)
            if 1 <= val <= max_count:
                selected.add(val)
    return selected

def print_status_table(raw_chapters: List[Dict[str, Any]], cache: NovelCache, novel_title: str, src_lang: str, tgt_lang: str):
    """Menampilkan tabel status per bab di terminal."""
    print(f"\n{'='*85}")
    print(f" STATUS BAB TRANSLASI: {novel_title} [{src_lang} -> {tgt_lang}]")
    print(f"{'='*85}")
    print(f"{'No':>4} | {'ID / Berkas':<22} | {'Status':<8} | {'Paragraf (Raw->TL)':<18} | {'Judul Bab'}")
    print(f"{'-'*5}+-{'-'*22}+-{'-'*8}+-{'-'*18}+-{'-'*30}")

    done_count = 0
    total_raw_p = 0
    total_tl_p = 0

    for idx, ch in enumerate(raw_chapters, 1):
        ch_id = ch["id"]
        raw_p_count = len(ch.get("paragraphs", []))
        total_raw_p += raw_p_count

        cached = cache.get_chapter(ch_id)
        if cached and cached.get("paragraphs"):
            tl_p_count = len(cached["paragraphs"])
            status = "\033[92m[DONE]\033[0m"
            done_count += 1
            total_tl_p += tl_p_count
            title = cached.get("title") or ch.get("raw_title") or f"Bab {idx}"
            ratio_str = f"{raw_p_count:3d} -> {tl_p_count:3d}"
        else:
            status = "\033[90m[TODO]\033[0m"
            title = ch.get("raw_title") or f"Bab {idx}"
            ratio_str = f"{raw_p_count:3d} ->   0"

        title_display = (title[:30] + '..') if len(title) > 32 else title
        print(f"{idx:4d} | {ch_id:<22} | {status} | {ratio_str:<18} | {title_display}")

    pct = (done_count / len(raw_chapters) * 100) if raw_chapters else 0
    print(f"{'-'*85}")
    print(f"Total: {len(raw_chapters)} Bab | Selesai: {done_count} ({pct:.1f}%) | Belum: {len(raw_chapters) - done_count}")
    print(f"Total Paragraf: {total_raw_p} Raw -> {total_tl_p} Terjemahan")
    print(f"{'='*85}\n")

def run_quality_audit(raw_chapters: List[Dict[str, Any]], cache: NovelCache, novel_title: str, tgt_lang: str):
    """Mengecek dan mengaudit kualitas linguistik terjemahan di cache."""
    print(f"\n{'='*85}")
    print(f" AUDIT MUTU & VALIDASI LINGUISTIK: {novel_title} (Target: {tgt_lang})")
    print(f"{'='*85}")

    tgt_lower = tgt_lang.lower()
    check_latin_target = tgt_lower in ["indonesian", "english", "french", "german", "spanish", "id", "en", "fr"]

    issues_found = []
    for idx, ch in enumerate(raw_chapters, 1):
        ch_id = ch["id"]
        cached = cache.get_chapter(ch_id)
        if not cached or not cached.get("paragraphs"):
            continue

        raw_count = len(ch.get("paragraphs", []))
        paras = cached.get("paragraphs", [])
        tl_count = len(paras)
        full_text = "\n".join(paras).lower()

        ch_issues = []
        for r in REFUSAL_TERMS:
            if r in full_text:
                ch_issues.append(f"AI Refusal ('{r}')")
                break

        if check_latin_target:
            if re.search(r'[\u4e00-\u9fff]', full_text):
                ch_issues.append("Karakter Hanzi")
            if re.search(r'[\uac00-\ud7a3]', full_text):
                ch_issues.append("Karakter Hangul")

        if any(h in full_text for h in ["&#160;", "&nbsp;", "&amp;#160;"]):
            ch_issues.append("Entitas HTML bocor")

        if "indo" in tgt_lower or tgt_lower == "id":
            for b in BAD_CALQUES:
                if b in full_text:
                    ch_issues.append(f"Terjemahan kaku ('{b}')")

        if raw_count > 0 and (tl_count / raw_count) < 0.38:
            ch_issues.append(f"Teks terpotong ({tl_count}/{raw_count} paras)")

        if ch_issues:
            issues_found.append((idx, ch_id, cached.get("title", f"Bab {idx}"), ch_issues))

    if not issues_found:
        print("\033[92m[PASS] SELURUH BAB LENGKAP & LOLOS AUDIT 100%! Tidak ditemukan anomali konteks/format.\033[0m")
    else:
        print(f"\033[91m[PERHATIAN] Ditemukan {len(issues_found)} bab yang memerlukan perbaikan:\033[0m")
        print(f"{'No':>4} | {'ID Berkas':<20} | {'Judul':<25} | {'Catatan Masalah'}")
        print(f"{'-'*5}+-{'-'*20}+-{'-'*25}+-{'-'*30}")
        for idx, ch_id, title, issues in issues_found:
            t_disp = (title[:23] + '..') if len(title) > 25 else title
            print(f"{idx:4d} | {ch_id:<20} | {t_disp:<25} | {', '.join(issues)}")
        print(f"\nTip perbaikan: gunakan --chapters {','.join(str(x[0]) for x in issues_found)} --force\n")
    print(f"{'='*85}\n")

def view_chapter(raw_chapters: List[Dict[str, Any]], cache: NovelCache, target_idx: int):
    """Menampilkan isi lengkap bab terjemahan di terminal untuk inspeksi langsung."""
    if not (1 <= target_idx <= len(raw_chapters)):
        print(f"Error: Nomor bab harus antara 1 dan {len(raw_chapters)}")
        return
    ch = raw_chapters[target_idx - 1]
    cached = cache.get_chapter(ch["id"])
    if not cached or not cached.get("paragraphs"):
        print(f"[INFO] Bab {target_idx} ({ch['id']}) belum diterjemahkan.")
        return

    print(f"\n{'='*75}")
    print(f" BAB {target_idx}: {cached.get('title', ch.get('raw_title', ''))}")
    print(f" ID: {ch['id']} | Total Paragraf: {len(cached['paragraphs'])}")
    print(f"{'='*75}\n")
    for p in cached["paragraphs"]:
        print(f"{p}\n")
    print(f"{'='*75}\n")

def process_single_chapter(ch_data, parser, engine, cache, force=False):
    ch_id = ch_data["id"]
    raw_title = ch_data.get("raw_title", "")
    paras = ch_data.get("paragraphs", [])

    if not force:
        cached = cache.get_chapter(ch_id)
        if cached and cached.get("paragraphs"):
            p_len = len(cached["paragraphs"])
            if p_len >= int(len(paras) * 0.40) and p_len > 15:
                return ch_id, cached["title"], cached["paragraphs"], True

    if not paras:
        return ch_id, raw_title, [], True

    chunks = parser.chunk_paragraphs(paras)
    translated_paras = []
    failed = False

    for c_idx, chunk in enumerate(chunks, 1):
        t_start = time.time()
        out, tier_info = engine.translate_chunk_info(chunk, chapter_id=ch_id, chunk_idx=c_idx)
        elapsed = time.time() - t_start
        if not out:
            failed = True
            break
        lines = parser.sanitize_translated_lines(out)
        translated_paras.extend(lines)
        log(f"   [Chunk {c_idx}/{len(chunks)}] Selesai via {tier_info} dalam {elapsed:.1f}s ({len(lines)} paragraf)")
        time.sleep(0.2)

    # Ambang batas kelolosan: jika bab sangat pendek (< 10 paragraf), cukup minimal 1 paragraf
    min_expected = min(len(paras), max(1, int(len(paras) * 0.40)))
    if failed or len(translated_paras) < min_expected:
        log(f"[WARN]  Bab {ch_id} gagal atau terpotong ({len(translated_paras)}/{len(paras)} paragraf). Tidak disimpan ke cache.")
        return ch_id, raw_title, [], False

    id_title = raw_title
    m_ch = re.match(r'^(?:(?:Chapter|Episode|Bab)\s+(\d+)|(\d+)\s*화)\s*(.*)$', raw_title.strip(), re.IGNORECASE)
    if m_ch:
        ch_num = m_ch.group(1) or m_ch.group(2)
        sub = m_ch.group(3).strip(" :-–—")
        # Jika sub-judul hanya berisi pengulangan bab seperti "CHPTER 21" atau kosong, lewati
        if sub and not re.match(r'^(?:Chapter|Bab|Ch)\s*\d+$', sub, re.IGNORECASE):
            try:
                t_out, _ = engine.translate_chunk_info([sub], chapter_id=ch_id, chunk_idx=0)
                if t_out:
                    t_clean = parser.sanitize_translated_lines(t_out)
                    if t_clean and len(t_clean[0]) < 80 and not any(r in t_clean[0].lower() for r in REFUSAL_TERMS):
                        sub_tl = t_clean[0].replace('"', '').replace('“', '').replace('”', '').strip()
                        # Jika hasil translasi sub-judul masih mengandung karakter Hangul/Hanzi, buang karakter asingnya
                        if re.search(r'[\uac00-\ud7a3\u4e00-\u9fff]', sub_tl):
                            sub_tl = ""
                        if sub_tl:
                            id_title = f"Bab {ch_num}: {sub_tl}"
                        else:
                            id_title = f"Bab {ch_num}"
                    else:
                        id_title = f"Bab {ch_num}"
            except Exception:
                id_title = f"Bab {ch_num}"
        else:
            id_title = f"Bab {ch_num}"
    elif raw_title and not ch_data.get("is_notice"):
        try:
            t_out = engine.translate_chunk([raw_title], chapter_id=ch_id, chunk_idx=0)
            if t_out:
                t_clean = parser.sanitize_translated_lines(t_out)
                if t_clean and len(t_clean[0]) < 80 and not any(r in t_clean[0].lower() for r in REFUSAL_TERMS):
                    cand = t_clean[0].replace('"', '').replace('“', '').replace('”', '').strip()
                    if not re.search(r'[\uac00-\ud7a3\u4e00-\u9fff]', cand):
                        id_title = cand
        except Exception:
            pass

    cache.set_chapter(ch_id, id_title, raw_title, translated_paras)
    log(f"[DONE]  Bab {ch_id} -> '{id_title}' ({len(translated_paras)} paragraf disimpan)")
    return ch_id, id_title, translated_paras, False

def export_ebook_files(compiled_chapters: List[Dict[str, Any]], builder: EbookBuilder,
                       out_dir: str, novel_slug: str, export_format: str = "both"):
    """
    Mengekspor berkas terjemahan dengan opsi format: 'epub', 'txt', atau 'both'.
    Tidak bergantung pada format input asli (bisa input folder txt -> keluar epub, atau sebaliknya).
    """
    os.makedirs(out_dir, exist_ok=True)
    out_epub = os.path.join(out_dir, f"{novel_slug}_ID.epub")
    out_txt = os.path.join(out_dir, f"{novel_slug}_ID.txt")
    mirror_epub = f"/home/priz/{os.path.basename(out_epub)}"

    fmt = export_format.lower()
    exported = []

    if fmt in ["both", "epub"]:
        builder.build_epub(compiled_chapters, out_epub)
        try:
            shutil.copyfile(out_epub, mirror_epub)
        except Exception:
            pass
        exported.append(f"EPUB 3: {out_epub}")

    if fmt in ["both", "txt"]:
        builder.build_txt(compiled_chapters, out_txt)
        exported.append(f"TXT   : {out_txt}")

    return exported, out_epub, out_txt, mirror_epub

def execute_translation_job(target_chapters: List[Dict[str, Any]], raw_chapters: List[Dict[str, Any]],
                            novel_parser: NovelParser, engine: TranslationEngine, cache: NovelCache,
                            builder: EbookBuilder, out_dir: str, novel_slug: str, workers: int,
                            export_format: str = "both", force: bool = False):
    """Menjalankan translasi untuk kumpulan bab target dan merakit hasilnya."""
    log(f"Memulai penerjemahan {len(target_chapters)} bab dengan {workers} worker paralel...")
    circuit_broken = False
    circuit_error = None

    with ThreadPoolExecutor(max_workers=workers) as executor:
        future_to_ch = {
            executor.submit(process_single_chapter, ch, novel_parser, engine, cache, force): ch
            for ch in target_chapters
        }
        for f in as_completed(future_to_ch):
            ch_info = future_to_ch[f]
            try:
                f.result()
            except AllModelsFailedException as e:
                circuit_broken = True
                circuit_error = e
                log(f"\n[CIRCUIT BREAKER] Terdeteksi kegagalan pada seluruh 3 tier model di bab {e.chapter_id}!")
                for fut in future_to_ch:
                    fut.cancel()
                break
            except Exception as e:
                log(f"[ERROR] Exception worker pada bab {ch_info['id']}: {e}")

    # Kumpulkan seluruh bab dari database terpadu untuk merakit
    all_cached = cache.get_all_chapters()
    compiled_chapters = [c for c in all_cached if c.get("paragraphs")]
    if not compiled_chapters:
        for ch in raw_chapters:
            cached = cache.get_chapter(ch["id"])
            if cached and cached.get("paragraphs"):
                compiled_chapters.append(cached)

    if circuit_broken and circuit_error:
        print(f"\n\033[91m{'='*85}\033[0m")
        print(f"\033[91m[CIRCUIT BREAKER: TRANSLASI DIHENTIKAN OTOMATIS]\033[0m")
        print(f"Lokasi Berhenti : Bab {circuit_error.chapter_id} (Potongan {circuit_error.chunk_idx})")
        print(f"Penyebab Kegagalan di Seluruh 3 Tier Model:")
        for tier_name, reason in circuit_error.reasons.items():
            print(f"  * {tier_name:<35} : {reason}")
        print(f"\nTindakan Pengamanan Sistem:")
        print(f"- Sisa antrean translasi otomatis DIHENTIKAN agar kuota API dan token tidak terbuang.")
        print(f"- Seluruh {len(compiled_chapters)} bab yang telah sukses tetap TERSIMPAN AMAN di database SQLite.")
        print(f"- Merakit berkas e-book & teks parsial dari bab yang telah selesai...")
        print(f"\033[91m{'='*85}\033[0m\n")

    log(f"Bab lengkap di database terpadu: {len(compiled_chapters)} / {len(raw_chapters)}")
    if compiled_chapters:
        exported, out_epub, out_txt, mirror_epub = export_ebook_files(
            compiled_chapters, builder, out_dir, novel_slug, export_format
        )
        for exp in exported:
            log(f"Tersimpan: {exp}")

# =============================================================================
# INTERACTIVE TUI MENUS (Level 1: Library Manager, Level 2: Novel Action Menu)
# =============================================================================

def load_novel_objects(novel_meta: Dict[str, Any], env: Dict[str, str], db_path: str):
    """Menyiapkan objek parser, engine, cache, dan builder untuk satu novel."""
    novel_slug = novel_meta["slug"]
    novel_title = novel_meta.get("title", novel_slug)
    src_lang = novel_meta.get("source_lang", env.get("DEFAULT_SOURCE_LANG", "Korean"))
    tgt_lang = novel_meta.get("target_lang", env.get("DEFAULT_TARGET_LANG", "Indonesian"))
    input_path = novel_meta["source_path"]
    out_dir = novel_meta.get("output_dir", f"/home/priz/Documents/list_novel/{novel_slug}/indo")
    chunk_size = int(env.get("DEFAULT_CHUNK_SIZE", 35))

    default_router_key = env.get("ROUTER_API_KEY", os.environ.get("HERMES_CUSTOM_ROUTER_PRIZFTM_MY_ID_API_KEY", ""))
    default_router_url = env.get("ROUTER_URL", "https://router.prizftm.my.id/v1/chat/completions")

    asset_dir = os.path.join(os.path.dirname(os.path.abspath(out_dir)), "assets")
    os.makedirs(asset_dir, exist_ok=True)

    cover_file = novel_meta.get("cover_path") or find_cover_image(novel_slug, input_path, out_dir)

    cfg = {
        "slug": novel_slug,
        "title": novel_title,
        "author": novel_meta.get("author") or "랑향",
        "source_lang": src_lang,
        "target_lang": tgt_lang,
        "target_lang_code": "id" if "indo" in tgt_lang.lower() else "en",
        "tier1_model": env.get("TIER1_MODEL") or "ag/gemini-3.8-flash-high",
        "tier1_url": env.get("TIER1_URL") or default_router_url,
        "tier1_api_key": env.get("TIER1_API_KEY") or default_router_key,
        "tier2_model": env.get("TIER2_MODEL") or "cf/@cf/meta/llama-3.3-70b-instruct-fp8-fast",
        "tier2_url": env.get("TIER2_URL") or default_router_url,
        "tier2_api_key": env.get("TIER2_API_KEY") or default_router_key,
        "tier3_model": env.get("TIER3_MODEL") or "local-model",
        "tier3_url": env.get("TIER3_URL") or "http://127.0.0.1:1234/v1/chat/completions",
        "tier3_api_key": env.get("TIER3_API_KEY") or "lm-studio",
        "cover_image": cover_file,
        "asset_dir": asset_dir
    }

    cache = NovelCache(novel_slug, db_path=db_path)
    engine = TranslationEngine(cfg)
    novel_parser = NovelParser(chunk_size=chunk_size)
    builder = EbookBuilder(cfg)

    # Muat raw chapters
    if os.path.isdir(input_path):
        t_map = {}
        for cand in [os.path.join(input_path, "titles.json"), os.path.join(os.path.dirname(input_path), "titles.json")]:
            if os.path.exists(cand):
                try:
                    with open(cand, "r", encoding="utf-8") as tf:
                        raw_map = json.load(tf)
                        t_map = {int(k): v for k, v in raw_map.items()}
                        break
                except Exception:
                    pass
        raw_chapters = novel_parser.load_from_txt_dir(input_path, title_mapping=t_map)
    elif input_path.endswith(".epub"):
        raw_chapters = novel_parser.load_from_epub(input_path, asset_dir=asset_dir)
        if not cover_file:
            for ext in [".jpg", ".png", ".webp", ".jpeg"]:
                c_cand = os.path.join(asset_dir, f"cover{ext}")
                if os.path.exists(c_cand):
                    cover_file = c_cand
                    cfg["cover_image"] = cover_file
                    builder.cover_path = cover_file
                    break
    elif input_path.endswith(".txt"):
        with open(input_path, 'r', encoding='utf-8', errors='ignore') as fp:
            lines = [l.strip() for l in fp.readlines() if l.strip()]
        clean_p = [novel_parser.clean_raw_paragraph(l, is_html=False) for l in lines]
        raw_chapters = [{"id": os.path.basename(input_path), "raw_title": novel_title, "paragraphs": [p for p in clean_p if p], "is_notice": False}]
    else:
        raw_chapters = []

    return raw_chapters, cache, engine, novel_parser, builder, out_dir

def interactive_novel_menu(novel_meta: Dict[str, Any], env: Dict[str, str], db_path: str):
    """Level 2: Menu Aksi Khusus untuk Satu Novel yang Dipilih."""
    novel_slug = novel_meta["slug"]
    novel_title = novel_meta.get("title", novel_slug)
    src_lang = novel_meta.get("source_lang", "Korean")
    tgt_lang = novel_meta.get("target_lang", "Indonesian")
    workers = int(env.get("DEFAULT_WORKERS", 4))

    print(f"\n[INFO] Memuat naskah {novel_title}...")
    try:
        raw_chapters, cache, engine, novel_parser, builder, out_dir = load_novel_objects(novel_meta, env, db_path)
    except Exception as e:
        print(f"\n[ERROR] Gagal memuat naskah: {e}")
        input("Tekan Enter untuk kembali ke Library...")
        return

    while True:
        done_count = 0
        for ch in raw_chapters:
            c = cache.get_chapter(ch["id"])
            if c and c.get("paragraphs"):
                done_count += 1
        pct = (done_count / len(raw_chapters) * 100) if raw_chapters else 0

        print(f"\n{'='*80}")
        print(f" NOVEL TRANSLATOR CLI - ACTION MENU")
        print(f" Judul Novel : {novel_title} ({novel_slug})")
        print(f" Bahasa      : [{src_lang} -> {tgt_lang}]")
        print(f" Progres     : {done_count} / {len(raw_chapters)} Bab ({pct:.1f}% Selesai)")
        print(f" Workers     : {workers} Thread Paralel")
        print(f" Lokasi Out  : {out_dir}")
        print(f"{'='*80}")
        print("  [1] Lihat Tabel Status Seluruh Bab (List & Progress Ala Calibre)")
        print("  [2] Baca / View Isi Bab Terjemahan di Layar Terminal")
        print("  [3] Terjemahkan Bab Tertentu (Pilih Range, misal: 14-30)")
        print("  [4] Terjemahkan Seluruh Bab yang Belum Selesai (Auto-TODO)")
        print("  [5] Jalankan Audit Mutu & Validasi Linguistik")
        print("  [6] Ekspor Berkas Hasil Terjemahan (Pilih: EPUB saja / TXT saja / Keduanya)")
        print("  [7] Atur Jumlah Worker Paralel (Saat Ini: {})".format(workers))
        print("  [8] Tambah Bab Baru / Lanjutan (Append Bab dari File TXT / Folder / EPUB Baru)")
        print("  [0] Kembali ke Daftar Novel (Library)")
        print(f"{'='*80}")

        try:
            choice = input("Pilih menu [0-8]: ").strip()
        except (KeyboardInterrupt, EOFError):
            break

        if choice == "1":
            print_status_table(raw_chapters, cache, novel_title, src_lang, tgt_lang)
            input("Tekan Enter untuk kembali...")
        elif choice == "2":
            num_str = input(f"\nMasukkan nomor bab yang ingin dibaca (1-{len(raw_chapters)}, 0 batal): ").strip()
            if num_str.isdigit() and int(num_str) > 0:
                view_chapter(raw_chapters, cache, int(num_str))
            input("Tekan Enter untuk kembali...")
        elif choice == "3":
            sel_str = input(f"\nMasukkan rentang bab yang ingin di-TL (misal: 14-30 atau 5, 0 batal): ").strip()
            if sel_str and sel_str != "0":
                selected = parse_chapter_selection(sel_str, len(raw_chapters))
                targets = [ch for idx, ch in enumerate(raw_chapters, 1) if idx in selected]
                if targets:
                    execute_translation_job(targets, raw_chapters, novel_parser, engine, cache, builder,
                                           out_dir, novel_slug, workers, export_format="both", force=False)
            input("Tekan Enter untuk kembali...")
        elif choice == "4":
            targets = []
            for ch in raw_chapters:
                cached = cache.get_chapter(ch["id"])
                if not cached or not cached.get("paragraphs") or len(cached["paragraphs"]) < int(len(ch.get("paragraphs", [])) * 0.40):
                    targets.append(ch)
            if not targets:
                print("\n[INFO] Seluruh bab sudah selesai diterjemahkan (100% DONE)!")
            else:
                confirm = input(f"\nDitemukan {len(targets)} bab belum selesai. Mulai menerjemahkan? (y/n): ").strip().lower()
                if confirm == "y":
                    execute_translation_job(targets, raw_chapters, novel_parser, engine, cache, builder,
                                           out_dir, novel_slug, workers, export_format="both", force=False)
            input("Tekan Enter untuk kembali...")
        elif choice == "5":
            run_quality_audit(raw_chapters, cache, novel_title, tgt_lang)
            input("Tekan Enter untuk kembali...")
        elif choice == "6":
            print(f"\n{'-'*60}")
            print(" PILIH FORMAT EKSPOR BERKAS:")
            print("  [1] EPUB 3 saja")
            print("  [2] TXT saja")
            print("  [3] Keduanya (EPUB 3 & TXT)")
            print("  [0] Batal")
            print(f"{'-'*60}")
            f_choice = input("Pilihan format [0-3]: ").strip()
            fmt_map = {"1": "epub", "2": "txt", "3": "both"}
            if f_choice in fmt_map:
                all_cached = cache.get_all_chapters()
                compiled = [c for c in all_cached if c.get("paragraphs")]
                if not compiled:
                    for ch in raw_chapters:
                        c = cache.get_chapter(ch["id"])
                        if c and c.get("paragraphs"):
                            compiled.append(c)
                if compiled:
                    exported, out_epub, out_txt, mirror_epub = export_ebook_files(
                        compiled, builder, out_dir, novel_slug, fmt_map[f_choice]
                    )
                    print("\n[SUKSES] Berkas berhasil diekspor:")
                    for exp in exported:
                        print(f"  * {exp}")
                    if "epub" in fmt_map[f_choice] or fmt_map[f_choice] == "both":
                        print(f"  * Mirror Salinan Cepat: {mirror_epub}")
                else:
                    print("\n[INFO] Belum ada bab yang tersimpan di cache untuk diekspor.")
            input("\nTekan Enter untuk kembali...")
        elif choice == "7":
            w_input = input(f"\nMasukkan jumlah worker baru (1-8) [Saat ini: {workers}]: ").strip()
            if w_input.isdigit() and int(w_input) >= 1:
                workers = int(w_input)
                print(f"[SUKSES] Jumlah worker diubah menjadi {workers} thread paralel.")
            input("Tekan Enter untuk kembali...")
        elif choice == "8":
            print(f"\n{'-'*60}")
            print(" TAMBAH / LANJUTKAN BAB BARU (ONGOING APPEND)")
            print(f"{'-'*60}")
            app_path = input("Masukkan Path Berkas Bab Baru (EPUB / Folder TXT / Berkas TXT): ").strip()
            app_path = app_path.replace('"', '').replace("'", "").strip()
            if not app_path or not os.path.exists(app_path):
                print(f"\n[ERROR] Path tidak valid: {app_path}")
            else:
                app_path = os.path.abspath(app_path)
                p = NovelParser()
                new_chaps = []
                if os.path.isdir(app_path):
                    new_chaps = p.load_from_txt_dir(app_path)
                elif app_path.endswith(".epub"):
                    new_chaps = p.load_from_epub(app_path)
                elif app_path.endswith(".txt"):
                    with open(app_path, 'r', encoding='utf-8', errors='ignore') as fp:
                        lines = [l.strip() for l in fp.readlines() if l.strip()]
                    clean_p = [p.clean_raw_paragraph(l, is_html=False) for l in lines]
                    new_chaps = [{"id": os.path.basename(app_path), "raw_title": os.path.basename(app_path), "paragraphs": [cp for cp in clean_p if cp], "is_notice": False}]
                
                existing_ids = {c["id"] for c in raw_chapters}
                added = [c for c in new_chaps if c["id"] not in existing_ids]
                if not added:
                    print("\n[INFO] Tidak ada bab baru yang terdeteksi (semua bab sudah ada di daftar).")
                else:
                    raw_chapters.extend(added)
                    tot_p = sum(len(c.get("paragraphs", [])) for c in raw_chapters)
                    novel_meta["total_raw_chapters"] = len(raw_chapters)
                    novel_meta["total_raw_paragraphs"] = tot_p
                    cache.save_novel_metadata(novel_meta)
                    print(f"\n\033[92m[SUKSES] Berhasil menambahkan {len(added)} bab baru!\033[0m")
                    print(f"Total bab sekarang: {len(raw_chapters)} Bab ({tot_p:,} paragraf).")
            input("\nTekan Enter untuk kembali...")
        elif choice == "0":
            break

def add_volume_to_series(series_item: Dict[str, Any], env: Dict[str, str], db_path: str):
    """Mendaftarkan volume baru ke serial Light Novel yang sudah ada."""
    series_title = series_item["title"]
    volumes = series_item.get("volumes", [])
    next_vol_num = len(volumes) + 1

    print(f"\n{'-'*60}")
    print(f" TAMBAH VOLUME BARU KE SERIAL: {series_title}")
    print(f" Terdeteksi {len(volumes)} volume saat ini. Nomor volume baru: Volume {next_vol_num}")
    print(f"{'-'*60}")

    vol_in = input(f"Nomor Volume Baru [Default: {next_vol_num}]: ").strip()
    if vol_in.isdigit():
        next_vol_num = int(vol_in)

    v_path = input(f"Masukkan Path Berkas Volume {next_vol_num} (EPUB): ").strip()
    v_path = v_path.replace('"', '').replace("'", "").strip()
    if not v_path or not os.path.exists(v_path):
        print(f"\n[ERROR] Berkas tidak ditemukan: {v_path}")
        input("Tekan Enter untuk batal...")
        return

    v_path = os.path.abspath(v_path)
    sample = volumes[0] if volumes else {}
    series_slug = series_item.get("series_key") or (sample.get("slug", "novel").split("_vol")[0])
    vol_slug = f"{series_slug}_vol{next_vol_num:02d}"
    vol_title = f"{series_title} - Volume {next_vol_num}"
    src_lang = sample.get("source_lang", "Japanese")
    tgt_lang = sample.get("target_lang", "Indonesian")
    out_dir = sample.get("output_dir", f"/home/priz/Documents/list_novel/{series_slug}/indo")
    asset_dir = f"/home/priz/Documents/list_novel/{series_slug}/vol{next_vol_num:02d}_assets"

    print("\n[INFO] Memindai dan memfilter naskah volume...")
    p = NovelParser()
    raw_ch = p.load_from_epub(v_path, asset_dir=asset_dir)
    tot_p = sum(len(c.get("paragraphs", [])) for c in raw_ch)

    new_vol_data = {
        "slug": vol_slug,
        "title": vol_title,
        "author": sample.get("author", "Unknown"),
        "source_path": v_path,
        "source_type": "epub",
        "source_lang": src_lang,
        "target_lang": tgt_lang,
        "output_dir": out_dir,
        "cover_path": "",
        "total_raw_chapters": len(raw_ch),
        "total_raw_paragraphs": tot_p
    }
    NovelCache(vol_slug, db_path=db_path).save_novel_metadata(new_vol_data)
    print(f"\n\033[92m[SUKSES] Volume {next_vol_num} ({vol_title}) berhasil didaftarkan ke serial!\033[0m")
    print(f"Total bab terdeteksi: {len(raw_ch)} bab ({tot_p:,} paragraf).")
    input("Tekan Enter untuk membuka Volume baru ini...")
    interactive_novel_menu(new_vol_data, env, db_path)

def interactive_add_light_novel(env: Dict[str, str], db_path: str):
    """Flow khusus untuk mendaftarkan novel berbentuk buku / Light Novel (Multi-Volume)."""
    novels = NovelCache.list_all_novels(db_path)
    grouped = group_novels_by_series(novels)
    series_list = [g for g in grouped if g.get("is_series")]

    print(f"\n{'-'*60}")
    print(" FORMAT: NOVEL BERBENTUK BUKU / LIGHT NOVEL (MULTI-VOLUME)")
    print(f"{'-'*60}")
    print("  [1] Tambahkan Volume Baru ke Serial yang Sudah Ada")
    print("  [2] Daftarkan Serial Light Novel Baru (Mulai dari Volume 1)")
    print("  [0] Batal")
    print(f"{'-'*60}")

    ln_mode = input("Pilih mode [1-2, 0 batal]: ").strip()
    if ln_mode == "0" or not ln_mode:
        return

    if ln_mode == "1":
        if not series_list:
            print("\n[INFO] Belum ada serial Light Novel yang terdaftar. Mengalihkan ke buat serial baru...")
            ln_mode = "2"
        else:
            print("\n Pilih Serial yang Ingin Ditambahkan Volumenya:")
            for s_idx, s in enumerate(series_list, 1):
                print(f"  [{s_idx}] {s['title']} ({len(s.get('volumes', []))} Volume)")
            s_choice = input(f"Pilih serial [1-{len(series_list)}, 0 batal]: ").strip()
            if not s_choice.isdigit() or not (1 <= int(s_choice) <= len(series_list)):
                return
            target_series = series_list[int(s_choice) - 1]
            return add_volume_to_series(target_series, env, db_path)

    if ln_mode == "2":
        print(f"\n{'-'*60}")
        print(" BUAT SERIAL LIGHT NOVEL BARU")
        print(f"{'-'*60}")
        series_title = input("1. Judul Utama Serial (misal: Mushoku Tensei): ").strip()
        if not series_title:
            return
        slug_default = re.sub(r'[^a-zA-Z0-9]+', '_', series_title.lower()).strip('_')
        slug_input = input(f"2. Base Slug Serial [Default: {slug_default}]: ").strip()
        series_slug = slug_input if slug_input else slug_default

        vol_num_input = input("3. Nomor Volume Pertama [Default: 1]: ").strip()
        vol_num = int(vol_num_input) if vol_num_input.isdigit() else 1

        v_path = input(f"4. Masukkan Path Berkas Volume {vol_num} (EPUB): ").strip()
        v_path = v_path.replace('"', '').replace("'", "").strip()
        if not v_path or not os.path.exists(v_path):
            print(f"\n[ERROR] Berkas tidak ditemukan: {v_path}")
            input("Tekan Enter untuk batal...")
            return

        v_path = os.path.abspath(v_path)
        sl_default = env.get("DEFAULT_SOURCE_LANG", "Japanese")
        sl_input = input(f"5. Bahasa Asal [Default: {sl_default}]: ").strip()
        src_lang = sl_input if sl_input else sl_default

        tl_default = env.get("DEFAULT_TARGET_LANG", "Indonesian")
        tl_input = input(f"6. Bahasa Tujuan [Default: {tl_default}]: ").strip()
        tgt_lang = tl_input if tl_input else tl_default

        vol_slug = f"{series_slug}_vol{vol_num:02d}"
        vol_title = f"{series_title} - Volume {vol_num}"
        out_dir = f"/home/priz/Documents/list_novel/{series_slug}/indo"
        asset_dir = f"/home/priz/Documents/list_novel/{series_slug}/vol{vol_num:02d}_assets"

        print("\n[INFO] Memindai dan memfilter naskah volume...")
        p = NovelParser()
        raw_ch = p.load_from_epub(v_path, asset_dir=asset_dir)
        tot_p = sum(len(c.get("paragraphs", [])) for c in raw_ch)

        vol_data = {
            "slug": vol_slug,
            "title": vol_title,
            "author": "Unknown",
            "source_path": v_path,
            "source_type": "epub",
            "source_lang": src_lang,
            "target_lang": tgt_lang,
            "output_dir": out_dir,
            "cover_path": "",
            "total_raw_chapters": len(raw_ch),
            "total_raw_paragraphs": tot_p
        }
        NovelCache(vol_slug, db_path=db_path).save_novel_metadata(vol_data)
        print(f"\n\033[92m[SUKSES] Serial '{series_title}' dengan Volume {vol_num} berhasil didaftarkan!\033[0m")
        print(f"Total bab terdeteksi: {len(raw_ch)} bab ({tot_p:,} paragraf).")
        input("Tekan Enter untuk membuka Volume ini...")
        interactive_novel_menu(vol_data, env, db_path)

def interactive_add_novel(env: Dict[str, str], db_path: str):
    """Menambahkan novel baru secara interaktif dengan pemisahan tegas Web Novel vs Light Novel Buku."""
    print(f"\n{'='*80}")
    print(" TAMBAH NASKAH NOVEL KE DATABASE")
    print(f"{'='*80}")
    print(" Pilih Format Naskah:")
    print("  [1] Web Novel Biasa (Continuous / Bab Mengalir 1..N)")
    print("      -> Format bab berkelanjutan (Syosetu, Kakao, Novelpia, Munpia)")
    print("      -> Mendukung penambahan bab baru (append) kapan saja jika ongoing")
    print()
    print("  [2] Novel Berbentuk Buku / Light Novel (Multi-Volume / Berjilid Buku)")
    print("      -> Format buku/LN resmi (Dengeki Bunko, Sneaker, Overlap, dll.)")
    print("      -> Dikelompokkan per-volume dengan sekat pembatas volume & asset ilustrasi")
    print()
    print("  [0] Batal")
    print(f"{'='*80}")

    fmt_choice = input("Pilih format [1-2, 0 batal]: ").strip()
    if fmt_choice == "0" or not fmt_choice:
        return

    if fmt_choice == "2":
        return interactive_add_light_novel(env, db_path)

    # Format Web Novel Biasa
    print(f"\n{'-'*60}")
    print(" FORMAT: WEB NOVEL BIASA (CONTINUOUS)")
    print(f"{'-'*60}")
    in_path = input("1. Masukkan Path Naskah Sumber (EPUB / Folder TXT / Berkas TXT): ").strip()
    # Bersihkan kutipan jika di-paste dari GUI file manager
    in_path = in_path.replace('"', '').replace("'", "").strip()
    if not in_path or not os.path.exists(in_path):
        print(f"\n[ERROR] Path tidak ditemukan: {in_path}")
        input("Tekan Enter untuk batal...")
        return

    in_path = os.path.abspath(in_path)
    base_name = os.path.basename(in_path)
    base_name = re.sub(r'\.(?:epub|txt|zip)$', '', base_name, flags=re.IGNORECASE)
    base_name = re.sub(r'\[.*?\]|\(.*?\)', '', base_name).strip()

    title_input = input(f"2. Judul Novel [Default: {base_name}]: ").strip()
    title = title_input if title_input else base_name

    slug_default = derive_slug(in_path, title)
    slug_input = input(f"3. Slug Identifier [Default: {slug_default}]: ").strip()
    slug = slug_input if slug_input else slug_default

    sl_default = env.get("DEFAULT_SOURCE_LANG", "Korean")
    sl_input = input(f"4. Bahasa Asal Naskah [Default: {sl_default}]: ").strip()
    source_lang = sl_input if sl_input else sl_default

    tl_default = env.get("DEFAULT_TARGET_LANG", "Indonesian")
    tl_input = input(f"5. Bahasa Tujuan Terjemahan [Default: {tl_default}]: ").strip()
    target_lang = tl_input if tl_input else tl_default

    out_default = f"/home/priz/Documents/list_novel/{slug}/indo"
    out_input = input(f"6. Folder Tujuan Output [Default: {out_default}]: ").strip()
    output_dir = out_input if out_input else out_default

    source_type = "txt_dir" if os.path.isdir(in_path) else ("epub" if in_path.endswith(".epub") else "txt")

    print("\n[INFO] Memindai naskah novel...")
    parser = NovelParser()
    if source_type == "txt_dir":
        raw_ch = parser.load_from_txt_dir(in_path)
    elif source_type == "epub":
        raw_ch = parser.load_from_epub(in_path)
    else:
        raw_ch = []
    total_raw_p = sum(len(c.get("paragraphs", [])) for c in raw_ch)

    novel_data = {
        "slug": slug,
        "title": title,
        "author": "Unknown",
        "source_path": in_path,
        "source_type": source_type,
        "source_lang": source_lang,
        "target_lang": target_lang,
        "output_dir": output_dir,
        "cover_path": "",
        "total_raw_chapters": len(raw_ch),
        "total_raw_paragraphs": total_raw_p
    }

    cache = NovelCache(slug, db_path=db_path)
    cache.save_novel_metadata(novel_data)
    print(f"\n\033[92m[SUKSES] Web Novel '{title}' ({slug}) berhasil didaftarkan!\033[0m")
    print(f"Total bab terdeteksi: {len(raw_ch)} bab ({total_raw_p:,} paragraf).")
    input("Tekan Enter untuk membuka novel ini...")
    interactive_novel_menu(novel_data, env, db_path)

def group_novels_by_series(novels: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Mengelompokkan novel berseri/multi-volume agar tidak mengotori menu utama TUI.
    Mendeteksi pola judul seperti 'Judul - Volume X' atau slug '..._vol01'.
    """
    groups = {}
    order = []

    for n in novels:
        slug = n["slug"]
        title = n.get("title", slug)
        
        # Deteksi pola volume di judul atau slug
        vol_match = re.search(r'[-_ ]+(?:Volume|Vol\.?|第)[\s_]*(\d+)', title, re.IGNORECASE)
        slug_vol_match = re.search(r'_vol(\d+)$', slug, re.IGNORECASE)
        
        if vol_match or slug_vol_match:
            base_title = re.sub(r'[-_ ]+(?:Volume|Vol\.?|第)[\s_]*\d+.*$', '', title, flags=re.IGNORECASE).strip()
            base_slug = re.sub(r'_vol\d+$', '', slug, flags=re.IGNORECASE).strip()
            
            series_key = base_slug or base_title
            if series_key not in groups:
                groups[series_key] = {
                    "is_series": True,
                    "series_key": series_key,
                    "title": base_title or title,
                    "source_lang": n.get("source_lang", "?"),
                    "target_lang": n.get("target_lang", "?"),
                    "volumes": []
                }
                order.append(series_key)
            groups[series_key]["volumes"].append(n)
        else:
            groups[slug] = {
                "is_series": False,
                "series_key": slug,
                "title": title,
                "novel": n
            }
            order.append(slug)

    result = []
    for key in order:
        item = groups[key]
        if item["is_series"]:
            item["volumes"].sort(key=lambda x: (
                int(re.search(r'vol(\d+)', x['slug']).group(1)) if re.search(r'vol(\d+)', x['slug']) else 999
            ))
            tot_ch = sum(v.get("total_raw_chapters", 0) for v in item["volumes"])
            tot_dn = sum(v.get("done_chapters", 0) for v in item["volumes"])
            item["total_raw_chapters"] = tot_ch
            item["done_chapters"] = tot_dn
            result.append(item)
        else:
            result.append(item["novel"])

    return result

def interactive_volume_select_menu(series_item: Dict[str, Any], env: Dict[str, str], db_path: str):
    """Level 1.5: Sub-menu Pemilihan Volume untuk Novel Berseri."""
    series_title = series_item["title"]
    volumes = series_item["volumes"]

    while True:
        refreshed_vols = []
        for v in volumes:
            meta = NovelCache(v["slug"], db_path=db_path).get_novel_metadata(v["slug"]) or v
            refreshed_vols.append(meta)
        volumes = refreshed_vols

        print(f"\n{'='*80}")
        print(" NOVEL TRANSLATOR CLI - PILIH VOLUME")
        print(f" Serial : {series_title} ({len(volumes)} Volume Terdaftar)")
        print(f"{'='*80}")
        print(" Daftar Volume:")

        for idx, v in enumerate(volumes, 1):
            total = v.get("total_raw_chapters", 0)
            done = v.get("done_chapters", 0)
            pct = (done / total * 100) if total else 0
            print(f"  [{idx}] {v.get('title', v['slug'])} ({v['slug']})")
            print(f"      Progres: {done} / {total} Bab ({pct:.1f}% Selesai)")

        print(f"{'-'*80}")
        print("  [A] Tambah Volume Baru ke Serial Ini")
        print("  [B] Kembali ke Menu Perpustakaan Utama")
        print(f"{'='*80}")

        try:
            choice = input(f"Pilih nomor volume [1-{len(volumes)}], [A] Tambah Volume, atau [B] Kembali: ").strip()
        except (KeyboardInterrupt, EOFError):
            break

        if choice.upper() == "B":
            break
        elif choice.upper() == "A":
            add_volume_to_series(series_item, env, db_path)
        elif choice.isdigit() and 1 <= int(choice) <= len(volumes):
            selected_vol = volumes[int(choice) - 1]
            interactive_novel_menu(selected_vol, env, db_path)
        else:
            print("\nPilihan tidak valid. Silakan coba lagi.")

def interactive_library_menu(env: Dict[str, str], db_path: str):
    """Level 1: Menu Perpustakaan Utama (Pilih Novel atau Tambah Novel Baru)."""
    while True:
        novels = NovelCache.list_all_novels(db_path)
        grouped_items = group_novels_by_series(novels)

        print(f"\n{'='*80}")
        print(" NOVEL TRANSLATOR CLI - LIBRARY MANAGER")
        print(f" Database Proyek: {db_path}")
        print(f"{'='*80}")
        print(" Daftar Novel Terdaftar di Database:")

        if not grouped_items:
            print("   (Belum ada novel yang terdaftar)")
        else:
            for idx, item in enumerate(grouped_items, 1):
                if item.get("is_series"):
                    total = item.get("total_raw_chapters", 0)
                    done = item.get("done_chapters", 0)
                    pct = (done / total * 100) if total else 0
                    pair = f"{item.get('source_lang', '?')} -> {item.get('target_lang', '?')}"
                    vol_count = len(item.get("volumes", []))
                    print(f"  [{idx}] 📚 {item['title']} [{vol_count} Volume]")
                    print(f"      Bahasa: [{pair}] | Progres Serial: {done} / {total} Bab ({pct:.1f}% Selesai)")
                else:
                    total = item.get("total_raw_chapters", 0)
                    done = item.get("done_chapters", 0)
                    pct = (done / total * 100) if total else 0
                    pair = f"{item.get('source_lang', '?')} -> {item.get('target_lang', '?')}"
                    print(f"  [{idx}] 📖 {item['title']} ({item['slug']})")
                    print(f"      Bahasa: [{pair}] | Progres: {done} / {total} Bab ({pct:.1f}% Selesai)")

        print(f"{'-'*80}")
        print("  [A] Tambah Novel Baru (Daftarkan naskah raw/eng baru)")
        print("  [0] Keluar (Exit)")
        print(f"{'='*80}")

        try:
            choice = input(f"Pilih nomor novel [1-{len(grouped_items)}], [A] Tambah Baru, atau [0] Keluar: ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nKeluar dari program.")
            break

        if choice.upper() == "A":
            interactive_add_novel(env, db_path)
        elif choice == "0":
            print("\nSampai jumpa! Keluar dari program.\n")
            break
        elif choice.isdigit() and 1 <= int(choice) <= len(grouped_items):
            selected_item = grouped_items[int(choice) - 1]
            if selected_item.get("is_series"):
                interactive_volume_select_menu(selected_item, env, db_path)
            else:
                interactive_novel_menu(selected_item, env, db_path)
        else:
            print("\nPilihan tidak valid.")

# =============================================================================
# CLI ENTRY POINT & FLAG MODE
# =============================================================================

def main():
    parser = argparse.ArgumentParser(description="Pipeline Translasi Novel Master CLI (Interactive Library TUI & Batch CLI)")
    parser.add_argument("--novel", "-n", type=str, help="Nama slug novel yang sudah terdaftar di database")
    parser.add_argument("--input", "-i", type=str, help="Lokasi naskah raw / english (.epub, folder .txt, atau .txt)")
    parser.add_argument("--output", "-o", type=str, help="Lokasi penyimpanan output (.epub atau folder)")
    parser.add_argument("--title", "-t", type=str, help="Judul novel (opsional)")
    parser.add_argument("--author", "-a", type=str, default="Unknown", help="Nama penulis")
    parser.add_argument("--slug", type=str, help="Identifier unik novel di database (opsional)")
    parser.add_argument("--series", type=str, help="Slug atau nama serial induk (khusus Light Novel / Multi-Volume)")
    parser.add_argument("--volume", "--vol", type=int, help="Nomor volume (khusus Light Novel / Multi-Volume)")
    parser.add_argument("--append-chapters", type=str, help="Path ke berkas/folder bab baru untuk di-append ke web novel yang sudah ada")
    parser.add_argument("--cover", type=str, help="Path ke cover image (.jpg / .png)")
    parser.add_argument("--source-lang", "-sl", type=str, help="Bahasa asal (misal: Korean, English, Japanese)")
    parser.add_argument("--target-lang", "-tl", type=str, help="Bahasa tujuan (misal: Indonesian, English)")
    parser.add_argument("--format", "-f", type=str, choices=["epub", "txt", "both"], default="both", help="Format ekspor: epub, txt, atau both (default: both)")
    parser.add_argument("--menu", "-m", action="store_true", help="Buka Menu Interaktif Terminal (Library Manager TUI)")
    parser.add_argument("--add-novel", action="store_true", help="Daftarkan novel baru ke database via CLI")
    parser.add_argument("--status", "-s", action="store_true", help="Tampilkan tabel status bab per bab")
    parser.add_argument("--audit", action="store_true", help="Audit mutu & kualitas linguistik di database cache")
    parser.add_argument("--view", "-v", type=int, help="Tampilkan isi terjemahan bab tertentu di terminal (1-indexed)")
    parser.add_argument("--chapters", "-ch", type=str, help="Pilih bab tertentu (contoh: '1-13', '14-30')")
    parser.add_argument("--build-only", action="store_true", help="Hanya merakit EPUB/TXT dari cache tanpa panggil AI")
    parser.add_argument("--workers", "-w", type=int, help="Jumlah thread paralel")
    parser.add_argument("--force", action="store_true", help="Paksa terjemahkan ulang bab yang sudah ada di cache")
    parser.add_argument("--limit", type=int, default=0, help="Batasi jumlah bab yang diproses")
    parser.add_argument("--list-novels", "-l", action="store_true", help="Daftar seluruh novel di database proyek")

    args = parser.parse_args()

    # 1. Muat .env
    env = load_env_file()
    db_path = env.get("DATABASE_PATH", DEFAULT_DB_FILE)
    if not os.path.isabs(db_path):
        db_path = os.path.join(PROJECT_DIR, db_path)

    # Mode List Novels
    if args.list_novels:
        NovelCache("").list_all_novels(db_path)
        all_n = NovelCache.list_all_novels(db_path)
        print(f"\n{'='*75}")
        print(f" DAFTAR NOVEL DI DATABASE PROYEK ({db_path})")
        print(f"{'='*75}")
        print(f"{'Slug Novel':<22} | {'Total Bab':<12} | {'Progres Selesai'}")
        print(f"{'-'*22}+-{'-'*12}+-{'-'*28}")
        for n in all_n:
            t = n.get("total_raw_chapters", 0)
            d = n.get("done_chapters", 0)
            pct = (d / t * 100) if t else 0
            print(f"{n['slug']:<22} | {t:<12} | {d}/{t} bab ({pct:.1f}%)")
        print(f"{'='*75}\n")
        return

    # JIKA TIDAK ADA INPUT DAN TIDAK ADA NOVEL: Masuk ke Mode Interaktif Library Manager
    if not args.input and not args.novel:
        interactive_library_menu(env, db_path)
        return

    # Ambil metadata novel dari database jika --novel diberikan
    novel_meta = {}
    cache_lookup = NovelCache("", db_path=db_path)
    if args.novel:
        novel_meta = cache_lookup.get_novel_metadata(args.novel) or {}

    input_path = args.input or novel_meta.get("source_path", "")
    if not input_path:
        print(f"Error: Path naskah tidak ditemukan untuk novel '{args.novel}'. Tentukan dengan -i / --input.")
        sys.exit(1)

    input_path = os.path.abspath(input_path)
    if not os.path.exists(input_path):
        print(f"Error: Input path tidak ditemukan: {input_path}")
        sys.exit(1)

    # Tentukan parameter novel
    novel_title = args.title or novel_meta.get("title", "")
    if args.volume and not args.title:
        s_title = args.series or novel_title or "Novel"
        base_s_title = re.sub(r'[-_ ]+(?:Volume|Vol\.?|第)[\s_]*\d+.*$', '', s_title, flags=re.IGNORECASE).strip()
        novel_title = f"{base_s_title} - Volume {args.volume}"
    elif not novel_title:
        base_name = os.path.basename(input_path)
        base_name = re.sub(r'\.(?:epub|txt|zip)$', '', base_name, flags=re.IGNORECASE)
        base_name = re.sub(r'\[.*?\]|\(.*?\)', '', base_name).strip()
        novel_title = base_name if base_name else "Novel"

    # Slug handling
    if args.volume and not args.slug and not args.novel:
        s_slug = args.series or novel_meta.get("slug", derive_slug(input_path, novel_title))
        base_s_slug = re.sub(r'_vol\d+$', '', s_slug, flags=re.IGNORECASE).strip('_')
        novel_slug = f"{base_s_slug}_vol{args.volume:02d}"
    else:
        novel_slug = args.slug or args.novel or novel_meta.get("slug", derive_slug(input_path, novel_title))

    src_lang = args.source_lang or novel_meta.get("source_lang", env.get("DEFAULT_SOURCE_LANG", "Korean"))
    tgt_lang = args.target_lang or novel_meta.get("target_lang", env.get("DEFAULT_TARGET_LANG", "Indonesian"))
    out_dir = args.output or novel_meta.get("output_dir", f"/home/priz/Documents/list_novel/{novel_slug}/indo")
    workers = args.workers if args.workers is not None else int(env.get("DEFAULT_WORKERS", 4))

    source_type = "txt_dir" if os.path.isdir(input_path) else ("epub" if input_path.endswith(".epub") else "txt")
    cover_file = args.cover or novel_meta.get("cover_path") or find_cover_image(novel_slug, input_path, out_dir)

    # Mode Append Chapters via CLI
    if args.append_chapters:
        app_path = os.path.abspath(args.append_chapters)
        if not os.path.exists(app_path):
            print(f"[ERROR] Path bab baru tidak ditemukan: {app_path}")
            sys.exit(1)
        p_scan = NovelParser()
        new_ch = p_scan.load_from_txt_dir(app_path) if os.path.isdir(app_path) else p_scan.load_from_epub(app_path)
        cur_meta = cache_lookup.get_novel_metadata(novel_slug) or novel_meta
        if not cur_meta:
            print(f"[ERROR] Novel dengan slug '{novel_slug}' belum terdaftar. Daftarkan dulu dengan --add-novel.")
            sys.exit(1)
        # Ambil chapters yang ada
        orig_ch, cur_cache, _, _, _, _ = load_novel_objects(cur_meta, env, db_path)
        existing_ids = {c["id"] for c in orig_ch}
        added = [c for c in new_ch if c["id"] not in existing_ids]
        if not added:
            print(f"[INFO] Tidak ada bab baru untuk ditambahkan ke '{novel_slug}'.")
            return
        orig_ch.extend(added)
        tot_p = sum(len(c.get("paragraphs", [])) for c in orig_ch)
        cur_meta["total_raw_chapters"] = len(orig_ch)
        cur_meta["total_raw_paragraphs"] = tot_p
        cur_cache.save_novel_metadata(cur_meta)
        print(f"\033[92m[SUKSES] Berhasil menambahkan {len(added)} bab baru ke '{novel_slug}' via CLI!\033[0m")
        print(f"Total bab sekarang: {len(orig_ch)} Bab ({tot_p:,} paragraf).")
        return

    # Mode Add Novel Langsung via CLI Flag
    if args.add_novel:
        parser_scan = NovelParser()
        asset_d = f"/home/priz/Documents/list_novel/{novel_slug}_assets"
        raw_ch = parser_scan.load_from_txt_dir(input_path) if source_type == "txt_dir" else parser_scan.load_from_epub(input_path, asset_dir=asset_d)
        novel_record = {
            "slug": novel_slug,
            "title": novel_title,
            "author": args.author,
            "source_path": input_path,
            "source_type": source_type,
            "source_lang": src_lang,
            "target_lang": tgt_lang,
            "output_dir": out_dir,
            "cover_path": cover_file,
            "total_raw_chapters": len(raw_ch),
            "total_raw_paragraphs": sum(len(c.get("paragraphs", [])) for c in raw_ch)
        }
        NovelCache(novel_slug, db_path=db_path).save_novel_metadata(novel_record)
        print(f"\033[92m[SUKSES] Novel '{novel_title}' ({novel_slug}) berhasil didaftarkan ke database via CLI!\033[0m")
        print(f"Total bab bersih terdeteksi: {len(raw_ch)} Bab.")
        return

    # Masuk ke menu interaktif jika diminta
    if args.menu:
        novel_info = {
            "slug": novel_slug,
            "title": novel_title,
            "author": args.author,
            "source_path": input_path,
            "source_type": source_type,
            "source_lang": src_lang,
            "target_lang": tgt_lang,
            "output_dir": out_dir,
            "cover_path": cover_file
        }
        interactive_novel_menu(novel_info, env, db_path)
        return

    # Siapkan Objek
    final_author = args.author if args.author != "Unknown" else (novel_meta.get("author") or "랑향")
    novel_info = {
        "slug": novel_slug,
        "title": novel_title,
        "author": final_author,
        "source_path": input_path,
        "source_type": source_type,
        "source_lang": src_lang,
        "target_lang": tgt_lang,
        "output_dir": out_dir,
        "cover_path": cover_file
    }
    raw_chapters, cache, engine, novel_parser, builder, out_dir = load_novel_objects(novel_info, env, db_path)

    # Simpan/update metadata di database
    cache.save_novel_metadata({
        **novel_info,
        "total_raw_chapters": len(raw_chapters),
        "total_raw_paragraphs": sum(len(c.get("paragraphs", [])) for c in raw_chapters)
    })

    # Mode Status Langsung
    if args.status:
        print_status_table(raw_chapters, cache, novel_title, src_lang, tgt_lang)
        return

    # Mode Audit Langsung
    if args.audit:
        run_quality_audit(raw_chapters, cache, novel_title, tgt_lang)
        return

    # Mode View Langsung
    if args.view:
        view_chapter(raw_chapters, cache, args.view)
        return

    # Mode Build-Only Langsung
    if args.build_only:
        all_cached = cache.get_all_chapters()
        compiled = [c for c in all_cached if c.get("paragraphs")]
        if not compiled:
            for ch in raw_chapters:
                c = cache.get_chapter(ch["id"])
                if c and c.get("paragraphs"):
                    compiled.append(c)
        if compiled:
            exported, out_epub, out_txt, mirror_epub = export_ebook_files(
                compiled, builder, out_dir, novel_slug, args.format
            )
            for exp in exported:
                log(f"Tersimpan: {exp}")
        else:
            print("\n[INFO] Belum ada bab yang tersimpan di cache untuk dirakit.")
        return

    # Mode Eksekusi Translasi Flag Langsung
    log(f"=== Menjalankan Pipeline: {novel_title} ({novel_slug}) [{src_lang} -> {tgt_lang}] ===")
    log(f"Input: {input_path}")
    log(f"Output: {out_dir}")
    log(f"Format Ekspor: {args.format.upper()}")

    selected_indices = parse_chapter_selection(args.chapters, len(raw_chapters))
    target_chapters = [ch for idx, ch in enumerate(raw_chapters, 1) if idx in selected_indices]

    if args.limit > 0:
        target_chapters = target_chapters[:args.limit]

    log(f"Target bab yang diproses: {len(target_chapters)} bab.")
    execute_translation_job(
        target_chapters, raw_chapters, novel_parser, engine, cache, builder,
        out_dir, novel_slug, workers, export_format=args.format, force=args.force
    )

if __name__ == "__main__":
    main()
