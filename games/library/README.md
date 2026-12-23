# More games

One reader per game in `readers/`, sharing one command line and one browser page. It reads saves and never writes to them.

```
python3 save_to_md.py <game>                      # newest save found on this machine
python3 save_to_md.py <game> FILE [-o out.md]     # one save (out.json writes JSON)
python3 save_to_md.py <game> FOLDER... [-o ...]   # every save under the folders, as one history
python3 save_to_md.py <game> --publish DIR        # <game>_playthrough.md and (combined).md
```

Python 3.14 standard library, plus `cryptography` for Terraria characters and Phasmophobia, and optionally `pyooz` for the Subnautica 2 world. Tests: `python3 -m unittest discover -s tests`. They read your own saves where a game's saves are on the machine and skip it otherwise.

| Game | `<game>` | Save file | Read | Not read |
|---|---|---|---|---|
| Skyrim LE and SE | `skyrim` | `.ess` | Character, skills, general statistics, plugins and the other header and global data | Levels gained in play on the character record, most change forms |
| Terraria, tModLoader | `terraria` | `.plr` `.wld` `.tplr` `.twld` | Characters with inventory; worlds with progress, chests and NPCs | Tile map contents |
| Factorio | `factorio` | save `.zip` | Play time, research and queue, science and production totals, things placed and lost, enemies killed, evolution, Milestones mod goals, mods and settings | Positions of entities, inventories, other planets' statistics, power and pollution history, achievements |
| Minecraft Java | `minecraft` | world folder | World, players, inventory, statistics, advancements | Chunk contents and mod-specific data |
| Civilization VI | `civ6` | `.Civ6Save` | Setup, mods, every civilization and city (citizens, buildings, wonders), research, government, units, city-state envoys, wars, great people, historic moments, per-turn history since turn 1, map | Current production, per-city yields, religion followers, loyalty, unit experience |
| Europa Universalis IV | `eu4` | `.eu4` | Countries, economy, armies, provinces, wars | Binary saves need a token table built from your own saves |
| Victoria 3 | `victoria3` | `.v3` | Country, world ranking, population by profession, culture, religion, acceptance and state, industry, politics, technology, military, diplomacy, twenty largest economies | Treasury and debt, budget, market prices, characters |
| Subnautica 2 | `subnautica2` | `.sav` | Depth, vitals, abilities, equipment, inventory and storage, scans, base pieces, vehicles, story goals, markers, play log. World needs the optional `pyooz` package | Recipe list, exact play time |
| Manor Lords | `manorlords` | `.sav` | Every stored value | Town saves are untested: only a settings save was available |
| Frostpunk | `frostpunk` | `.save` | Scenario, day, society, resources, buildings, laws | Names need a table built from your install |
| Anno 1404, Venice | `anno1404` | `.sww` | Players, islands, population, buildings, stocks | Terrain, walking units, opponent planning |
| Banished | `banished` | `.sav` | Town, citizens, buildings, stocks, weather | Terrain, sound and animation state |
| GTA Vice City | `gtavc` | `GTAVCsfN.b` | Completion checklist (done and to go), statistics, weapons, garages, gangs | Script state |
| Rebel Galaxy | `rebelgalaxy` | `.zbs` | Ship, weapons, credits, contracts sorted by kind with rewards, sectors, stations by type, ships by maker | Cargo, upgrades, faction standing |
| Offworld Trading Company | `offworld` | `SaveGame.bin` and profile files | Setup, names, statistics, scenarios, replays | Money, stockpiles and buildings |
| Tomb Raider (2013) | `tombraider` | `saveN.dat`, `lastcamp.dat` | Completion, play time, area, weapons and ammunition, the 40 weapon upgrades, rope ascender, story objectives passed | Skills, relics, documents, GPS caches, challenges, tombs, camps; objective names |
| Phasmophobia | `phasmophobia` | `SaveFile.txt` | Level, money, statistics, ghosts, equipment, loadouts | Map names (numbers only); other players' names are left out on purpose |
| Mass Effect Legendary Edition | `masseffect` | `GamerProfile.pcsav` | Mass Effect 1 local profile | Career saves: none were available |
| League of Legends | `leagueoflegends` | `.rofl` replays | Results, champions, KDA, farm, gold, damage, vision, builds, runes, pings, records, every scoreboard. Other players by champion only | The play-by-play in the replay, queue and map |
| Among Us | `amongus` | `settings.amogus` | Every setting | Levels, statistics and cosmetics are on the game's servers |
| Far Cry 3 | `farcry3` | `GamerProfile.xml` | Settings and tutorial lessons; account entries are left out | Campaign saves: none were available |

## Name tables

`python3 tools/lol_names.py [version]` downloads champion, item, spell and rune names from Riot's Data Dragon into `db/lol.json`, which is not committed; without it League items show as numbers.

`db/` holds tables the readers need, each built by a script in `tools/`. `eu4_tokens.json`, `frostpunk_names.json` and `factorio.json` come out of your own saves and install, so they are not committed; the readers work without them. `python3 tools/factorio_names.py <Factorio>/data <mod zips folder>` builds the Factorio one.

## Browser page

`web/index.html` runs these same Python files through [Pyodide](https://pyodide.org/) 314.0.8. `tools/build_site.py` puts it at `/apps/library/`. Unlike the other family pages it fetches Python from the jsDelivr CDN on first load; save files still stay in the tab.

Format sources are in [notes/format.md](notes/format.md).
