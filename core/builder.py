# -*- coding: utf-8 -*-
"""
core/builder.py
Modul Penyusun E-Book Multibahasa (EPUB 3 & TXT):
- Merakit bab-bab terjemahan menjadi EPUB 3 berstandar resmi (Litera / Calibre / Apple Books).
- Sepenuhnya Language-Agnostic: Otomatis menyesuaikan metadata bahasa (dc:language, xml:lang, label TOC & Chapter).
- Mengintegrasikan cover image, tipografi modern, TOC ganda (nav.xhtml & toc.ncx).
- Menghasilkan berkas .txt kompilasi lengkap.
"""

import os
import re
import html
import shutil
import zipfile
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional

DEFAULT_CSS = """@charset "utf-8";
body {
    margin: 5% 8%;
    font-family: serif;
    line-height: 1.8;
    color: #222222;
    background-color: #fafafa;
}
h1, h2, h3 {
    font-family: sans-serif;
    font-weight: 700;
    line-height: 1.3;
    color: #111111;
    text-align: center;
}
h1.chapter-title {
    margin-top: 2em;
    margin-bottom: 0.2em;
    font-size: 1.5em;
    letter-spacing: 0.05em;
}
h2.chapter-subtitle {
    margin-top: 0;
    margin-bottom: 2em;
    font-size: 1.15em;
    color: #555555;
    font-weight: 500;
}
p {
    margin-top: 0.8em;
    margin-bottom: 0.8em;
    text-indent: 0;
    text-align: justify;
}
.title-page {
    text-align: center;
    margin-top: 15%;
}
.title-page h1 {
    font-size: 2.2em;
    margin-bottom: 0.3em;
}
.title-page .subtitle {
    font-size: 1.3em;
    color: #666;
    margin-bottom: 2em;
}
.title-page .meta {
    font-size: 1em;
    color: #444;
    line-height: 2;
}
.synopsis {
    margin: 3em auto;
    max-width: 85%;
    border-top: 1px solid #ccc;
    border-bottom: 1px solid #ccc;
    padding: 1.5em 0;
    font-style: italic;
    color: #333;
}
.cover-container {
    text-align: center;
    padding: 0;
    margin: 0;
}
.cover-container img {
    max-width: 100%;
    max-height: 100vh;
    height: auto;
}
.illustration-container {
    text-align: center;
    margin: 2em auto;
    page-break-inside: avoid;
}
.illustration-container img {
    max-width: 100%;
    height: auto;
    border-radius: 6px;
    box-shadow: 0 4px 14px rgba(0, 0, 0, 0.2);
    display: inline-block;
}
"""

CONTAINER_XML = """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
    <rootfiles>
        <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
    </rootfiles>
</container>
"""

LANG_LABELS = {
    "id": {
        "chapter": "Bab",
        "toc": "Daftar Isi",
        "title_page": "Halaman Judul",
        "author": "Penulis",
        "status": "Status",
        "complete": "Lengkap",
        "original_title": "Judul Asli",
        "synopsis": "Sinopsis"
    },
    "en": {
        "chapter": "Chapter",
        "toc": "Table of Contents",
        "title_page": "Title Page",
        "author": "Author",
        "status": "Status",
        "complete": "Complete",
        "original_title": "Original Title",
        "synopsis": "Synopsis"
    },
    "fr": {
        "chapter": "Chapitre",
        "toc": "Table des matières",
        "title_page": "Page de titre",
        "author": "Auteur",
        "status": "Statut",
        "complete": "Complet",
        "original_title": "Titre original",
        "synopsis": "Synopsis"
    }
}

