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
| Skyrim LE and SE | `skyrim` | `.ess` | Character, inventory, attributes, skills and experience, perks, spells, general statistics, plugins and other global data | Quest and location names, running magic effects, script data |
| Terraria, tModLoader | `terraria` | `.plr` `.wld` `.tplr` `.twld` | Characters with inventory; worlds with progress, chests and NPCs | Tile map contents |
| Factorio | `factorio` | save `.zip` | Play time, research and queue, science and production totals, things placed and lost, enemies killed, evolution, Milestones mod goals, mods and settings, buildings standing, ores, enemies, chest and character inventories, electricity and pollution history | Earned achievements, contents of machines, belts and trains, blueprints |
| Minecraft Java | `minecraft` | world folder | World, players, inventory, statistics, advancements, and per dimension blocks, biomes, structures, containers, spawners, entities and signs | Mod-specific data, points of interest, maps and raids |
| Civilization VI | `civ6` | `.Civ6Save` | Setup, mods, every civilization and city (citizens, buildings, wonders), research, government, units, city-state envoys, wars, great people, historic moments, per-turn history since turn 1, map, unfinished buildings, unit list with position and damage, city production and queue, food, loyalty, religion followers, unit experience, great person points | Per-city yields, cost of units and buildings |
| Europa Universalis IV | `eu4` | `.eu4` | Countries, economy, armies, provinces, and the whole campaign history: yearly ranks, every territory change, wars, battles, casualties, rulers, ideas, spending, diplomacy, trade nodes, estates, loans; names from the game install when there is one, every regiment and ship with location and morale | Binary saves need a token table built from your own saves; a few ids no text save spells out stay unnamed |
| Victoria 3 | `victoria3` | `.v3` | Country, world ranking, population by profession, culture, religion, acceptance and state, industry, politics, technology, military, diplomacy, twenty largest economies, rulers, heirs, leaders and commanders | Treasury and debt, budget, market prices |
| Subnautica 2 | `subnautica2` | `.sav` | Depth, vitals, abilities, equipment, inventory and storage, scans, base pieces, vehicles, story goals, markers, play log. World needs the optional `pyooz` package, exact play time, deaths, unlocked recipes, event counters | Nothing known beyond display suffixes on some names |
| Manor Lords | `manorlords` | `.sav` | Every stored value | Town saves are untested: only a settings save was available |
| Frostpunk | `frostpunk` | `.save` | Scenario, day, society, resources, laws, every building, person and death | Props, street grid, per-person health timers, depot queues |
| Anno 1404, Venice | `anno1404` | `.sww` | Players, islands, population, buildings, stocks | Terrain, walking units, opponent planning |
| Banished | `banished` | `.sav` | Town, citizens, buildings, stocks, weather | Terrain, sound and animation state |
| GTA Vice City | `gtavc` | `GTAVCsfN.b` | Completion checklist (done and to go), statistics, weapons, garages, gangs | Script state |
| Rebel Galaxy | `rebelgalaxy` | `.zbs` | Whole save file: credits, hull and shields, cargo, fitted equipment, faction standing, missions with rewards and units, station mission boards, prices with history, shop lists, sectors, stations, every ship | Numbers with no known meaning |
| Offworld Trading Company | `offworld` | `SaveGame.bin` and profile files | Setup, names, statistics, scenarios, replays | Money, stockpiles and buildings |
| Tomb Raider (2013) | `tombraider` | `saveN.dat`, `lastcamp.dat` | Completion, play time, area, weapons and ammunition, the 40 weapon upgrades, rope ascender, story objectives passed | Skills, relics, documents, GPS caches, challenges, tombs, camps; objective names |
| Phasmophobia | `phasmophobia` | `SaveFile.txt` | Level, money, statistics, ghosts, equipment, loadouts | Map names (numbers only); other players' names are left out on purpose |
| Mass Effect Legendary Edition | `masseffect` | `GamerProfile.pcsav` | Mass Effect 1 local profile | Careers: see `masseffectcareer` and `masseffect3` |
| League of Legends | `leagueoflegends` | `.rofl` replays | Results, champions, KDA, farm, gold, damage, vision, builds, runes, pings, records, every scoreboard. Other players by champion only | The play-by-play in the replay, queue and map |
| Among Us | `amongus` | `settings.amogus` | Every setting, host and search options | Levels, statistics and cosmetics are on the game's servers, role settings |
| Far Cry 3 | `farcry3` | `GamerProfile.xml` | Settings and tutorial lessons; account entries are left out | Campaign saves are encrypted and not read |
| Fallout Shelter | `falloutshelter` | `Vault1.sav` | Dwellers with S.P.E.C.I.A.L., gear and pets, rooms, resources, storage, collection, recipes, quests, objectives, statistics. Names need the local names table, looks, ratings, quest history, wasteland teams, incidents, timers, training, crafting, family, decorations | Season pass, happiness modifier and raider number meanings, pregnancies |
| Subnautica | `subnautica` | slot folder (`gameinfo.json`, `.bin`) | Vitals, depth, inventory, equipment, containers, vehicles, base rooms and pieces, blueprints, scans, databank, story goals, beacons. Names need the local names table | World cells, walls and hatches, growth, reactors |
| Shadow of the Tomb Raider | `shadowtombraider` | `saveN.dat` | Completion, play time, place, ten kinds of collectible by region with what is left, objective counts, unlock flag count | Weapons, resources, outfits, and names of skills, collectibles and objectives |
| Crusader Kings II | `ck2` | `.ck2` | Ruler, traits, titles, claims, economy, army, provinces, vassals, council, family tree, house, wars, plots, artifacts, chronicle, largest realms. Trait and historical house names need a table from your install | Ironman saves, succession order, past wars |
| Mass Effect 3, original and Legendary | `masseffect3` | `.pcsav` | Class, level, powers, squad, weapons, resources, war assets, plot choices, codex, DLC | War asset names, unnamed plot flags, positions |
| Mass Effect 1 and 2 careers | `masseffectcareer` | `.pcsav` | Character, squad, inventory or weapons, resources, plot choices | ME1 map object states, unnamed plot flags and talents |
| Spaceflight Simulator | `spaceflight` | world folder (`WorldState.txt`) | Craft, parts, astronauts, challenges, milestones, flight events, blueprints | Game mode and difficulty numbers, other log kinds |
| Surviving Mars | `survivingmars` | `.savegame.sav` | Colony, research, milestones, buildings, resources, deposits, colonists (not yet tried on a real save) | Map grids and map objects |
| Beyond All Reason | `beyondallreason` | `.sdfz` replay | Map, teams, winner, economy, combat and input statistics, game options | Orders, build order, chat; player names are left out |
| Counter-Strike 2 | `cs2` | convar and key files | Every setting and changed key | Rank, matches and items are on Valve's servers |
| Crossout | `crossout` | `user_config.xml` | Every setting and binding | Vehicles and progress are on the game's servers |
| Warframe | `warframe` | `EE.cfg` | Settings and key bindings; account sections are left out | Mastery, gear and missions are on the game's servers |
| Cell to Singularity | `celltosingularity` | `savedGames.gd` (Android) | Play time, ascensions, every tree node owned, missions, milestones, achievements, balances | Display names of nodes; which currency each balance is |
| Unciv | `unciv` | files in `SaveFiles` | Cities and their buildings, units, research, policies, ranking history turn by turn | Map tiles |
| 2048 | `game2048` | gameData (cloud copy) | Scores per board size and the board in play | Nothing further in the file |
| Plague Inc. | `plagueinc` | plague_save (cloud copy) | Speed-run figures and modifiers | Per-disease campaign progress |
| Bio Inc. | `bioinc` | BioInc (cloud copy) | Every stage with stars and scores, the case in progress | Condition names beyond their ids |
| Cut the Rope: Magic | `cuttheropemagic` | 0 (cloud copy) | Games played, levels per box, achievements, counters | What the level status bits mean |
| Dead Effect 2 | `deadeffect2` | cloudsave_N (cloud copy) | Character, inventory, abilities, missions, combat statistics, side quests, conversations, data tablets | Item display names |
| Google Play Games profile | `playgames` | Games folder of a Takeout | Every game on the account: first and last played, achievements, scores, cloud saves | Game progress itself |

## Name tables

`python3 tools/lol_names.py [version]` downloads champion, item, spell and rune names from Riot's Data Dragon into `db/lol.json`, which is not committed; without it League items show as numbers.

`db/` holds tables the readers need, each built by a script in `tools/`. `eu4_tokens.json`, `frostpunk_names.json` and `factorio.json` come out of your own saves and install, so they are not committed; the readers work without them. `python3 tools/factorio_names.py <Factorio>/data <mod zips folder>` builds the Factorio one.

The other tools build the same kind of local table: `falloutshelter_names.py`, `subnautica_names.py`, `masseffect_db.py` and `ck2_names.py`. None of their output is committed; each tool explains its input at the top.

## Browser page

`web/index.html` runs these same Python files through [Pyodide](https://pyodide.org/) 314.0.8. `tools/build_site.py` puts it at `/apps/library/`. Unlike the other family pages it fetches Python from the jsDelivr CDN on first load; save files still stay in the tab.

Format sources are in [notes/format.md](notes/format.md).
