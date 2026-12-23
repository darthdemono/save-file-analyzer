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
# library games share one page: reader, slug, name, save file, Windows folder, Proton appid, note
LIBRARY = [
    ("skyrim", "skyrim", "Skyrim", "*.ess", r"Documents\My Games\Skyrim Special Edition\Saves", 489830,
     "Character, level, skills, inventory data, plugins and play time."),
    ("terraria", "terraria", "Terraria", "*.plr / *.wld", r"Documents\My Games\Terraria", 105600,
     "Characters with inventory and buffs; worlds with progress, chests and NPCs."),
    ("factorio", "factorio", "Factorio", "*.zip", r"%APPDATA%\Factorio\saves", 427520,
     "Version, mods, play time and map settings."),
    ("minecraft", "minecraft", "Minecraft Java", "level.dat (pick the world folder)", r"%APPDATA%\.minecraft\saves", None,
     "World, players, inventory, statistics, advancements and explored area."),
    ("civ6", "civilization-6", "Civilization VI", "*.Civ6Save", r"Documents\My Games\Sid Meier's Civilization VI\Saves", 289070,
     "Game setup, turn, players, civilisations, cities and mods."),
    ("eu4", "europa-universalis-4", "Europa Universalis IV", "*.eu4", r"Documents\Paradox Interactive\Europa Universalis IV\save games", 236850,
     "Country, economy, army, provinces and wars."),
    ("victoria3", "victoria-3", "Victoria 3", "*.v3", r"Documents\Paradox Interactive\Victoria 3\save games", 529340,
     "Date, country, ranking and game rules."),
    ("subnautica2", "subnautica-2", "Subnautica 2", "*.sav", r"%LOCALAPPDATA%\Subnautica2\Saved\SaveGames", None,
     "Survivor, inventory, progress and world state."),
    ("manorlords", "manor-lords", "Manor Lords", "*.sav", r"%LOCALAPPDATA%\ManorLords\Saved\SaveGames", None,
     "Town, stocks, people and development."),
    ("frostpunk", "frostpunk", "Frostpunk", "*.save", r"Steam\userdata\<id>\323190\remote", 323190,
     "Scenario, day, society, resources, buildings and laws."),
    ("anno1404", "anno-1404", "Anno 1404", "*.sww", r"Documents\ANNO 1404\Savegames", None,
     "Players, islands, population, buildings and stocks."),
    ("banished", "banished", "Banished", "*.sav", r"Documents\Banished\Save", None,
     "Town, citizens, buildings, stocks and weather."),
    ("gtavc", "gta-vice-city", "GTA Vice City", "GTAVCsf*.b", r"Documents\GTA Vice City User Files", None,
     "Completion, statistics, weapons, garages and gangs."),
    ("rebelgalaxy", "rebel-galaxy", "Rebel Galaxy", "*.zbs", r"Documents\My Games\Double Damage Games\RebelGalaxy", None,
     "Captain, ship, weapons, credits, missions and people met."),
    ("offworld", "offworld-trading-company", "Offworld Trading Company", "SaveGame.bin", r"Documents\My Games\Offworld", None,
     "Game setup, players and lifetime statistics."),
    ("tombraider", "tomb-raider-2013", "Tomb Raider (2013)", "save*.dat", r"Documents\Tomb Raider", None,
     "Completion, play time, difficulty and level."),
    ("phasmophobia", "phasmophobia", "Phasmophobia", "SaveFile.txt", r"%USERPROFILE%\AppData\LocalLow\Kinetic Games\Phasmophobia", 739630,
     "Level, money, career statistics, ghosts met, equipment and loadouts."),
    ("masseffect", "mass-effect-legendary-edition", "Mass Effect Legendary Edition", "GamerProfile.pcsav",
     r"Documents\BioWare\Mass Effect Legendary Edition\Save", None,
     "Mass Effect 1 local profile: tracked actions and achievement slots."),
    ("leagueoflegends", "league-of-legends", "League of Legends", "*.rofl (pick the Replays folder)", r"Documents\League of Legends\Replays", None,
     "Match replays: results, KDA, champions, builds and full scoreboards."),
    ("amongus", "among-us", "Among Us", "settings.amogus", r"%USERPROFILE%\AppData\LocalLow\Innersloth\Among Us", 945360,
     "Settings; progress is kept on the game's servers."),
    ("farcry3", "far-cry-3", "Far Cry 3", "GamerProfile.xml", r"Documents\My Games\Far Cry 3", 220240,
     "Profile settings and tutorial lessons."),
    ("falloutshelter", "fallout-shelter", "Fallout Shelter", "Vault1.sav", r"%LOCALAPPDATA%\FalloutShelter", 588430,
 "Dwellers, rooms, resources, storage, recipes and quests."),
    ("subnautica", "subnautica", "Subnautica", "slot0000 folder", r"<game folder>\SNAppData\SavedGames", 264710,
 "Inventory, storage, vehicles, bases, blueprints and story goals."),
    ("shadowtombraider", "shadow-of-the-tomb-raider", "Shadow of the Tomb Raider", "saveN.dat", r"Documents\Shadow of the Tomb Raider", 750920,
     "Completion, collectibles by region and objective counts."),
    ("ck2", "crusader-kings-2", "Crusader Kings II", "*.ck2", r"Documents\Paradox Interactive\Crusader Kings II\save games", 203770,
     "Ruler, dynasty, realm, family, wars, economy and history."),
    ("masseffect3", "mass-effect-3", "Mass Effect 3", "*.pcsav", r"Documents\BioWare\Mass Effect 3\Save", 1238020,
     "Character, powers, squad, weapons, war assets and plot choices, original and Legendary Edition."),
    ("masseffectcareer", "mass-effect-careers", "Mass Effect 1 and 2 careers", "*.pcsav", r"Documents\BioWare\Mass Effect Legendary Edition\Save", 1328670,
     "Character, squad, gear, resources and plot choices."),
    ("spaceflight", "spaceflight-simulator", "Spaceflight Simulator", "WorldState.txt (pick the world folder)", r"steamapps\common\Spaceflight Simulator\Spaceflight Simulator Game\Saving\Worlds", 1718870,
     "Rockets, parts, astronauts, challenges, milestones and blueprints."),
    ("survivingmars", "surviving-mars", "Surviving Mars", "*.savegame.sav", r"%APPDATA%\Surviving Mars", 464920,
     "Colony, research, buildings, resources and colonists."),
    ("beyondallreason", "beyond-all-reason", "Beyond All Reason", "*.sdfz", r"%LOCALAPPDATA%\Programs\Beyond-All-Reason\data\demos", None,
     "Replay summary: teams, winner, economy and combat statistics."),
    ("cs2", "counter-strike-2", "Counter-Strike 2", "cs2_user_convars.vcfg", r"Steam\userdata\<id>\730\remote", 730,
     "Settings and key bindings; progress is kept on Valve's servers."),
    ("crossout", "crossout", "Crossout", "user_config.xml", r"Documents\My Games\Crossout", 386180,
     "Settings and bindings; progress is kept on the game's servers."),
    ("warframe", "warframe", "Warframe", "EE.cfg", r"%LOCALAPPDATA%\Warframe", 230410,
     "Settings and key bindings; progress is kept on the game's servers."),
    ("celltosingularity", "cell-to-singularity", "Cell to Singularity", "savedGames.gd", r"Android\data\com.computerlunch.evolution\files", None,
     "The Android save, copied off the phone."),
    ("unciv", "unciv", "Unciv", "a file in SaveFiles", r"Android\data\com.unciv.app\files\SaveFiles", None,
     "Plain and compressed saves."),
    ("game2048", "2048", "2048", "gameData (cloud copy)", r"Play Games cloud save", None,
     "A Play Games cloud save, from Google Takeout."),
    ("plagueinc", "plague-inc", "Plague Inc.", "plague_save (cloud copy)", r"Play Games cloud save", None,
     "A Play Games cloud save, from Google Takeout."),
    ("bioinc", "bio-inc", "Bio Inc.", "BioInc (cloud copy)", r"Play Games cloud save", None,
     "A Play Games cloud save, from Google Takeout."),
    ("cuttheropemagic", "cut-the-rope-magic", "Cut the Rope: Magic", "0 (cloud copy)", r"Play Games cloud save", None,
     "A Play Games cloud save, from Google Takeout."),
    ("deadeffect2", "dead-effect-2", "Dead Effect 2", "cloudsave_N (cloud copy)", r"Play Games cloud save", None,
     "A Play Games cloud save, from Google Takeout."),
    ("playgames", "google-play-games", "Google Play Games profile", "Games folder of a Takeout", r"Takeout\Google Play Games Services\Games", None,
     "Pick the Games folder from your Google Takeout."),
]
LOCAL_ONLY = {"eu4_tokens.json", "factorio.json", "frostpunk_names.json", "lol.json", "falloutshelter.json", "subnautica.json", "masseffect.json", "ck2_names.json"}  # name tables built from a player's own game files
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


