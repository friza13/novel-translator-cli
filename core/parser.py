# -*- coding: utf-8 -*-
"""
core/parser.py
Modul Parser & Sanitizer Naskah Novel:
- Membaca sumber input: Berkas .epub, folder berkas .txt, atau berkas .txt tunggal.
- Preservasi Tanda Baca Khusus: Menjaga 100% tanda baca novel seperti <telepati>, 〈...〉, 《...》,
  em-dash (-- / —), tanda roh/sistem, tilde (~), dll.
- Membersihkan sampah scraper: Menghapus karakter siluman zero-width dan watermark angka acak.
- Anti-Clumping & Anti-Splitting Cerdas: Menjaga keutuhan percakapan panjang dan menjahit
  kembali kutipan/dialog yang terpotong agar tidak menghasilkan spasi/baris kosong buatan.
"""

import os
import re
import html
import zipfile
import xml.etree.ElementTree as ET
from typing import List, Dict, Any, Optional

# Tag HTML untuk ruby / furigana khas Light Novel Jepang (hapus anotasi pengucapan <rt> dan <rp>)
RUBY_ANNOTATION_RE = re.compile(r'<(?:rt|rp)\b[^>]*>.*?</(?:rt|rp)>', re.IGNORECASE | re.DOTALL)

# Regex tag HTML standar (hanya menghapus tag DOM nyata, BUKAN tanda kurung siku <telepati>)
KNOWN_HTML_TAGS_RE = re.compile(
    r'</?(?:p|div|span|em|strong|b|i|br|a|font|small|sub|sup|label|h[1-6]|ul|li|ol|body|html|head|table|tr|td|th|ruby|rb)\b[^>]*>',
    re.IGNORECASE
)

# Karakter siluman zero-width buatan scraper
ZERO_WIDTH_RE = re.compile(r'[\u200b-\u200f\u202a-\u202e\u2060\ufeff]')

# Watermark scraper berupa deretan angka acak berdiri sendiri di satu baris (misal 18294729104)
SCRAPER_DIGITS_RE = re.compile(r'^\d{6,25}$')

