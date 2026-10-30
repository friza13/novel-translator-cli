# -*- coding: utf-8 -*-
"""
core/parser.py
Modul Parser & Sanitizer Naskah Novel:
- Membaca sumber input: Berkas .epub, folder berkas .txt, atau berkas .txt tunggal.
- Membersihkan entitas HTML bocor (&#160;, &nbsp;), escape code, dan tag DOM.
- Anti-Clumping & Anti-Splitting Cerdas: Menjaga keutuhan percakapan panjang dan menjahit
  kembali kutipan/dialog yang terpotong agar tidak menghasilkan spasi/baris kosong buatan.
"""

import os
import re
import html
import zipfile
import xml.etree.ElementTree as ET
from typing import List, Dict, Any, Optional

class NovelParser:
    def __init__(self, chunk_size: int = 35):
        self.chunk_size = chunk_size

    @staticmethod
    def clean_raw_paragraph(p_text: str) -> str:
        """Membersihkan satu baris paragraf mentah."""
        clean = re.sub(r"<[^>]+>", "", p_text)
        clean = html.unescape(clean).strip()
        clean = clean.replace('\u00a0', ' ').replace('&#160;', '').replace('&nbsp;', '').strip()
        # Normalisasi spasi berlebih
        clean = re.sub(r'[ \t]+', ' ', clean)
        return clean

    @staticmethod
    def sanitize_translated_lines(translated_text: str) -> List[str]:
        """
        Membersihkan output terjemahan AI tanpa memotong percakapan panjang di tengah jalan.
        Menghilangkan jarak spasi atau pemotongan liar di antara tanda kutip dan jeda elipsis.
        """
        raw_lines = [l.strip() for l in translated_text.splitlines() if l.strip()]
        cleaned = []
        for l in raw_lines:
            # Hapus markdown codeblocks dan basa-basi AI
            if l.startswith("```") or l.lower().startswith("berikut") or l.lower().startswith("terjemahan:"):
                continue
            l = re.sub(r'^(?:\\n\s*)+', '', l).strip()
            l = l.replace(r'\n', ' ').strip()
            l = re.sub(r'[ \t]+', ' ', l)
            if l:
                cleaned.append(l)

        # Stitching Cerdas: Satukan kembali tuturan percakapan yang terbelah ke baris baru
        stitched = []
        for line in cleaned:
            if not stitched:
                stitched.append(line)
                continue

            prev = stitched[-1]

            # 1. Cek apakah tanda kutip buka di baris sebelumnya belum ditutup
            open_curly = prev.count('“') - prev.count('”')
            open_straight = prev.count('"') % 2 != 0

            # 2. Cek apakah baris sebelumnya berlanjut (menggantung pada elipsis / koma)
            ends_with_hanging = (
                prev.endswith(',') or 
                prev.endswith('—') or 
                prev.endswith('-') or
                prev.endswith('...') or
                prev.endswith('…')
            ) and not (prev.endswith('.”') or prev.endswith('!"') or prev.endswith('?"') or 
                       prev.endswith('.”') or prev.endswith('!”') or prev.endswith('?”') or
                       prev.endswith('."') or prev.endswith(')"'))

            # Jika kutipan masih terbuka, sambungkan langsung ke baris sebelumnya
            if open_curly > 0 or open_straight:
                stitched[-1] = f"{prev} {line}"
            # Jika baris sebelumnya menggantung dan baris baru diawali huruf kecil atau elipsis lanjutan
            elif ends_with_hanging and (line[0].islower() or line.startswith('…') or line.startswith('...')):
                stitched[-1] = f"{prev} {line}"
            else:
                stitched.append(line)

        return stitched

    def chunk_paragraphs(self, paragraphs: List[str]) -> List[List[str]]:
        """Memecah kumpulan paragraf menjadi chunk berukuran adaptif."""
        return [paragraphs[i:i + self.chunk_size] for i in range(0, len(paragraphs), self.chunk_size)]

    @classmethod
    def load_from_epub(cls, epub_path: str) -> List[Dict[str, Any]]:
        """Mengekstrak bab-bab dari berkas EPUB mentah."""
        chapters = []
        with zipfile.ZipFile(epub_path, 'r') as z:
            opf_name = None
            for name in z.namelist():
                if name.endswith('.opf'):
                    opf_name = name
                    break
            if not opf_name:
                raise ValueError("content.opf tidak ditemukan dalam berkas EPUB")

            opf_dir = os.path.dirname(opf_name)
            opf_content = z.read(opf_name).decode('utf-8', errors='ignore')
            root = ET.fromstring(opf_content)
            ns = {"opf": "http://www.idpf.org/2007/opf"}
            manifest = {item.get("id"): item.get("href") for item in root.findall(".//opf:item", ns)}
            spine = [manifest[itemref.get("idref")] for itemref in root.findall(".//opf:itemref", ns) if itemref.get("idref") in manifest]

            for s_href in spine:
                if not s_href:
                    continue
                rel_path = os.path.join(opf_dir, s_href) if opf_dir else s_href
                if rel_path not in z.namelist():
                    continue
                raw_html = z.read(rel_path).decode('utf-8', errors='ignore')
                
                title_m = re.search(r"<h[1-2][^>]*>(.*?)</h[1-2]>", raw_html, re.DOTALL | re.IGNORECASE)
                raw_title = cls.clean_raw_paragraph(title_m.group(1)) if title_m else ""
                
                p_matches = re.findall(r"<p[^>]*>(.*?)</p>", raw_html, re.DOTALL | re.IGNORECASE)
                paras = []
                for p in p_matches:
                    c = cls.clean_raw_paragraph(p)
                    if c:
                        paras.append(c)

                chapters.append({
                    "id": os.path.basename(s_href),
                    "raw_title": raw_title,
                    "paragraphs": paras,
                    "is_notice": "notice" in s_href.lower()
                })
        return chapters

    @classmethod
    def load_from_txt_dir(cls, dir_path: str, title_mapping: Optional[Dict[int, str]] = None) -> List[Dict[str, Any]]:
        """Mengekstrak bab-bab dari folder berisi berkas .txt per episode."""
        files = sorted([f for f in os.listdir(dir_path) if f.endswith('.txt')])
        chapters = []
        for idx, fname in enumerate(files, 1):
            fpath = os.path.join(dir_path, fname)
            with open(fpath, 'r', encoding='utf-8', errors='ignore') as fp:
                lines = [l.strip() for l in fp.readlines() if l.strip()]
            
            clean_paras = [cls.clean_raw_paragraph(l) for l in lines if cls.clean_raw_paragraph(l)]
            title = ""
            if title_mapping and idx in title_mapping:
                title = title_mapping[idx]
            elif clean_paras:
                title = f"Chapter {idx}"

            chapters.append({
                "id": fname,
                "chapter_num": idx,
                "raw_title": title,
                "paragraphs": clean_paras,
                "is_notice": False
            })
        return chapters