class EbookBuilder:
    def __init__(self, metadata: Dict[str, Any]):
        self.meta = metadata
        self.title = metadata.get("title", "Untitled Novel")
        self.raw_title = metadata.get("raw_title", "")
        self.author = metadata.get("author", "Unknown")
        self.language_code = metadata.get("target_lang_code", metadata.get("language", "id")).lower()
        self.synopsis = metadata.get("synopsis", "")
        self.genres = metadata.get("genres", ["Web Novel"])
        self.cover_path = metadata.get("cover_image", "")
        self.asset_dir = metadata.get("asset_dir", "")

        # Dapatkan label bahasa yang sesuai
        self.lbl = LANG_LABELS.get(self.language_code, LANG_LABELS["en"])

    def build_txt(self, chapters: List[Dict[str, Any]], out_path: str):
        """Menyusun seluruh bab ke dalam satu berkas .txt kompilasi rapi."""
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(f"{self.title}\n")
            if self.raw_title:
                f.write(f"{self.lbl['original_title']}: {self.raw_title}\n")
            f.write(f"{self.lbl['author']}: {self.author}\n")
            f.write(f"{self.lbl['status']}: {len(chapters)} {self.lbl['chapter']} ({self.lbl['complete']})\n")
            f.write("=" * 60 + "\n\n")
            if self.synopsis:
                f.write(f"{self.lbl['synopsis']}:\n{self.synopsis}\n\n" + "=" * 60 + "\n\n")

            for idx, ch in enumerate(chapters, 1):
                raw_t = ch.get("title") or ch.get("raw_title") or ""
                m_pref = re.match(r'^(?:Bab|Chapter|Episode)\s+\d+\s*[:\-–—.]?\s*(.*)$', raw_t.strip(), re.IGNORECASE)
                if m_pref:
                    sub = m_pref.group(1).strip()
                    sub = re.sub(r'^[\.\:\-–—\s]+', '', sub).strip()
                    heading = f"{self.lbl['chapter']} {idx}: {sub}" if sub else f"{self.lbl['chapter']} {idx}"
                elif raw_t:
                    heading = f"{self.lbl['chapter']} {idx}: {raw_t}"
                else:
                    heading = f"{self.lbl['chapter']} {idx}"

                f.write(f"\n### {heading} ###\n\n")
                for p in ch.get("paragraphs", []):
                    img_match = re.match(r'^\[(?:ILUSTRASI|ILLUSTRATION):\s*([^\]]+)\]$', p.strip(), re.IGNORECASE)
                    if img_match:
                        img_fn = os.path.basename(img_match.group(1).strip())
                        f.write(f"\n[Ilustrasi: {img_fn}]\n\n")
                    else:
                        f.write(p + "\n\n")

    def build_epub(self, chapters: List[Dict[str, Any]], out_path: str):
        """Menyusun seluruh bab ke dalam satu berkas EPUB 3 standar publikasi."""
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        uid = f"urn:uuid:{abs(hash(self.title))}"
        lang = self.language_code

        with zipfile.ZipFile(out_path, 'w') as zf:
            # 1. mimetype (Wajib pertama dan uncompressed)
            zf.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
            # 2. META-INF
            zf.writestr("META-INF/container.xml", CONTAINER_XML, compress_type=zipfile.ZIP_DEFLATED)
            # 3. CSS
            zf.writestr("OEBPS/Styles/stylesheet.css", DEFAULT_CSS, compress_type=zipfile.ZIP_DEFLATED)

            # 4. Cover Image & Page
            c_ext = ".jpg"
            if not self.cover_path or not os.path.exists(self.cover_path):
                # Fallback: cari cover di asset_dir jika ada cover.jpg / 1.webp
                if self.asset_dir and os.path.exists(self.asset_dir):
                    for cand_name in ["cover.jpg", "cover.png", "cover.webp", "1.webp", "01.webp"]:
                        cand_p = os.path.join(self.asset_dir, cand_name)
                        if os.path.exists(cand_p):
                            self.cover_path = cand_p
                            break

            has_cover = bool(self.cover_path and os.path.exists(self.cover_path))
            if has_cover:
                c_ext = os.path.splitext(self.cover_path)[1].lower()
                c_mime = "image/jpeg"
                if c_ext == '.png': c_mime = "image/png"
                elif c_ext == '.webp': c_mime = "image/webp"

                with open(self.cover_path, 'rb') as f:
                    zf.writestr(f"OEBPS/Images/cover{c_ext}", f.read(), compress_type=zipfile.ZIP_DEFLATED)
                cover_xhtml = f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="{lang}">
