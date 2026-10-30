#!/usr/bin/env python3
"""
Pipeline Builder: "I May Be a Half-Dragon, but I Won't Be Your Daughter-in-Law!"
Source: Dreamy Translations (Official English Fan-Translation, Ch 1-52)
Outputs:
- Clean EPUB with Cover, Navigation, and Chapters 1 to 52
- Complete Plain Text (.txt) file
"""

import os
import re
import json
import time
import html
import shutil
import zipfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from PIL import Image

BASE_DIR = "/home/priz/Documents/TL_script_novel"
CACHE_DIR = os.path.join(BASE_DIR, "cache_half_dragon")
os.makedirs(CACHE_DIR, exist_ok=True)

OUT_EPUB = "/home/priz/I_May_Be_a_Half_Dragon_but_I_Wont_Be_Your_Daughter_in_Law_EN.epub"
OUT_TXT = "/home/priz/I_May_Be_a_Half_Dragon_but_I_Wont_Be_Your_Daughter_in_Law_EN.txt"
COVER_PATH = os.path.join(CACHE_DIR, "cover.jpg")
COVER_PNG = os.path.join(CACHE_DIR, "cover.png")

TOTAL_CHAPTERS = 52
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Referer": "https://dreamy-translations.com/"
}

def download_cover():
    if os.path.exists(COVER_PATH) and os.path.getsize(COVER_PATH) > 50000:
        return
    print("[*] Downloading official cover...")
    url = "https://supabase.dreamy-translations.com/storage/v1/object/public/covers/531/cover_1787785807121.jpg"
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=15) as resp, open(COVER_PATH, "wb") as f:
        f.write(resp.read())
    
    # Also save as JPEG/RGB to ensure maximum e-reader compatibility
    im = Image.open(COVER_PATH).convert("RGB")
    im.save(COVER_PATH, "JPEG", quality=95)
    print(f"[*] Cover saved: {COVER_PATH} ({im.size})")

def fetch_chapter(ch):
    cache_file = os.path.join(CACHE_DIR, f"chapter_{ch:03d}.json")
    if os.path.exists(cache_file):
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                d = json.load(f)
                if d.get("paragraphs") and len(d["paragraphs"]) > 10:
                    return ch, d["title"], d["paragraphs"], True
        except Exception:
            pass

    url = f"https://dreamy-translations.com/novel/hada/chapter/{ch}"
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=20) as resp:
                page = resp.read().decode("utf-8")
            
            t_match = re.search(r"<title>(.*?)</title>", page)
            raw_t = t_match.group(1) if t_match else f"Chapter {ch}"
            clean_t_m = re.search(r"-\s*(Chapter\s+\d+[^-\n]*?)\s*-", raw_t)
            title = clean_t_m.group(1).strip() if clean_t_m else f"Chapter {ch}"
            title = html.unescape(title)

            paras = re.findall(r"<p[^>]*>(.*?)</p>", page)
            clean_paras = []
            for p in paras:
                c = re.sub(r"<[^>]+>", "", p).strip()
                c = html.unescape(c).replace("\xa0", " ").strip()
                if not c:
                    continue
                if c.startswith("Toggle theme") or "to suggest an edit" in c or c == "View Cover":
                    continue
                clean_paras.append(c)

            with open(cache_file, "w", encoding="utf-8") as f:
                json.dump({"chapter": ch, "title": title, "paragraphs": clean_paras}, f, ensure_ascii=False, indent=2)

            return ch, title, clean_paras, False
        except Exception as e:
            time.sleep(1 * (attempt + 1))
    
    return ch, f"Chapter {ch}", [], False

def build_epub_and_txt(chapters_data):
    print("\n[*] Assembling complete English EPUB and TXT...")
    work_dir = os.path.join(BASE_DIR, "half_dragon_build_temp")
    if os.path.exists(work_dir):
        shutil.rmtree(work_dir)
    os.makedirs(os.path.join(work_dir, "META-INF"), exist_ok=True)
    os.makedirs(os.path.join(work_dir, "OEBPS", "Text"), exist_ok=True)
    os.makedirs(os.path.join(work_dir, "OEBPS", "Styles"), exist_ok=True)
    os.makedirs(os.path.join(work_dir, "OEBPS", "Images"), exist_ok=True)

    # 1. mimetype (MUST BE FIRST, UNCOMPRESSED)
    with open(os.path.join(work_dir, "mimetype"), "w", encoding="ascii") as f:
        f.write("application/epub+zip")

    # 2. container.xml
    container_xml = """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
    <rootfiles>
        <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
    </rootfiles>
</container>"""
    with open(os.path.join(work_dir, "META-INF", "container.xml"), "w", encoding="utf-8") as f:
        f.write(container_xml)

    # 3. Copy cover image
    cov_dest = os.path.join(work_dir, "OEBPS", "Images", "cover.jpg")
    shutil.copy2(COVER_PATH, cov_dest)
    im = Image.open(cov_dest)
    cov_w, cov_h = im.size

    # 4. Stylesheet
    css = """body {
    margin: 5%;
    text-align: justify;
    font-family: serif;
    line-height: 1.6;
}
h1 {
    text-align: center;
    font-size: 1.6em;
    margin-top: 1em;
    margin-bottom: 1.5em;
    color: #1a1a1a;
}
h2 {
    text-align: center;
    font-size: 1.2em;
    font-weight: normal;
    color: #555;
}
p {
    text-indent: 1.2em;
    margin-top: 0;
    margin-bottom: 0.6em;
}
p.noindent {
    text-indent: 0;
}
"""
    with open(os.path.join(work_dir, "OEBPS", "Styles", "stylesheet.css"), "w", encoding="utf-8") as f:
        f.write(css)

    # 5. titlepage.xhtml (Cover)
    titlepage_xhtml = f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" "http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en">
