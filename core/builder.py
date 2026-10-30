# -*- coding: utf-8 -*-
"""
core/builder.py
Modul Penyusun E-Book (EPUB 3 & TXT):
- Merakit bab-bab terjemahan menjadi EPUB 3 berstandar resmi (Litera / Calibre / Apple Books).
- Mengintegrasikan cover image, tipografi modern, TOC ganda (nav.xhtml & toc.ncx).
- Menghasilkan berkas .txt kompilasi lengkap.
"""

import os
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
"""

CONTAINER_XML = """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
    <rootfiles>
        <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
    </rootfiles>
</container>
"""

class EbookBuilder:
    def __init__(self, metadata: Dict[str, Any]):
        self.meta = metadata
        self.title = metadata.get("title", "Untitled Novel")
        self.raw_title = metadata.get("raw_title", "")
        self.author = metadata.get("author", "Unknown")
        self.language = metadata.get("language", "id")
        self.synopsis = metadata.get("synopsis", "")
        self.genres = metadata.get("genres", ["Web Novel"])
        self.cover_path = metadata.get("cover_image", "")

    def build_txt(self, chapters: List[Dict[str, Any]], out_path: str):
        """Menyusun seluruh bab ke dalam satu berkas .txt kompilasi rapi."""
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(f"{self.title}\n")
            if self.raw_title:
                f.write(f"Judul Asli: {self.raw_title}\n")
            f.write(f"Penulis: {self.author}\n")
            f.write(f"Total Bab: {len(chapters)}\n")
            f.write("=" * 60 + "\n\n")
            if self.synopsis:
                f.write(f"Sinopsis:\n{self.synopsis}\n\n" + "=" * 60 + "\n\n")

            for idx, ch in enumerate(chapters, 1):
                title = ch.get("title") or ch.get("raw_title") or f"Bab {idx}"
                f.write(f"\n### Bab {idx}: {title} ###\n\n")
                for p in ch.get("paragraphs", []):
                    f.write(p + "\n\n")

    def build_epub(self, chapters: List[Dict[str, Any]], out_path: str):
        """Menyusun seluruh bab ke dalam satu berkas EPUB 3 standar publikasi."""
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        uid = f"urn:uuid:{abs(hash(self.title))}"

        with zipfile.ZipFile(out_path, 'w') as zf:
            # 1. mimetype (Wajib pertama dan uncompressed)
            zf.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
            # 2. META-INF
            zf.writestr("META-INF/container.xml", CONTAINER_XML, compress_type=zipfile.ZIP_DEFLATED)
            # 3. CSS
            zf.writestr("OEBPS/Styles/stylesheet.css", DEFAULT_CSS, compress_type=zipfile.ZIP_DEFLATED)

            # 4. Cover Image & Page
            has_cover = bool(self.cover_path and os.path.exists(self.cover_path))
            if has_cover:
                with open(self.cover_path, 'rb') as f:
                    zf.writestr("OEBPS/Images/cover.jpg", f.read(), compress_type=zipfile.ZIP_DEFLATED)
                cover_xhtml = """<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="id">
