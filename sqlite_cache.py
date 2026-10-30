# -*- coding: utf-8 -*-
"""
Modul Manajemen Cache SQLite untuk Pipeline Translasi Novel
Menyimpan hasil terjemahan bab per bab dalam berkas database SQLite tunggal (cache.db)
yang diletakkan secara inline di folder masing-masing novel.
"""

import json
import sqlite3
import os
from typing import Optional, List, Dict, Any, Tuple

class NovelCache:
    def __init__(self, db_path: str):
        self.db_path = db_path
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.cursor()
            cur.execute("""
                CREATE TABLE IF NOT EXISTS chapters (
                    filename TEXT PRIMARY KEY,
                    title TEXT,
                    raw_title TEXT,
                    paragraphs TEXT,
                    paragraph_count INTEGER,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            conn.commit()

    def get_chapter(self, filename: str) -> Optional[Dict[str, Any]]:
        """Mengambil bab dari cache SQLite."""
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT title, raw_title, paragraphs, paragraph_count FROM chapters WHERE filename = ?",
                (filename,)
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
        """Menyimpan atau memperbarui bab terjemahan ke SQLite."""
        paras_json = json.dumps(paragraphs, ensure_ascii=False)
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.cursor()
            cur.execute("""
                INSERT OR REPLACE INTO chapters (filename, title, raw_title, paragraphs, paragraph_count, updated_at)
                VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            """, (filename, title, raw_title, paras_json, len(paragraphs)))
            conn.commit()

    def get_stats(self) -> Tuple[int, int]:
        """Mengembalikan total bab dan total paragraf yang tersimpan."""
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*), COALESCE(SUM(paragraph_count), 0) FROM chapters")
            res = cur.fetchone()
            return res if res else (0, 0)
