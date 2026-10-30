# -*- coding: utf-8 -*-
"""
core/cache.py
Modul Manajemen Cache SQLite Tunggal Terpadu (Unified Database):
Menyimpan seluruh riwayat terjemahan semua novel dalam SATU berkas database
di dalam folder proyek: data/novels_cache.db.
Tiap novel dipisahkan secara aman melalui kolom novel_slug (PRIMARY KEY: novel_slug, filename).
"""

import json
import sqlite3
import os
from typing import Optional, List, Dict, Any, Tuple

DEFAULT_DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "novels_cache.db")

class NovelCache:
    def __init__(self, novel_slug: str, db_path: str = DEFAULT_DB_PATH):
        self.novel_slug = novel_slug
        self.db_path = os.path.abspath(db_path)
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.cursor()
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
            conn.commit()

    def get_chapter(self, filename: str) -> Optional[Dict[str, Any]]:
        """Mengambil bab dari database SQLite berdasarkan novel_slug dan filename."""
        with sqlite3.connect(self.db_path) as conn:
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
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.cursor()
            cur.execute("""
                INSERT OR REPLACE INTO chapters (novel_slug, filename, title, raw_title, paragraphs, paragraph_count, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            """, (self.novel_slug, filename, title, raw_title, paras_json, len(paragraphs)))
            conn.commit()

    def get_stats(self) -> Tuple[int, int]:
        """Mengembalikan total bab dan total paragraf novel ini yang tersimpan."""
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT COUNT(*), COALESCE(SUM(paragraph_count), 0) FROM chapters WHERE novel_slug = ?",
                (self.novel_slug,)
            )
            res = cur.fetchone()
            return res if res else (0, 0)