<head>
    <meta http-equiv="Content-Type" content="text/html; charset=UTF-8"/>
    <title>Cover</title>
    <style type="text/css">
        @page {{ padding: 0; margin: 0; }}
        body {{ text-align: center; padding: 0; margin: 0; background-color: #000; }}
    </style>
</head>
<body>
    <div>
        <svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" version="1.1" width="100%" height="100%" viewBox="0 0 {cov_w} {cov_h}" preserveAspectRatio="xMidYMid meet">
            <image width="{cov_w}" height="{cov_h}" xlink:href="../Images/cover.jpg"/>
        </svg>
    </div>
</body>
</html>"""
    with open(os.path.join(work_dir, "OEBPS", "Text", "titlepage.xhtml"), "w", encoding="utf-8") as f:
        f.write(titlepage_xhtml)

    # 6. info.xhtml
    info_xhtml = """<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" "http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en">
<head>
    <meta http-equiv="Content-Type" content="text/html; charset=utf-8" />
    <title>Book Information</title>
    <link rel="stylesheet" type="text/css" href="../Styles/stylesheet.css" />
</head>
<body>
    <h1>I May Be a Half-Dragon, but I Won’t Be Your Daughter-in-Law!</h1>
    <h2>(반룡이지만 며느리는 안 할 거예요!)</h2>
    <hr/>
    <p class="noindent"><strong>Author:</strong> Myeon Salmneun Sinyeo (면삶는시녀)</p>
    <p class="noindent"><strong>English Translation:</strong> Dreamy Translations</p>
    <p class="noindent"><strong>Genre:</strong> Fantasy, Romance, Comedy, Gender Bender (TS), Dragon, Urban Fantasy</p>
    <p class="noindent"><strong>Original Publisher:</strong> Novelpia (Korea)</p>
    <p class="noindent"><strong>Status:</strong> Chapters 1 to 52 (Current English Translation Complete Collection)</p>
    <hr/>
    <h2>Synopsis</h2>
    <p>No matter how rich dragons are, I’m not becoming their daughter-in-law!</p>
    <p>I won’t marry that jerk! I won’t… I really won’t….</p>
</body>
</html>"""
    with open(os.path.join(work_dir, "OEBPS", "Text", "info.xhtml"), "w", encoding="utf-8") as f:
        f.write(info_xhtml)

    # 7. Write Chapter files & accumulate TXT
    manifest_items = [
        '<item id="cover_image" href="Images/cover.jpg" media-type="image/jpeg"/>',
        '<item id="titlepage" href="Text/titlepage.xhtml" media-type="application/xhtml+xml"/>',
        '<item id="info" href="Text/info.xhtml" media-type="application/xhtml+xml"/>',
        '<item id="css" href="Styles/stylesheet.css" media-type="text/css"/>'
    ]
    spine_items = [
        '<itemref idref="titlepage"/>',
        '<itemref idref="info"/>'
    ]
    toc_navpoints = [
        """<navPoint id="navPoint-1" playOrder="1">
            <navLabel><text>Cover</text></navLabel>
            <content src="Text/titlepage.xhtml"/>
        </navPoint>""",
        """<navPoint id="navPoint-2" playOrder="2">
            <navLabel><text>Book Information</text></navLabel>
            <content src="Text/info.xhtml"/>
        </navPoint>"""
    ]

    full_txt_lines = [
        "I MAY BE A HALF-DRAGON, BUT I WON'T BE YOUR DAUGHTER-IN-LAW!",
        "Native Title: 반룡이지만 며느리는 안 할 거예요!",
        "Author: 면삶는시녀",
        "Translation: Dreamy Translations (English Chapters 1-52)",
        "=" * 60 + "\n"
    ]

    play_order = 3
    for ch, title, paras in chapters_data:
        fn = f"chapter_{ch:03d}.xhtml"
        item_id = f"chapter_{ch:03d}"
        
        manifest_items.append(f'<item id="{item_id}" href="Text/{fn}" media-type="application/xhtml+xml"/>')
        spine_items.append(f'<itemref idref="{item_id}"/>')
        
        c_title_esc = html.escape(title)
        toc_navpoints.append(f"""<navPoint id="navPoint-{play_order}" playOrder="{play_order}">
            <navLabel><text>{c_title_esc}</text></navLabel>
            <content src="Text/{fn}"/>
        </navPoint>""")
        play_order += 1

        paras_html = [f"<p>{html.escape(p)}</p>" for p in paras]
        ch_xhtml = f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" "http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en">
<head>
    <meta http-equiv="Content-Type" content="text/html; charset=utf-8" />
    <title>{c_title_esc}</title>
    <link rel="stylesheet" type="text/css" href="../Styles/stylesheet.css" />
</head>
<body>
    <h1>{c_title_esc}</h1>
    {"\n    ".join(paras_html)}
</body>
</html>"""
        with open(os.path.join(work_dir, "OEBPS", "Text", fn), "w", encoding="utf-8") as f:
            f.write(ch_xhtml)

        # TXT
        full_txt_lines.append(f"\n\n### {title} ###\n\n" + "\n\n".join(paras))

    # 8. content.opf
    opf_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="BookID">
    <metadata xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:opf="http://www.idpf.org/2007/opf">
        <dc:title>I May Be a Half-Dragon, but I Won’t Be Your Daughter-in-Law!</dc:title>
        <dc:creator opf:role="aut">Myeon Salmneun Sinyeo (면삶는시녀)</dc:creator>
        <dc:language>en</dc:language>
        <dc:identifier id="BookID" opf:scheme="UUID">urn:uuid:half-dragon-daughter-in-law-en-52</dc:identifier>
        <meta name="cover" content="cover_image"/>
    </metadata>
    <manifest>
        <item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>
        {"\n        ".join(manifest_items)}
    </manifest>
    <spine toc="ncx">
        {"\n        ".join(spine_items)}
    </spine>
    <guide>
        <reference type="cover" title="Cover" href="Text/titlepage.xhtml"/>
    </guide>
</package>"""
    with open(os.path.join(work_dir, "OEBPS", "content.opf"), "w", encoding="utf-8") as f:
        f.write(opf_xml)

    # 9. toc.ncx
    toc_ncx = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE ncx PUBLIC "-//NISO//DTD ncx 2005-1//EN" "http://www.daisy.org/z3986/2005/ncx-2005-1.dtd">
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
    <head>
        <meta name="dtb:uid" content="urn:uuid:half-dragon-daughter-in-law-en-52"/>
        <meta name="dtb:depth" content="1"/>
        <meta name="dtb:totalPageCount" content="0"/>
        <meta name="dtb:maxPageNumber" content="0"/>
    </head>
    <docTitle>
        <text>I May Be a Half-Dragon, but I Won’t Be Your Daughter-in-Law!</text>
    </docTitle>
    <navMap>
        {"\n        ".join(toc_navpoints)}
    </navMap>
</ncx>"""
    with open(os.path.join(work_dir, "OEBPS", "toc.ncx"), "w", encoding="utf-8") as f:
        f.write(toc_ncx)

    # 10. Compress to EPUB
    with zipfile.ZipFile(OUT_EPUB, "w") as zout:
        # Mimetype stored
        zout.write(os.path.join(work_dir, "mimetype"), "mimetype", compress_type=zipfile.ZIP_STORED)
        for root, dirs, files in os.walk(work_dir):
            dirs.sort()
            for file in sorted(files):
                full_path = os.path.join(root, file)
                rel_path = os.path.relpath(full_path, work_dir)
                if rel_path == "mimetype":
                    continue
                zout.write(full_path, rel_path, compress_type=zipfile.ZIP_DEFLATED)

    print(f"[SUCCESS] EPUB created: {OUT_EPUB} ({os.path.getsize(OUT_EPUB)} bytes)")

    # 11. Write full TXT
    with open(OUT_TXT, "w", encoding="utf-8") as tf:
        tf.write("\n".join(full_txt_lines))
    print(f"[SUCCESS] TXT created: {OUT_TXT} ({os.path.getsize(OUT_TXT)} bytes)")

def run():
    download_cover()
    print(f"[*] Scraping all {TOTAL_CHAPTERS} English chapters from Dreamy Translations...")
    t0 = time.time()
    
    tasks = []
    with ThreadPoolExecutor(max_workers=6) as executor:
        futures = {executor.submit(fetch_chapter, ch): ch for ch in range(1, TOTAL_CHAPTERS + 1)}
        for future in as_completed(futures):
            ch = futures[future]
            try:
                ch_num, title, paras, was_cached = future.result()
                status = "[CACHE]" if was_cached else "[FETCHED]"
                print(f"  {status} Ch {ch_num:02d}: {title} ({len(paras)} paras)")
                tasks.append((ch_num, title, paras))
            except Exception as e:
                print(f"  [ERROR] Ch {ch}: {e}")

    tasks.sort(key=lambda x: x[0])
    print(f"[*] All {len(tasks)} chapters ready in {time.time()-t0:.2f}s!")
    build_epub_and_txt(tasks)

if __name__ == "__main__":
    run()
