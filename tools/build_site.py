#!/usr/bin/env python3
"""Build the static site into dist/: one app per game family under apps/<family>/,
one search-landing page per game, sitemap, robots, CNAME. Run from the repo root."""

import html, json, re, shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
HOST = "savefileanalyzer.darthdemono.com"
BASE = "https://" + HOST
REPO = "https://github.com/darthdemono/save-file-analyzer"
COPY = [
    "index.html",
    "app",
    "css",
    "vendor",
    "graphics",
    "icon.svg",
    "manifest.webmanifest",
    "sw.js",
    "og.png",
    "schema.json",
]

FAMILIES = {
    "fromsoftware": "FromSoftware .sl2 saves",
    "bloodborne": "Bloodborne saves",
    "satisfactory": "Satisfactory .sav saves",
    "witcher": "The Witcher saves",
}
# slug, name, family, save file, Windows folder, Proton appid, note
GAMES = [
    (
        "dark-souls-ptde",
        "Dark Souls: Prepare to Die Edition",
        "fromsoftware",
        "DRAKS0005.sl2",
        r"Documents\NBGI\DarkSouls\<id>",
        None,
        "Full read: stats, souls, inventory, bonfires, bosses.",
    ),
    (
        "dark-souls-remastered",
        "Dark Souls Remastered",
        "fromsoftware",
        "DRAKS0005.sl2",
        r"Documents\NBGI\DARK SOULS REMASTERED\<id>",
        None,
        "Full read: stats, souls, inventory, bonfires, bosses.",
    ),
    (
        "dark-souls-2",
        "Dark Souls II",
        "fromsoftware",
        "DARKSII0000.sl2",
        r"%APPDATA%\DarkSoulsII\<id>",
        None,
        "Full read: stats, souls, inventory, progress.",
    ),
    (
        "dark-souls-2-sotfs",
        "Dark Souls II: Scholar of the First Sin",
        "fromsoftware",
        "DS2SOFS0000.sl2",
        r"%APPDATA%\DarkSoulsII\<id>",
        335300,
        "Full read: stats, souls, inventory, progress.",
    ),
    (
        "dark-souls-3",
        "Dark Souls III",
        "fromsoftware",
        "DS30000.sl2",
        r"%APPDATA%\DarkSoulsIII\<id>",
        374320,
        "Full read: stats, souls, inventory, bonfires, bosses.",
    ),
    (
        "elden-ring",
        "Elden Ring",
        "fromsoftware",
        "ER0000.sl2",
        r"%APPDATA%\EldenRing\<id>",
        1245620,
        "Identity, attributes, runes, remembrances and owned items (item list partial).",
    ),
    (
        "elden-ring-nightreign",
        "Elden Ring Nightreign",
        "fromsoftware",
        "NR0000.sl2",
        r"%APPDATA%\Nightreign\<id>",
        2622380,
        "Roster only: the character list and the Steam account that owns the file.",
    ),
    (
        "sekiro",
        "Sekiro: Shadows Die Twice",
        "fromsoftware",
        "S0000.sl2",
        r"%APPDATA%\Sekiro\<id>",
        814380,
        "Play time, Sen, Attack Power, vitality, items, bosses from Memories, ending reached.",
    ),
    (
        "bloodborne",
        "Bloodborne",
        "bloodborne",
        "userdata0000",
        None,
        None,
        "Character, inventory, gems, worn gear, bosses, lanterns, gates, chalice dungeons.",
    ),
    (
        "satisfactory",
        "Satisfactory",
        "satisfactory",
        "*.sav",
        r"%LOCALAPPDATA%\FactoryGame\Saved\SaveGames\<id>",
        None,
        "Progression, every building, recipes, belts, power, items, and a history of a folder of saves.",
    ),
    (
        "the-witcher",
        "The Witcher",
        "witcher",
        "*.TheWitcherSave",
        r"Documents\The Witcher\saves",
        20900,
        "Geralt, quests, inventory, map state, and a combined history of a folder of saves.",
    ),
]
CSS = "body{background:#08070a;color:#e8e4dc;font:17px/1.6 system-ui,sans-serif;max-width:46rem;margin:0 auto;padding:2rem 1rem}a{color:#d9b96a}code{background:#1a181d;padding:.1em .35em;border-radius:3px}.go{display:inline-block;margin:1rem 0;padding:.7rem 1.2rem;background:#d9b96a;color:#08070a;border-radius:4px;text-decoration:none;font-weight:600}nav a{margin-right:1rem}footer{margin-top:3rem;font-size:.85rem;opacity:.7}"
e = html.escape
FONTS = [
    "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]


def og_card(slug, title):
    """Write dist/og/<slug>.png (1200x630) and return its URL; fall back to the shared card."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:  # ponytail: no Pillow, every page shares the fromsoftware card
        return BASE + "/apps/fromsoftware/og.png"
    im = Image.new("RGB", (1200, 630), "#08070a")
    d = ImageDraw.Draw(im)
    d.rectangle((60, 60, 1140, 570), outline="#d9b96a", width=4)
    font = next((f for f in FONTS if Path(f).exists()), None)

    def face(n):
        return ImageFont.truetype(font, n) if font else ImageFont.load_default(n)

    big = face(84)
    words, lines, cur = title.split(), [], ""
    for w in words:  # greedy wrap to the box width
        if d.textlength((cur + " " + w).strip(), font=big) > 980:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    lines.append(cur)
    y = 315 - 50 * len(lines)
    for ln in lines:
        d.text((110, y), ln, font=big, fill="#e8e4dc")
        y += 100
    d.text(
        (110, 490),
        "Save File Analyzer  ·  read in your browser",
        font=face(34),
        fill="#d9b96a",
    )
    (DIST / "og").mkdir(exist_ok=True)
    im.save(DIST / "og" / f"{slug}.png", optimize=True)
    return f"{BASE}/og/{slug}.png"


def page(path, title, desc, body, ld=None, og=None):
    og = og or BASE + "/apps/fromsoftware/og.png"
    url = BASE + "/" + path
    out = DIST / path / "index.html" if path else DIST / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    ldj = "".join(
        '<script type="application/ld+json">' + json.dumps(x) + "</script>"
        for x in (ld or [])
    )
    out.write_text(
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{e(title)}</title><meta name="description" content="{e(desc)}"><link rel="canonical" href="{url}">'
        f'<meta property="og:title" content="{e(title)}"><meta property="og:description" content="{e(desc)}"><meta property="og:url" content="{url}">'
        f'<meta property="og:image" content="{og}"><meta name="twitter:image" content="{og}"><meta name="twitter:card" content="summary_large_image">'
        f'<style>{CSS}</style>{ldj}</head><body><nav><a href="/">All games</a><a href="{REPO}">GitHub</a></nav>{body}'
        '<footer>Everything is read in your browser tab. No save file is uploaded. By <a href="https://darthdemono.com/">DarthDemono</a>, Apache 2.0.</footer></body></html>',
        encoding="utf-8",
    )
    return url


def game_page(g):
    slug, name, fam, fname, win, appid, note = g
    where = ""
    if win:
        where = f"<h2>Where is the {e(name)} save file?</h2><p>On Windows: <code>{e(win)}</code>. The file is <code>{e(fname)}</code>.</p>"
        if appid:
            where += f"<p>On Linux with Steam Proton: <code>steamapps/compatdata/{appid}/pfx/drive_c/users/steamuser/</code> followed by the same path under AppData.</p>"
    else:
        where = f"<h2>Where is the {e(name)} save file?</h2><p>The reader takes a decrypted character file named <code>{e(fname)}</code> (slots 0000 to 0009, folder <code>SPRJ0005</code>). A PS4 save is encrypted per account and has to be decrypted first; bbport and shadPS4 write decrypted saves.</p>"
    faq = [
        (
            f"Is my {name} save uploaded anywhere?",
            "No. The file is parsed in your browser tab and never leaves your machine.",
        ),
        (
            f"Can this change my {name} save?",
            "No. It only reads. Nothing is written back to the file.",
        ),
        (f"What does it read from a {name} save?", note),
    ]
    app = f"/apps/{fam}/"
    body = (
        f"<h1>{e(name)} save file analyzer</h1><p>Drop your <code>{e(fname)}</code> in and read the whole playthrough. {e(note)}</p>"
        f'<a class="go" href="{app}">Open the analyzer</a>{where}<h2>Questions</h2>'
        + "".join(f"<h3>{e(q)}</h3><p>{e(a)}</p>" for q, a in faq)
        + '<p>Other games: <a href="/">full list</a>.</p>'
    )
    ld = [
        {
            "@context": "https://schema.org",
            "@type": "SoftwareApplication",
            "name": f"{name} save file analyzer",
            "applicationCategory": "GameApplication",
            "operatingSystem": "Any (web browser)",
            "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
            "url": f"{BASE}/{slug}/",
        },
        {
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "mainEntity": [
                {
                    "@type": "Question",
                    "name": q,
                    "acceptedAnswer": {"@type": "Answer", "text": a},
                }
                for q, a in faq
            ],
        },
    ]
    return page(
        slug,
        f"{name} save file analyzer and viewer",
        f"Read a {name} save ({fname}) in your browser: {note} Nothing is uploaded.",
        body,
        ld,
        og_card(slug, name),
    )


def main():
    shutil.rmtree(DIST, ignore_errors=True)
    for fam in FAMILIES:
        src, dst = ROOT / "games" / fam, DIST / "apps" / fam
        for n in COPY:
            if (src / n).exists():
                (shutil.copytree if (src / n).is_dir() else shutil.copy)(
                    src / n, dst / n
                ) if (src / n).is_dir() else (
                    dst.mkdir(parents=True, exist_ok=True),
                    shutil.copy(src / n, dst / n),
                )
        for d in src.glob("db_*"):
            shutil.copytree(d, dst / d.name)
        idx = dst / "index.html"
        t = idx.read_text(encoding="utf-8")
        t = re.sub(
            r"https://[a-z0-9-]+\.darthdemono\.com/", BASE + "/apps/" + fam + "/", t
        )
        t = re.sub(
            r'<a href="documentation/">Docs</a>\s*<span class="sep">·</span\s*>\s*',
            "",
            t,
        )
        t = t.replace(
            "github.com/darthdemono/sl2-analyzer",
            "github.com/darthdemono/save-file-analyzer",
        )
        t = re.sub(
            r'\s*<li><a href="documentation/">Documentation</a>[^<]*</li>', "", t
        )
        idx.write_text(t, encoding="utf-8")
    urls = [BASE + "/"] + [game_page(g) for g in GAMES]
    items = "".join(
        f'<li><a href="/{g[0]}/">{e(g[1])}</a>: {e(g[6])}</li>' for g in GAMES
    )
    page(
        "",
        "Save file analyzer for FromSoftware, Bloodborne, Satisfactory and The Witcher",
        "Read a game save file in your browser: Dark Souls, Dark Souls II and III, Elden Ring, Sekiro, Bloodborne, Satisfactory, The Witcher. Nothing is uploaded.",
        f"<h1>Save file analyzer</h1><p>Pick a game, drop its save file in, read the whole playthrough. Parsed in your tab, never uploaded.</p><ul>{items}</ul>",
        [
            {
                "@context": "https://schema.org",
                "@type": "WebSite",
                "name": "Save File Analyzer",
                "url": BASE + "/",
            }
        ],
    )
    (DIST / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + "".join(f"<url><loc>{u}</loc></url>" for u in urls)
        + "</urlset>"
    )
    (DIST / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\nSitemap: {BASE}/sitemap.xml\n"
    )
    (DIST / "CNAME").write_text(HOST + "\n")
    (DIST / ".nojekyll").write_text("")
    (DIST / "404.html").write_text(
        '<!doctype html><meta charset="utf-8"><title>Not found</title><p>Not found. <a href="/">All games</a>.'
    )
    print(len(urls), "pages")


main()