class NovelParser:
    def __init__(self, chunk_size: int = 35):
        self.chunk_size = chunk_size

    @staticmethod
    def clean_raw_paragraph(p_text: str, is_html: bool = True) -> str:
        """
        Membersihkan satu baris paragraf mentah tanpa merusak tanda baca khusus
        seperti <telepati/roh>, em-dash (-- / —), tilde (~), tanda kurung sistem, dll.
        """
        if not p_text:
            return ""

        # 0. Preservasi Tag Ilustrasi / Gambar
        img_m = re.search(r'<(?:img|image)[^>]*(?:src|href)=["\']([^"\']+)["\'][^>]*>', p_text, re.IGNORECASE)
        if img_m:
            src = img_m.group(1).split("?")[0].split("#")[0]
            filename = os.path.basename(src)
            if filename:
                return f"[ILUSTRASI: {filename}]"

        if p_text.startswith("[ILUSTRASI:") or p_text.startswith("[ILLUSTRATION:"):
            return p_text.strip()

        # 1. Hapus karakter siluman zero-width scraper
        clean = ZERO_WIDTH_RE.sub('', p_text)

        # 2. Jika sumber berasal dari HTML/EPUB, bersihkan anotasi furigana ruby dan tag HTML standar
        # (JANGAN menggunakan regex <[^>]+> buta karena akan menghapus teks <telepati>)
        if is_html:
            clean = RUBY_ANNOTATION_RE.sub('', clean)
            clean = KNOWN_HTML_TAGS_RE.sub('', clean)

        # 3. Sanitasi entitas spasi kosong HTML
        clean = clean.replace('\u00a0', ' ').replace('&#160;', '').replace('&nbsp;', '').replace('&amp;#160;', '')

        # 4. Decode entitas HTML lainnya (&lt; -> <, &gt; -> >, &quot; -> ", dll.)
        clean = html.unescape(clean).strip()

        # 5. Filter sampah scraper berupa deretan angka acak tanpa makna
        if SCRAPER_DIGITS_RE.match(clean):
            return ""

        # 6. Normalisasi spasi berlebih di dalam kalimat
        clean = re.sub(r'[ \t]+', ' ', clean)
        return clean

    @staticmethod
    def is_ai_preamble(text: str) -> bool:
        """Mendeteksi kalimat pembuka/basa-basi/bocoran prompt dari AI (misal: 'teks fiksi tersebut ke dalam bahasa Indonesia...')."""
        t = text.strip()
        if not t or len(t) > 200:
            return False
        patterns = [
            r'(?i)^(?:(?:berikut\s+(?:adalah\s+)?(?:hasil\s+)?|dari\s+)?teks\s+(?:(?:novel|fiksi|cerita)\s+)*tersebut\s+ke\s+dalam\s+bahasa\s+indonesia.*?:?)$',
            r'(?i)^(?:berikut\s+(?:adalah\s+)?(?:hasil\s+)?terjemahan(?:nya)?(?:\s+ke\s+dalam\s+bahasa\s+indonesia)?.*?:?)$',
            r'(?i)^(?:tentu,?\s+(?:berikut|ini)\s+terjemahan(?:nya)?.*?:?)$',
            r'(?i)^(?:ini\s+(?:adalah\s+)?terjemahan(?:nya)?\s+ke\s+dalam\s+bahasa\s+indonesia.*?:?)$',
            r'(?i)^[-*•]?\s*(?:semua\s+tanda\s+baca\s+dan\s+)?struktur\s+paragraf(?:\s+dan\s+dialog)?\s+(?:dipertahankan|tidak\s+dipotong).*?$',
            r'(?i)^(?:berikut\s+adalah\s+teks\s+(?:(?:novel|fiksi|cerita)\s+)*yang\s+diterjemahkan.*?:?)$',
            r'(?i)^(?:berikut\s+terjemahan(?:\s+bab\s+ini)?.*?:?)$',
            r'(?i)^(?:teks\s+(?:(?:novel|fiksi|cerita)\s+)*(?:di\s+atas|tersebut)\s+telah\s+diterjemahkan.*?:?)$'
        ]
        return any(re.search(p, t) for p in patterns)

    @staticmethod
    def sanitize_translated_lines(translated_text: str) -> List[str]:
        """
        Membersihkan output terjemahan AI tanpa memotong percakapan panjang di tengah jalan.
        Menghilangkan jarak spasi atau pemotongan liar di antara tanda kutip dan jeda elipsis.
        """
        raw_lines = [l.strip() for l in translated_text.splitlines() if l.strip()]
        cleaned = []
        for l in raw_lines:
            # Hapus markdown codeblocks dan basa-basi AI / bocoran prompt
            if l.startswith("```") or NovelParser.is_ai_preamble(l):
                continue
            l = re.sub(r'^(?:\\n\s*)+', '', l).strip()
            l = l.replace(r'\n', ' ').strip()
            # Hapus karakter zero-width jika AI memantulkannya kembali
            l = ZERO_WIDTH_RE.sub('', l)
            l = re.sub(r'[ \t]+', ' ', l)
            if l and not NovelParser.is_ai_preamble(l):
                cleaned.append(l)

        # Stitching Cerdas: Satukan kembali tuturan percakapan yang terbelah ke baris baru
        stitched = []
        for line in cleaned:
            # Jangan pernah sambungkan baris ilustrasi
            if line.startswith("[ILUSTRASI:") or line.startswith("[ILLUSTRATION:"):
                stitched.append(line)
                continue

            if not stitched or stitched[-1].startswith("[ILUSTRASI:") or stitched[-1].startswith("[ILLUSTRATION:"):
                stitched.append(line)
                continue

            prev = stitched[-1]
            prev_r = prev.rstrip()

            # 1. Cek apakah tanda kutip buka di baris sebelumnya belum ditutup
            open_curly = prev.count('“') - prev.count('”')
            # Abaikan stray '"' jika baris sudah ditutup kutip lengkung ('”')
            open_straight = (prev.count('"') % 2 != 0) and not prev_r.endswith(('”', '’'))

            # 2. Cek apakah baris sebelumnya berlanjut (menggantung pada elipsis / koma / strip em)
            ends_with_hanging = (
                prev_r.endswith(',') or
                prev_r.endswith('—') or
                prev_r.endswith('--') or
                prev_r.endswith('-') or
                prev_r.endswith('...') or
                prev_r.endswith('…')
            ) and not (prev_r.endswith('.”') or prev_r.endswith('!"') or prev_r.endswith('?"') or
                       prev_r.endswith('.”') or prev_r.endswith('!”') or prev_r.endswith('?”') or
                       prev_r.endswith('."') or prev_r.endswith(')"') or prev_r.endswith('>'))

            # Pengaman anti-clumping: jangan sambungkan jika paragraf sudah panjang atau baris baru memulai dialog baru
            starts_new_quote = line[0] in ('“', '"', '‘', '—')
            prev_ends_sentence = prev_r.endswith(('.', '!', '?', '…', '”', '"', '’'))
            prevent_clump = len(prev) >= 350 or (starts_new_quote and prev_ends_sentence)

            # Jika kutipan masih terbuka, sambungkan langsung ke baris sebelumnya
            if not prevent_clump and (open_curly > 0 or open_straight):
                stitched[-1] = f"{prev} {line}"
            # Jika baris sebelumnya menggantung dan baris baru diawali huruf kecil atau elipsis lanjutan
            elif not prevent_clump and ends_with_hanging and (line[0].islower() or line.startswith('…') or line.startswith('...')):
                stitched[-1] = f"{prev} {line}"
            else:
                stitched.append(line)

        return stitched

    def chunk_paragraphs(self, paragraphs: List[str]) -> List[List[str]]:
        """Memecah kumpulan paragraf menjadi chunk berukuran adaptif."""
        return [paragraphs[i:i + self.chunk_size] for i in range(0, len(paragraphs), self.chunk_size)]

    @classmethod
    def load_from_epub(cls, epub_path: str, asset_dir: Optional[str] = None) -> List[Dict[str, Any]]:
        """Mengekstrak bab-bab dan seluruh berkas ilustrasi dari berkas EPUB mentah."""
        chapters = []
        with zipfile.ZipFile(epub_path, 'r') as z:
            # 1. Ekstrak seluruh gambar/ilustrasi ke asset_dir jika diberikan
            if asset_dir:
                os.makedirs(asset_dir, exist_ok=True)
                for name in z.namelist():
                    lower = name.lower()
                    if any(lower.endswith(ext) for ext in ['.jpg', '.jpeg', '.png', '.webp', '.gif', '.svg']):
                        base_fn = os.path.basename(name)
                        if base_fn:
                            target_path = os.path.join(asset_dir, base_fn)
                            if not os.path.exists(target_path):
                                with open(target_path, 'wb') as img_fp:
                                    img_fp.write(z.read(name))
                            # Simpan salinan cover.jpg langsung ke root direktori novel dan asset_dir
                            if 'cover' in lower and lower.endswith(('.jpg', '.jpeg', '.png', '.webp')):
                                novel_root = os.path.dirname(os.path.abspath(asset_dir))
                                c_root = os.path.join(novel_root, f"cover{os.path.splitext(base_fn)[1]}")
                                if not os.path.exists(c_root):
                                    with open(c_root, 'wb') as c_fp:
                                        c_fp.write(z.read(name))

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

            # Coba ekstrak judul dari toc.ncx jika ada
            ncx_titles = {}
            for name in z.namelist():
                if name.endswith('toc.ncx'):
                    try:
                        ncx_raw = z.read(name).decode('utf-8', errors='ignore')
                        points = re.findall(r'<navPoint[^>]*>.*?<text>(.*?)</text>.*?<content src="([^"]+)"', ncx_raw, re.DOTALL)
                        for t_text, src_path in points:
                            base_src = os.path.basename(src_path.split('#')[0])
                            ncx_titles[base_src] = html.unescape(t_text).strip()
                    except Exception:
                        pass
                    break

            frontmatter_imgs = []

            for s_href in spine:
                if not s_href:
                    continue
                rel_path = os.path.join(opf_dir, s_href) if opf_dir else s_href
                if rel_path not in z.namelist():
                    continue
                raw_html = z.read(rel_path).decode('utf-8', errors='ignore')
                
                title_m = re.search(r"<h[1-2][^>]*>(.*?)</h[1-2]>", raw_html, re.DOTALL | re.IGNORECASE)
                raw_title = cls.clean_raw_paragraph(title_m.group(1), is_html=True) if title_m else ""
                
                base_fname = os.path.basename(s_href)
                if not raw_title and base_fname in ncx_titles:
                    raw_title = ncx_titles[base_fname]

                # Ekstrak paragraf dan tag gambar/ilustrasi secara berurutan
                elem_matches = re.findall(
                    r'(?:<p[^>]*>.*?</p>|<(?:img|image)\b[^>]*>|<div[^>]*>\s*<(?:img|image)\b[^>]*>\s*</div>)',
                    raw_html, re.DOTALL | re.IGNORECASE
                )
                paras = []
                for el in elem_matches:
                    c = cls.clean_raw_paragraph(el, is_html=True)
                    if c:
                        paras.append(c)

                # Filter Pintar untuk Light Novel Resmi:
                text_paras = [p for p in paras if not p.startswith('[ILUSTRASI:')]
                fname_lower = base_fname.lower()
                clean_text = re.sub(r'<[^>]+>', ' ', raw_html).strip()
                
                # Ekstrak gambar di halaman ini jika ada
                page_imgs = re.findall(r'<image[^>]+xlink:href=\"[^\"]*/([^\"]+)\"', raw_html) or re.findall(r'<img[^>]+src=\"[^\"]*/([^\"]+)\"', raw_html) or re.findall(r'<img[^>]+src=\"([^\"]+)\"', raw_html)

                # 1. Himpun ilustrasi pembuka berwarna (front-matter pin-up / art gallery) sebelum bab cerita pertama
                if len(chapters) == 0 and page_imgs and len(clean_text) < 150:
                    if not any(k in fname_lower for k in ['caution', 'colophon', 'bookwalker', 'allcover', 'cover']):
                        for im in page_imgs:
                            if not any(k in im.lower() for k in ['caution', 'colophon', 'bookwalker', 'allcover', 'cover']):
                                if im not in frontmatter_imgs:
                                    frontmatter_imgs.append(im)
                    continue

                # 2. Lewati halaman gambar murni yang berdiri sendiri tanpa teks jika bukan frontmatter
                if not text_paras:
                    continue

                # 3. Lewati halaman sistem penerbit (caution, colophon, iklan, toc duplikat)
                if any(k in fname_lower for k in ['caution', 'colophon', 'bookwalker', 'allcover', 'titlepage', 'toc']):
                    continue
                if any(k in raw_title for k in ['奥付', '注意', '目次', 'サムネイル']):
                    continue
                if '本電子書籍を示すサムネイル' in clean_text or 'ご利用上の注意' in clean_text:
                    continue

                # 4. Normalisasi judul bab kosong
                if not raw_title:
                    raw_title = text_paras[0][:40].strip() if text_paras else base_fname

                chapters.append({
                    "id": base_fname,
                    "raw_title": raw_title,
                    "paragraphs": paras,
                    "is_notice": "notice" in s_href.lower()
                })

            # Sisipkan Galeri Ilustrasi Berwarna resmi di urutan pertama naskah
            if frontmatter_imgs:
                chapters.insert(0, {
                    "id": "gallery_color_illustrations",
                    "raw_title": "Galeri Ilustrasi Berwarna",
                    "paragraphs": ["Koleksi ilustrasi pembuka berwarna resmi untuk volume ini."] + [f"[ILUSTRASI: {img}]" for img in frontmatter_imgs],
                    "is_notice": False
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
            
            clean_paras = [cls.clean_raw_paragraph(l, is_html=False) for l in lines]
            clean_paras = [p for p in clean_paras if p]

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