<head><title>Cover</title><link rel="stylesheet" type="text/css" href="../Styles/stylesheet.css"/></head>
<body style="margin:0;padding:0;"><div class="cover-container"><a href="titlepage.xhtml"><img src="../Images/cover{c_ext}" alt="Cover"/></a></div></body>
</html>"""
                zf.writestr("OEBPS/Text/cover.xhtml", cover_xhtml, compress_type=zipfile.ZIP_DEFLATED)

            # 5. Title Page
            synopsis_html = f'<div class="synopsis"><p>{html.escape(self.synopsis)}</p></div>' if self.synopsis else ""
            cover_img_html = f'<div class="cover-image-titlepage"><img src="../Images/cover{c_ext}" alt="Cover" style="max-width:280px;height:auto;margin-bottom:1.5rem;border-radius:6px;box-shadow:0 4px 12px rgba(0,0,0,0.3);"/></div>' if has_cover else ""
            title_xhtml = f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="{lang}">
<head><title>{self.lbl['title_page']}</title><link rel="stylesheet" type="text/css" href="../Styles/stylesheet.css"/></head>
<body>
    <div class="title-page" style="text-align:center;">
        {cover_img_html}
        <h1>{html.escape(self.title)}</h1>
        <div class="subtitle">{html.escape(self.raw_title)}</div>
        <div class="meta" style="margin: 1.5rem 0;">
            <strong>{self.lbl['author']}:</strong> {html.escape(self.author)}<br/>
            <strong>{self.lbl['status']}:</strong> {len(chapters)} {self.lbl['chapter']} ({self.lbl['complete']})<br/>
            <strong>Genre:</strong> {html.escape(', '.join(self.genres))}
        </div>
        {synopsis_html}
    </div>
</body>
</html>"""
            zf.writestr("OEBPS/Text/titlepage.xhtml", title_xhtml, compress_type=zipfile.ZIP_DEFLATED)

            # 6. Chapters & Manifest
            manifest = [
                '<item id="style" href="Styles/stylesheet.css" media-type="text/css"/>',
                '<item id="title-page" href="Text/titlepage.xhtml" media-type="application/xhtml+xml"/>',
                '<item id="nav" href="Text/nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
                '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>'
            ]
            spine = ['<itemref idref="title-page"/>', '<itemref idref="nav"/>']
            nav_li = []
            ncx_points = [
                f'<navPoint id="np-title" playOrder="1"><navLabel><text>{self.lbl["title_page"]}</text></navLabel><content src="Text/titlepage.xhtml"/></navPoint>'
            ]

            if has_cover:
                c_ext = os.path.splitext(self.cover_path)[1].lower()
                c_mime = "image/jpeg"
                if c_ext == '.png': c_mime = "image/png"
                elif c_ext == '.webp': c_mime = "image/webp"

                manifest.insert(1, f'<item id="cover-img" href="Images/cover{c_ext}" media-type="{c_mime}" properties="cover-image"/>')
                manifest.insert(2, '<item id="cover-page" href="Text/cover.xhtml" media-type="application/xhtml+xml"/>')
                spine.insert(0, '<itemref idref="cover-page"/>')
                ncx_points.insert(0, '<navPoint id="np-cover" playOrder="0"><navLabel><text>Cover</text></navLabel><content src="Text/cover.xhtml"/></navPoint>')

            # 6b. Embed Ilustrasi / Gambar dari asset_dir
            embedded_images = set()
            if self.asset_dir and os.path.exists(self.asset_dir):
                for img_fn in sorted(os.listdir(self.asset_dir)):
                    lower = img_fn.lower()
                    if lower.endswith(('.jpg', '.jpeg', '.png', '.webp', '.gif', '.svg')) and img_fn != os.path.basename(self.cover_path):
                        img_path = os.path.join(self.asset_dir, img_fn)
                        if os.path.isfile(img_path):
                            mime = "image/jpeg"
                            if lower.endswith('.png'): mime = "image/png"
                            elif lower.endswith('.webp'): mime = "image/webp"
                            elif lower.endswith('.gif'): mime = "image/gif"
                            elif lower.endswith('.svg'): mime = "image/svg+xml"

                            with open(img_path, 'rb') as f:
                                zf.writestr(f"OEBPS/Images/{img_fn}", f.read(), compress_type=zipfile.ZIP_DEFLATED)
                            embedded_images.add(img_fn)

                            safe_id = "img_" + re.sub(r'[^a-zA-Z0-9_-]', '_', img_fn)
                            manifest.append(f'<item id="{safe_id}" href="Images/{img_fn}" media-type="{mime}"/>')

            for idx, ch in enumerate(chapters, 1):
                c_id = f"ch_{idx:04d}"
                c_file = f"Text/ch_{idx:04d}.xhtml"
                raw_t = ch.get("title") or ch.get("raw_title") or ""
                # Deteksi dan sanitasi judul berbahasa Jepang yang mungkin lolos
                if "あとがき" in raw_t:
                    raw_t = "Kata Penutup"
                elif "序章" in raw_t:
                    raw_t = raw_t.replace("序章", "Prolog:")
                elif "幕間" in raw_t:
                    raw_t = raw_t.replace("幕間", "Babak Sela:")
                elif "断章" in raw_t:
                    raw_t = raw_t.replace("断章", "Fragmen:")

                # Lewati halaman sampah hak cipta penerbit atau desainer sampul agar tidak jadi bab
                if any(junk in raw_t for junk in ["装丁者", "荻窪裕司", "META＋MANIERA", "ご利用上の注意", "本電子書籍を示すサムネイル"]):
                    continue

                m_pref = re.match(r'^(?:Bab|Chapter|Episode)\s+(\d+)\s*[:\-–—.]?\s*(.*)$', raw_t.strip(), re.IGNORECASE)
                if m_pref:
                    ch_num_str = m_pref.group(1)
                    sub = m_pref.group(2).strip()
                    sub = re.sub(r'^[\.\:\-–—\s]+', '', sub).strip()
                    heading = f"{self.lbl['chapter']} {ch_num_str}: {sub}" if sub else f"{self.lbl['chapter']} {ch_num_str}"
                    esc_subtitle = html.escape(sub) if sub else ""
                    main_title_h1 = f"{self.lbl['chapter']} {ch_num_str}"
                elif any(k in raw_t.lower() for k in [
                    "bab", "chapter", "episode", "galeri", "catatan", "penutup", "pengantar", 
                    "prolog", "epilog", "notice", "interlude", "babak sela", "fragmen", 
                    "monolog", "jejak luka"
                ]):
                    heading = raw_t
                    esc_subtitle = ""
                    main_title_h1 = html.escape(raw_t)
                elif raw_t:
                    clean_raw = re.sub(r'^[\.\:\-–—\s]+', '', raw_t).strip()
                    heading = f"{self.lbl['chapter']} {idx}: {clean_raw}"
                    esc_subtitle = html.escape(clean_raw)
                    main_title_h1 = f"{self.lbl['chapter']} {idx}"
                else:
                    heading = f"{self.lbl['chapter']} {idx}"
                    esc_subtitle = ""
                    main_title_h1 = f"{self.lbl['chapter']} {idx}"

                esc_heading = html.escape(heading)

                # Render paragraf dan ilustrasi
                rendered_paras = []
                for p in ch.get("paragraphs", []):
                    clean_p = p.strip().strip('*_').strip()
                    # Cek apakah ini tag ilustrasi dummy/halusinasi, jika ya abaikan sama sekali agar tidak jadi <p> teks
                    m_any_dummy = re.search(r'\[(?:ILUSTRASI|ILLUSTRATION|ILLUSTRASI):\s*([^\]]+)\]', clean_p, re.IGNORECASE)
                    if m_any_dummy:
                        cand_name = m_any_dummy.group(1).strip().lower()
                        if any(d in cand_name for d in ['nama_file', 'gang_gelap', '0123456789']) or cand_name in ['01', '1']:
                            continue

                    img_match = re.match(r'^\[(?:ILUSTRASI|ILLUSTRATION):\s*([^\]]+)\]$', clean_p, re.IGNORECASE)
                    if img_match:
                        raw_fn = img_match.group(1).strip()
                        img_fn = os.path.basename(raw_fn)
                        # Validasi ketat: hanya buat tag <img> jika berekstensi gambar valid dan ada di embedded_images
                        lower_fn = img_fn.lower()
                        valid_ext = any(lower_fn.endswith(ext) for ext in ['.jpg', '.jpeg', '.png', '.webp', '.gif', '.svg'])
                        is_dummy = any(d in lower_fn for d in ['nama_file', 'gang_gelap', '0123456789']) or len(lower_fn) < 4
                        if valid_ext and not is_dummy and (not embedded_images or img_fn in embedded_images):
                            rendered_paras.append(
                                f'<div class="illustration-container"><a href="../Images/{img_fn}"><img src="../Images/{img_fn}" alt="Ilustrasi" /></a></div>'
                            )
                        else:
                            # Abaikan tag halusinasi gambar dummy
                            continue
                    else:
                        rendered_paras.append(f"<p>{html.escape(p)}</p>")

                body_p = "\n".join(rendered_paras)
                subtitle_html = f'<h2 class="chapter-subtitle">{esc_subtitle}</h2>' if esc_subtitle else ""

                ch_xhtml = f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="{lang}">
