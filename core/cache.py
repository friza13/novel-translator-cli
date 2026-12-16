# -*- coding: utf-8 -*-
"""
core/cache.py
Modul Manajemen Database SQLite Terpadu (Single SQLite Database):
Menyimpan seluruh data dan status novel serta riwayat terjemahan bab di dalam satu berkas:
data/novels_cache.db.

Tabel:
1. 'novels'   : Metadata novel, sumber input, lokasi output, bahasa, dan statistik.
2. 'chapters' : Teks hasil translasi bab per bab (PRIMARY KEY: novel_slug, filename).
"""

import json
import sqlite3
import os
from typing import Optional, List, Dict, Any, Tuple

DEFAULT_DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "novels_cache.db")

class NovelCache:
    def __init__(self, novel_slug: str = "", db_path: str = DEFAULT_DB_PATH):
        self.novel_slug = novel_slug
        self.db_path = os.path.abspath(db_path)
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._init_db()

    def _connect(self):
        conn = sqlite3.connect(self.db_path, timeout=60.0)
        conn.execute("PRAGMA busy_timeout=60000;")
        return conn

    def _init_db(self):
        with self._connect() as conn:
            cur = conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL;")
            # 1. Tabel Chapters
            cur.execute("""
                CREATE TABLE IF NOT EXISTS chapters (
                    novel_slug TEXT,
                    filename TEXT,
                    title TEXT,
                    raw_title TEXT,
                    paragraphs TEXT,
                    paragraph_count INTEGER,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (novel_slug, filename)
                )
            """)
            # 2. Tabel Novels (Metadata Library)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS novels (
                    slug TEXT PRIMARY KEY,
                    title TEXT,
                    author TEXT,
                    source_path TEXT,
                    source_type TEXT,
                    source_lang TEXT,
                    target_lang TEXT,
                    output_dir TEXT,
                    cover_path TEXT,
                    total_raw_chapters INTEGER DEFAULT 0,
                    total_raw_paragraphs INTEGER DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            # 3. Tabel Glossaries (Konsistensi Istilah Ringkas Per-Novel)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS glossaries (
                    novel_slug TEXT,
                    source_term TEXT,
                    target_term TEXT,
                    aliases TEXT DEFAULT '[]',
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (novel_slug, source_term)
                )
            """)
            conn.commit()

    # =========================================================================
    # CHAPTER TRANSLATION METHODS
    # =========================================================================
    def get_chapter(self, filename: str) -> Optional[Dict[str, Any]]:
        """Mengambil bab dari database SQLite berdasarkan novel_slug dan filename."""
        with self._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT title, raw_title, paragraphs, paragraph_count FROM chapters WHERE novel_slug = ? AND filename = ?",
                (self.novel_slug, filename)
            )
            row = cur.fetchone()
            if not row:
                return None
            title, raw_title, paras_raw, p_count = row
            try:
                paras = json.loads(paras_raw)
            except Exception:
                paras = []
            return {
                "filename": filename,
                "title": title,
                "raw_title": raw_title,
                "paragraphs": paras,
                "paragraph_count": p_count
            }

    def set_chapter(self, filename: str, title: str, raw_title: str, paragraphs: List[str]):
        """Menyimpan atau memperbarui bab ke database SQLite terpadu."""
        paras_json = json.dumps(paragraphs, ensure_ascii=False)
        with self._connect() as conn:
            cur = conn.cursor()
            cur.execute("""
                INSERT OR REPLACE INTO chapters (novel_slug, filename, title, raw_title, paragraphs, paragraph_count, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            """, (self.novel_slug, filename, title, raw_title, paras_json, len(paragraphs)))
            conn.commit()

    def get_all_chapters(self) -> List[Dict[str, Any]]:
        """Mengambil seluruh bab yang tersimpan untuk novel_slug aktif."""
        with self._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT filename, title, raw_title, paragraphs, paragraph_count FROM chapters WHERE novel_slug = ? ORDER BY filename",
                (self.novel_slug,)
            )
            rows = cur.fetchall()
            results = []
            for r in rows:
                try:
                    paras = json.loads(r[3])
                except Exception:
                    paras = []
                results.append({
                    "filename": r[0],
                    "title": r[1],
                    "raw_title": r[2],
                    "paragraphs": paras,
                    "paragraph_count": r[4]
                })
            return results

    def get_stats(self) -> Tuple[int, int]:
        """Mengembalikan total bab dan total paragraf novel aktif yang tersimpan."""
        with self._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT COUNT(*), COALESCE(SUM(paragraph_count), 0) FROM chapters WHERE novel_slug = ?",
                (self.novel_slug,)
            )
            res = cur.fetchone()
            return res if res else (0, 0)

    # =========================================================================
    # NOVEL METADATA & LIBRARY MANAGEMENT METHODS
    # =========================================================================
    def save_novel_metadata(self, data: Dict[str, Any]):
        """Mendaftarkan atau memperbarui metadata novel ke dalam database perpustakaan."""
        slug = data.get("slug", self.novel_slug)
        title = data.get("title", slug)
        author = data.get("author", "Unknown")
        source_path = data.get("source_path", "")
        source_type = data.get("source_type", "txt_dir")
        source_lang = data.get("source_lang", "Korean")
        target_lang = data.get("target_lang", "Indonesian")
        output_dir = data.get("output_dir", f"/home/priz/Documents/list_novel/{slug}/indo")
        cover_path = data.get("cover_path", "")
        total_raw_ch = data.get("total_raw_chapters", 0)
        total_raw_p = data.get("total_raw_paragraphs", 0)

        with self._connect() as conn:
            cur = conn.cursor()
            cur.execute("""
                INSERT INTO novels (
                    slug, title, author, source_path, source_type, source_lang,
                    target_lang, output_dir, cover_path, total_raw_chapters, total_raw_paragraphs, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(slug) DO UPDATE SET
                    title=excluded.title,
                    author=excluded.author,
                    source_path=excluded.source_path,
                    source_type=excluded.source_type,
                    source_lang=excluded.source_lang,
                    target_lang=excluded.target_lang,
                    output_dir=excluded.output_dir,
                    cover_path=excluded.cover_path,
                    total_raw_chapters=excluded.total_raw_chapters,
                    total_raw_paragraphs=excluded.total_raw_paragraphs,
                    updated_at=CURRENT_TIMESTAMP
            """, (
                slug, title, author, source_path, source_type, source_lang,
                target_lang, output_dir, cover_path, total_raw_ch, total_raw_p
            ))
            conn.commit()

    def get_novel_metadata(self, slug: str = "") -> Optional[Dict[str, Any]]:
        """Mengambil data novel tertentu dari database."""
        target_slug = slug if slug else self.novel_slug
        with self._connect() as conn:
            cur = conn.cursor()
            cur.execute("""
                SELECT slug, title, author, source_path, source_type, source_lang,
                       target_lang, output_dir, cover_path, total_raw_chapters, total_raw_paragraphs
                FROM novels WHERE slug = ?
            """, (target_slug,))
            row = cur.fetchone()
            if not row:
                return None
            return {
                "slug": row[0],
                "title": row[1],
                "author": row[2],
                "source_path": row[3],
                "source_type": row[4],
                "source_lang": row[5],
                "target_lang": row[6],
                "output_dir": row[7],
                "cover_path": row[8],
                "total_raw_chapters": row[9],
                "total_raw_paragraphs": row[10]
            }

    # =========================================================================
    # GLOSSARY MANAGEMENT METHODS (KONSISTENSI ISTILAH PER-NOVEL)
    # =========================================================================
    def get_glossary(self, slug: str = "") -> List[Dict[str, Any]]:
        """Mengambil daftar istilah glosarium untuk novel aktif."""
        target_slug = slug if slug else self.novel_slug
        if not target_slug:
            return []
        with self._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT source_term, target_term, aliases FROM glossaries "
                "WHERE novel_slug = ? ORDER BY updated_at ASC, source_term ASC",
                (target_slug,)
            )
            entries: List[Dict[str, Any]] = []
            for src, tgt, aliases_raw in cur.fetchall():
                try:
                    aliases = json.loads(aliases_raw) if aliases_raw else []
                    if not isinstance(aliases, list):
                        aliases = []
                except Exception:
                    aliases = []
                if src and tgt:
                    entries.append({
                        "source": src,
                        "target": tgt,
                        "aliases": [str(a).strip() for a in aliases if str(a).strip()],
                    })
            return entries

    def set_glossary_entry(self, source_term: str, target_term: str,
                           aliases: Optional[List[str]] = None, slug: str = "") -> None:
        """Menyimpan atau memperbarui satu entri glosarium per-novel."""
        target_slug = slug if slug else self.novel_slug
        src = (source_term or "").strip()
        tgt = (target_term or "").strip()
        if not target_slug or not src or not tgt:
            return
        clean_aliases = []
        for a in (aliases or []):
            a_s = str(a).strip()
            if a_s and a_s != tgt and a_s not in clean_aliases:
                clean_aliases.append(a_s)
        with self._connect() as conn:
            cur = conn.cursor()
            cur.execute("""
                INSERT OR REPLACE INTO glossaries (novel_slug, source_term, target_term, aliases, updated_at)
                VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
            """, (target_slug, src, tgt, json.dumps(clean_aliases, ensure_ascii=False)))
            conn.commit()

    def set_glossary(self, entries: List[Dict[str, Any]], merge: bool = True, slug: str = "") -> None:
        """Menyimpan sekumpulan entri glosarium untuk novel aktif."""
        target_slug = slug if slug else self.novel_slug
        if not target_slug:
            return
        if not merge:
            self.clear_glossary(slug=target_slug)
        for item in entries:
            if not isinstance(item, dict):
                continue
            src = str(item.get("source") or "").strip()
            tgt = str(item.get("target") or "").strip()
            aliases = item.get("aliases") or []
            if src and tgt:
                self.set_glossary_entry(src, tgt, aliases=aliases, slug=target_slug)

    def delete_glossary_entry(self, source_term: str, slug: str = "") -> bool:
        """Menghapus satu entri glosarium berdasarkan source_term."""
        target_slug = slug if slug else self.novel_slug
        if not target_slug or not source_term:
            return False
        with self._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "DELETE FROM glossaries WHERE novel_slug = ? AND source_term = ?",
                (target_slug, source_term.strip())
            )
            conn.commit()
            return cur.rowcount > 0

    def clear_glossary(self, slug: str = "") -> None:
        """Menghapus seluruh glosarium untuk novel aktif."""
        target_slug = slug if slug else self.novel_slug
        if not target_slug:
            return
        with self._connect() as conn:
            cur = conn.cursor()
            cur.execute("DELETE FROM glossaries WHERE novel_slug = ?", (target_slug,))
            conn.commit()

    @classmethod
    def list_all_novels(cls, db_path: str = DEFAULT_DB_PATH) -> List[Dict[str, Any]]:
        """Mengambil daftar seluruh novel yang terdaftar dan statistik progresnya."""
        if not os.path.exists(db_path):
            return []
        conn = sqlite3.connect(db_path, timeout=60.0)
        conn.execute("PRAGMA busy_timeout=60000;")
        with conn:
            cur = conn.cursor()
            cur.execute("""
                SELECT n.slug, n.title, n.author, n.source_path, n.source_type,
                       n.source_lang, n.target_lang, n.output_dir, n.total_raw_chapters,
                       COUNT(c.filename) AS done_chapters,
                       COALESCE(SUM(c.paragraph_count), 0) AS done_paragraphs
                FROM novels n
                LEFT JOIN chapters c ON n.slug = c.novel_slug
                GROUP BY n.slug
                ORDER BY n.updated_at DESC
            """)
            rows = cur.fetchall()
            novels = []
            for r in rows:
                novels.append({
                    "slug": r[0],
                    "title": r[1],
                    "author": r[2],
                    "source_path": r[3],
                    "source_type": r[4],
                    "source_lang": r[5],
                    "target_lang": r[6],
                    "output_dir": r[7],
                    "total_raw_chapters": r[8],
                    "done_chapters": r[9],
                    "done_paragraphs": r[10]
                })
            return novels