def library_app():
    """The one page for the library readers: their Python files plus the list the page loads."""
    src, dst = ROOT / "games" / "library", DIST / "apps" / "library"
    files = ["save_to_md.py"] + sorted(
        p.relative_to(src).as_posix()
        for pattern in ("lib/*.py", "readers/*.py", "db/*.json")
        for p in src.glob(pattern)
        if p.name not in LOCAL_ONLY
    )
    for f in files:
        (dst / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(src / f, dst / f)
    shutil.copy(src / "web" / "index.html", dst / "index.html")
    games = {g[0]: g[2] for g in LIBRARY}
    (dst / "files.json").write_text(json.dumps({"games": games, "files": files}))


def game_page(g, app=None):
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
    app = app or f"/apps/{fam}/"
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
    library_app()
    games = [(g, None) for g in GAMES] + [
        ((slug, name, "library", fname, win, appid, note), f"/apps/library/?game={key}")
        for key, slug, name, fname, win, appid, note in LIBRARY
    ]
    urls = [BASE + "/"] + [game_page(g, app) for g, app in games]
    items = "".join(
        f'<li><a href="/{g[0]}/">{e(g[1])}</a>: {e(g[6])}</li>' for g, _ in games
    )
    page(
        "",
        "Save file analyzer for FromSoftware games, Skyrim, Minecraft, Terraria and more",
        "Read a game save file in your browser: Dark Souls, Elden Ring, Sekiro, Bloodborne, The Witcher, Skyrim, Minecraft, Terraria, Factorio and more. Nothing is uploaded.",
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