<head><title>{esc_heading}</title><link rel="stylesheet" type="text/css" href="../Styles/stylesheet.css"/></head>
<body>
    <h1 class="chapter-title">{main_title_h1}</h1>
    {subtitle_html}
    <div class="chapter-content">
{body_p}
    </div>
</body>
</html>"""
                zf.writestr(f"OEBPS/{c_file}", ch_xhtml, compress_type=zipfile.ZIP_DEFLATED)
                manifest.append(f'<item id="{c_id}" href="{c_file}" media-type="application/xhtml+xml"/>')
                spine.append(f'<itemref idref="{c_id}"/>')
                nav_li.append(f'<li><a href="{c_file}">{esc_heading}</a></li>')
                ncx_points.append(f'<navPoint id="np_{c_id}" playOrder="{idx+1}"><navLabel><text>{esc_heading}</text></navLabel><content src="{c_file}"/></navPoint>')

            # 7. nav.xhtml
            nav_items_html = "\n".join(f"                {li}" for li in nav_li)
            cover_nav_item = '            <li><a href="cover.xhtml">Cover</a></li>\n' if has_cover else ""
            nav_xhtml = f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="{lang}">
<head><title>{self.lbl['toc']}</title><link rel="stylesheet" type="text/css" href="../Styles/stylesheet.css"/></head>
<body>
    <nav epub:type="toc" id="toc">
        <h1>{self.lbl['toc']}</h1>
        <ol>
{cover_nav_item}            <li><a href="titlepage.xhtml">{self.lbl['title_page']}</a></li>
{nav_items_html}
        </ol>
    </nav>
</body>
</html>"""
            zf.writestr("OEBPS/Text/nav.xhtml", nav_xhtml, compress_type=zipfile.ZIP_DEFLATED)

            # 8. toc.ncx
            ncx_items_xml = "\n        ".join(ncx_points)
            toc_ncx = f"""<?xml version="1.0" encoding="UTF-8"?>
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
    <head><meta name="dtb:uid" content="{uid}"/><meta name="dtb:depth" content="1"/><meta name="dtb:totalPageCount" content="0"/><meta name="dtb:maxPageNumber" content="0"/></head>
    <docTitle><text>{html.escape(self.title)}</text></docTitle>
    <navMap>
        {ncx_items_xml}
    </navMap>
</ncx>"""
            zf.writestr("OEBPS/toc.ncx", toc_ncx, compress_type=zipfile.ZIP_DEFLATED)

            # 9. content.opf
            content_opf = f"""<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="pub-id">
    <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
        <dc:identifier id="pub-id">{uid}</dc:identifier>
        <dc:title>{html.escape(self.title)}</dc:title>
        <dc:creator>{html.escape(self.author)}</dc:creator>
        <dc:language>{lang}</dc:language>
        <dc:description>{html.escape(self.synopsis)}</dc:description>
        <meta property="dcterms:modified">{datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}</meta>
        {"<meta name=\"cover\" content=\"cover-img\"/>" if has_cover else ""}
    </metadata>
    <manifest>{"".join(manifest)}</manifest>
    <spine toc="ncx">{"".join(spine)}</spine>
</package>"""
            zf.writestr("OEBPS/content.opf", content_opf, compress_type=zipfile.ZIP_DEFLATED)
