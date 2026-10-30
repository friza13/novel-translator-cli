#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
translate.py
Pipeline Translasi Novel Master Multibahasa (Full CLI Engine):
- 3-Tier Model Fallback: Tier 1 (Gemini) -> Tier 2 (Cloudflare Llama) -> Tier 3 (DeepSeek/Qwen).
- Circuit Breaker: Jika Tier 3 juga gagal (limit/error/refusal), proses langsung DIHENTIKAN otomatis,
  melaporkan diagnosis kendala per model, dan merakit sisa bab yang sudah berhasil (parsial).
- Language-Agnostic: Bebas menerjemahkan dari bahasa apa pun ke bahasa apa pun.
- Strict Semantic Fidelity: Mempertahankan 100% makna inti, emosi, dan konteks asli tanpa distorsi sinonim.
- Status & List: Melihat status terjemahan bab per bab (--status).
- Seleksi Bab: Memproses hanya bab tertentu (--chapters 5,10-15).
- Audit Kualitas: Otomatis mendeteksi refusal AI, kebocoran teks asing, entitas HTML, & terjemahan kaku (--audit).
- Inspeksi Cepat: Melihat isi terjemahan bab langsung di terminal (--view 5).
- SQLite Cache Inline: Setiap bab tersimpan otomatis di cache.db folder novel masing-masing.
"""

import os
import sys
import re
import argparse
import time
import yaml
from typing import List, Dict, Any, Set
from concurrent.futures import ThreadPoolExecutor, as_completed

from core import NovelCache, TranslationEngine, AllModelsFailedException, NovelParser, EbookBuilder

REFUSAL_TERMS = [
    "tidak dapat menerjemahkan", "konten seksual", "kebijakan keamanan",
    "kebijakan keselamatan", "memuat deskripsi aktivitas seksual", "seksual eksplisit",
    "pornografi", "materi dewasa", "i cannot translate", "as an ai", "i apologize",
    "cannot fulfill", "safety constraints"
]
BAD_CALQUES = ["dua detik", "menekukkan tangan", "seperti ini terkena", "berkedip-kedip cepat"]

def load_yaml_config(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)

def log(msg: str):
    ts = time.strftime("[%Y-%m-%d %H:%M:%S]")
    print(f"{ts} {msg}", flush=True)

def parse_chapter_selection(selection_str: str, max_count: int) -> Set[int]:
    """Mengurai string seleksi bab seperti '1,3,5-8,20' menjadi set indeks bab (1-indexed)."""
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
    """Menampilkan tabel status per bab mirip antarmuka Calibre tapi full CLI."""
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
        # 1. Cek refusal
        for r in REFUSAL_TERMS:
            if r in full_text:
                ch_issues.append(f"AI Refusal ('{r}')")
                break

        # 2. Cek karakter asing jika targetnya bahasa latin
        if check_latin_target:
            if re.search(r'[\u4e00-\u9fff]', full_text):
                ch_issues.append("Karakter Hanzi")
            if re.search(r'[\uac00-\ud7a3]', full_text):
                ch_issues.append("Karakter Hangul")

        # 3. Cek kebocoran HTML
        if any(h in full_text for h in ["&#160;", "&nbsp;", "&amp;#160;"]):
            ch_issues.append("Entitas HTML bocor")

        # 4. Cek terjemahan harfiah kaku (jika target Indonesian)
        if "indo" in tgt_lower or tgt_lower == "id":
            for b in BAD_CALQUES:
                if b in full_text:
                    ch_issues.append(f"Terjemahan kaku ('{b}')")

        # 5. Cek rasio paragraf abnormal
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
        print(f"\nTip perbaikan: python translate.py --novel <novel> --chapters {','.join(str(x[0]) for x in issues_found)} --force\n")
    print(f"{'='*85}\n")

def view_chapter(raw_chapters: List[Dict[str, Any]], cache: NovelCache, target_idx: int):
    """Menampilkan isi lengkap bab terjemahan di terminal untuk ricek manual."""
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
        # translate_chunk akan melempar AllModelsFailedException jika seluruh 3 model gagal
        out = engine.translate_chunk(chunk, chapter_id=ch_id, chunk_idx=c_idx)
        if not out:
            failed = True
            break
        lines = parser.sanitize_translated_lines(out)
        translated_paras.extend(lines)
        time.sleep(0.2)

    min_expected = max(10, int(len(paras) * 0.40))
    if failed or len(translated_paras) < min_expected:
        log(f"[WARN]  Bab {ch_id} gagal atau terpotong ({len(translated_paras)}/{len(paras)} paragraf). Tidak disimpan ke cache.")
        return ch_id, raw_title, [], False

    id_title = raw_title
    if raw_title and not ch_data.get("is_notice"):
        try:
            t_out = engine.translate_chunk([raw_title], chapter_id=ch_id, chunk_idx=0)
            if t_out:
                t_clean = parser.sanitize_translated_lines(t_out)
                if t_clean:
                    id_title = t_clean[0].replace('"', '').replace('“', '').replace('”', '').strip()
        except Exception:
            pass

    cache.set_chapter(ch_id, id_title, raw_title, translated_paras)
    log(f"[DONE]  Bab {ch_id} -> '{id_title}' ({len(translated_paras)} paragraf disimpan)")
    return ch_id, id_title, translated_paras, False

def main():
    parser = argparse.ArgumentParser(description="Pipeline Translasi Novel Master Multibahasa CLI")
    parser.add_argument("--config", "-c", type=str, help="Path berkas konfigurasi YAML novel")
    parser.add_argument("--novel", "-n", type=str, help="Nama slug novel (configs/<slug>.yaml)")
    parser.add_argument("--source-lang", "-sl", type=str, help="Override bahasa sumber (misal: Korean, Japanese, English)")
    parser.add_argument("--target-lang", "-tl", type=str, help="Override bahasa target (misal: Indonesian, English, French)")
    parser.add_argument("--status", "-s", action="store_true", help="Tampilkan tabel status bab per bab")
    parser.add_argument("--audit", action="store_true", help="Audit linguistik & kualitas hasil terjemahan di cache")
    parser.add_argument("--view", "-v", type=int, help="Tampilkan isi terjemahan bab tertentu di terminal (1-indexed)")
    parser.add_argument("--chapters", "-ch", type=str, help="Pilih bab tertentu untuk diterjemahkan (contoh: '1,5,10-15')")
    parser.add_argument("--build-only", action="store_true", help="Hanya merakit EPUB/TXT dari cache tanpa memanggil AI")
    parser.add_argument("--workers", "-w", type=int, default=4, help="Jumlah thread paralel (default: 4)")
    parser.add_argument("--force", action="store_true", help="Paksa terjemahkan ulang bab yang sudah ada di cache")
    parser.add_argument("--limit", type=int, default=0, help="Batasi jumlah bab yang diproses")

    args = parser.parse_args()

    config_path = args.config
    if not config_path and args.novel:
        config_path = os.path.join(os.path.dirname(__file__), "configs", f"{args.novel}.yaml")

    if not config_path or not os.path.exists(config_path):
        print(f"Error: Konfigurasi novel tidak ditemukan: {config_path}")
        print("Gunakan: python translate.py --novel <nama_novel> [--status | --audit | --chapters ...]")
        sys.exit(1)

    cfg = load_yaml_config(config_path)
    
    # Dukungan override bahasa via CLI
    if args.source_lang:
        cfg["source_lang"] = args.source_lang
    if args.target_lang:
        cfg["target_lang"] = args.target_lang

    novel_slug = cfg.get("slug", "novel")
    novel_title = cfg.get("title", novel_slug)
    src_lang = cfg.get("source_lang", "Korean")
    tgt_lang = cfg.get("target_lang", "Indonesian")

    db_path = cfg.get("cache_db", f"/home/priz/Documents/list_novel/{novel_slug}/cache.db")
    cache = NovelCache(db_path)
    engine = TranslationEngine(cfg)
    novel_parser = NovelParser(chunk_size=cfg.get("chunk_size", 35))
    builder = EbookBuilder(cfg)

    # Muat naskah sumber
    source_type = cfg.get("source_type", "epub")
    source_path = cfg.get("source_path", "")
    if source_type == "epub":
        raw_chapters = novel_parser.load_from_epub(source_path)
    elif source_type == "txt_dir":
        raw_chapters = novel_parser.load_from_txt_dir(source_path, cfg.get("chapter_titles"))
    else:
        raise ValueError(f"Tipe sumber tidak dikenal: {source_type}")

    # Mode 1: Status Table
    if args.status:
        print_status_table(raw_chapters, cache, novel_title, src_lang, tgt_lang)
        return

    # Mode 2: Audit Linguistik
    if args.audit:
        run_quality_audit(raw_chapters, cache, novel_title, tgt_lang)
        return

    # Mode 3: View Chapter
    if args.view:
        view_chapter(raw_chapters, cache, args.view)
        return

    # Mode 4: Eksekusi Translasi
    log(f"=== Menjalankan Pipeline: {novel_title} [{src_lang} -> {tgt_lang}] ===")
    selected_indices = parse_chapter_selection(args.chapters, len(raw_chapters))
    target_chapters = [ch for idx, ch in enumerate(raw_chapters, 1) if idx in selected_indices]

    if args.limit > 0:
        target_chapters = target_chapters[:args.limit]

    log(f"Target bab yang diproses: {len(target_chapters)} bab.")

    circuit_broken = False
    circuit_error = None

    if not args.build_only:
        log(f"Menerjemahkan dengan {args.workers} worker paralel...")
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            future_to_ch = {
                executor.submit(process_single_chapter, ch, novel_parser, engine, cache, args.force): ch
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
                    # Batalkan semua task yang belum mulai
                    for fut in future_to_ch:
                        fut.cancel()
                    break
                except Exception as e:
                    log(f"[ERROR] Exception worker pada bab {ch_info['id']}: {e}")

    # Kumpulkan seluruh bab dari cache untuk merakit EPUB (meskipun parsial)
    compiled_chapters = []
    for ch in raw_chapters:
        cached = cache.get_chapter(ch["id"])
        if cached and cached.get("paragraphs"):
            compiled_chapters.append(cached)

    # Tangani kondisi jika terjadi Circuit Breaker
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

    log(f"Bab lengkap di database: {len(compiled_chapters)} / {len(raw_chapters)}")
    if compiled_chapters:
        out_epub = cfg.get("out_epub", f"/home/priz/Documents/list_novel/{novel_slug}/indo/{novel_slug}_ID.epub")
        out_txt = cfg.get("out_txt", f"/home/priz/Documents/list_novel/{novel_slug}/indo/{novel_slug}_ID.txt")
        builder.build_epub(compiled_chapters, out_epub)
        builder.build_txt(compiled_chapters, out_txt)
        mirror_epub = f"/home/priz/{os.path.basename(out_epub)}"
        try:
            import shutil
            shutil.copyfile(out_epub, mirror_epub)
            log(f"Mirror salinan cepat dibuat di: {mirror_epub}")
        except Exception:
            pass
        log(f"EPUB & TXT tersimpan (Status: {'Parsial' if circuit_broken else 'Lengkap'}): {out_epub}")

if __name__ == "__main__":
    main()