<head><title>Cover</title><link rel="stylesheet" type="text/css" href="../Styles/stylesheet.css"/></head>
<body style="margin:0;padding:0;"><div class="cover-container"><img src="../Images/cover.jpg" alt="Cover"/></div></body>
</html>"""
                zf.writestr("OEBPS/Text/cover.xhtml", cover_xhtml, compress_type=zipfile.ZIP_DEFLATED)

            # 5. Title Page
            synopsis_html = f'<div class="synopsis"><p>{html.escape(self.synopsis)}</p></div>' if self.synopsis else ""
            title_xhtml = f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="id">
<head><title>Title Page</title><link rel="stylesheet" type="text/css" href="../Styles/stylesheet.css"/></head>
<body>
    <div class="title-page">
        <h1>{html.escape(self.title)}</h1>
        <div class="subtitle">{html.escape(self.raw_title)}</div>
        <div class="meta">
            <strong>Penulis:</strong> {html.escape(self.author)}<br/>
            <strong>Status:</strong> {len(chapters)} Bab (Lengkap)<br/>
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
                '<navPoint id="np-title" playOrder="1"><navLabel><text>Halaman Judul</text></navLabel><content src="Text/titlepage.xhtml"/></navPoint>'
            ]

            if has_cover:
                manifest.insert(1, '<item id="cover-img" href="Images/cover.jpg" media-type="image/jpeg" properties="cover-image"/>')
                manifest.insert(2, '<item id="cover-page" href="Text/cover.xhtml" media-type="application/xhtml+xml"/>')
                spine.insert(0, '<itemref idref="cover-page"/>')

            for idx, ch in enumerate(chapters, 1):
                c_id = f"ch_{idx:04d}"
                c_file = f"Text/ch_{idx:04d}.xhtml"
                ch_title = ch.get("title") or ch.get("raw_title") or f"Bab {idx}"
                esc_title = html.escape(ch_title)

                body_p = "\n".join(f"<p>{html.escape(p)}</p>" for p in ch.get("paragraphs", []))
                ch_xhtml = f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="id">
<head><title>Bab {idx}: {esc_title}</title><link rel="stylesheet" type="text/css" href="../Styles/stylesheet.css"/></head>
<body>
    <h1 class="chapter-title">Bab {idx}</h1>
    <h2 class="chapter-subtitle">{esc_title}</h2>
    <div class="chapter-content">
{body_p}
    </div>
</body>
</html>"""
                zf.writestr(f"OEBPS/{c_file}", ch_xhtml, compress_type=zipfile.ZIP_DEFLATED)
                manifest.append(f'<item id="{c_id}" href="{c_file}" media-type="application/xhtml+xml"/>')
                spine.append(f'<itemref idref="{c_id}"/>')
                nav_li.append(f'<li><a href="{c_file}">Bab {idx}: {esc_title}</a></li>')
                ncx_points.append(f'<navPoint id="np_{c_id}" playOrder="{idx+1}"><navLabel><text>Bab {idx}: {esc_title}</text></navLabel><content src="{c_file}"/></navPoint>')

            # 7. nav.xhtml
            nav_xhtml = f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="id">
<head><title>Daftar Isi</title><link rel="stylesheet" type="text/css" href="../Styles/stylesheet.css"/></head>
<body>
    <nav epub:type="toc" id="toc">
        <h1>Daftar Isi</h1>
        <ol>
            <li><a href="titlepage.xhtml">Halaman Judul</a></li>
            {"".join(nav_li)}
        </ol>
    </nav>
</body>
</html>"""
            zf.writestr("OEBPS/Text/nav.xhtml", nav_xhtml, compress_type=zipfile.ZIP_DEFLATED)

            # 8. toc.ncx
            toc_ncx = f"""<?xml version="1.0" encoding="UTF-8"?>
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
    <head><meta name="dtb:uid" content="{uid}"/><meta name="dtb:depth" content="1"/><meta name="dtb:totalPageCount" content="0"/><meta name="dtb:maxPageNumber" content="0"/></head>
    <docTitle><text>{html.escape(self.title)}</text></docTitle>
    <navMap>{"".join(ncx_points)}</navMap>
</ncx>"""
            zf.writestr("OEBPS/toc.ncx", toc_ncx, compress_type=zipfile.ZIP_DEFLATED)

            # 9. content.opf
            content_opf = f"""<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="pub-id">
    <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
        <dc:identifier id="pub-id">{uid}</dc:identifier>
        <dc:title>{html.escape(self.title)}</dc:title>
        <dc:creator>{html.escape(self.author)}</dc:creator>
        <dc:language>{self.language}</dc:language>
        <dc:description>{html.escape(self.synopsis)}</dc:description>
        <meta property="dcterms:modified">{datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}</meta>
        {"<meta name='cover' content='cover-img'/>" if has_cover else ""}
    </metadata>
    <manifest>{"".join(manifest)}</manifest>
    <spine toc="ncx">{"".join(spine)}</spine>
</package>"""
            zf.writestr("OEBPS/content.opf", content_opf, compress_type=zipfile.ZIP_DEFLATED)
