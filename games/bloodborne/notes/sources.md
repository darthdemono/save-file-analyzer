# Bloodborne data sources

Every source found for Bloodborne save and game data, what this project took from it, and what it did not. Checked 02-12-2026.

## Used

| Source | What it holds | What was taken | Terms |
|---|---|---|---|
| The owner's own install (`CUSA00900/dvdroot_ps4`, 1.09) | the game's files | `gameparam.parambnd.dcx` read by `tools/params.py` (65 param tables decoded), item and event text by `tools/gamefiles.py`; generated into `db_bb/` (names, lamps, gem effects, world, **pickups**) | own copy; nothing from the game is committed except these derived tables |
| soulsmods/Paramdex, `BB/Defs` | paramdef XML, the game's own field layouts | row layout for every table | open source on GitHub; read as data, not copied into the repo |
| Openborne/data | plain-text param and text dumps of an older game version | cross-check only: 1.24 million field values compared with the decoder, 98 percent equal; the tables differ because the dump is an older patch (6,809 item lots against 9,706 here) | none stated; not redistributed |
| hazeyxd23/bloodborne_pc_windows_port (`docs/party/event_flags.md`, `party_flags.inc`) | event flag store layout and per-category flag lists | flag layout, lamp, gate, NPC and cutscene ids (`db_bb/world.json`) | read as documentation, see `format.md` |
| Noxde/Bloodborne-save-editor (GPL-3.0) | save offsets, boss table | anchor chain and boss flag offsets (facts about the format), no code | GPL, so no code copied |
| WerWolv/ImHex-Patterns `bloodborne_save.hexpat` | save structure | cross-check of the anchor chain | GPL-2.0, no code copied |
| Souls Modding Wiki, Bloodborne reference | param list and meanings, EMEVD notes | which tables hold chalice dungeons (`DungeonFeatureParam`, `DungeonSubFeatLotParam`, `HolygrailExParam`) | wiki, referenced only |

## Imported afterwards (02-12-2026)

- **Bloodborne Fandom wiki (CC BY-SA 3.0):** `tools/gen_wiki_chalices.py` reads the Chalice Dungeons category through the wiki API and writes `db_bb/chalice_dungeons.json`: 10 fixed dungeons, which chalices open them, the boss of each layer and each layer's loot. The report shows the dungeons for the chalices you hold. Attribution and page URLs are in the file. Root chalice layouts are random, so only the fixed dungeons are listed.
- **Weapons:** `tools/gen_weapons.py` writes `db_bb/weapons.json` from `EquipParamWeapon`: base physical attack at each upgrade level, Strength and Skill requirements. The report lists weapons carried with attack now, at +10, and whether your stats meet the requirements. Attribute scaling is not shown.

## Seen, not imported (and why)

| Source | Why not |
|---|---|
| Bloodborne Fandom wiki, prose pages (items, enemies, lore) | the param tables already hold the numbers and names; only the chalice dungeon pages were imported (above) |
| Fextralife Bloodborne wiki | restrictive terms; read for checking only |
| bloodborne-wiki.com chalice glyph lists, mgsdevwiki.com chalice pages | user-shared dungeon glyphs and ritual costs (for example Lower Loran, config 6520, 11,500 echoes); the ritual costs are already in `RitualRequiredMatParam` and `HolygrailExParam`; specific glyph layouts are player data, not game data |
| Trit0N10/bloodborne-save-editor-gems, JamesCicada/bb-tools, bloodborne-native/bloodborne-launcher | save editors and ID lists; the item ids are already named from the game's own text |
| yharnam-hunters.github.io Byrgenwerth | decompilation notes of the engine code, no game data |
| Reddit data mining threads, Nexus param merge mods | older or modified data than the own install |

## What the params added

- **Item pickups.** `ItemLotParam.getItemFlagId` gives 1,192 pickup flags (type 5); 791 are map pickups outside the chalice templates and are named here, `db_bb/pickups.json`. The report shows found against total per map and lists what is missing in the maps already visited. Checked on the live save: 247 of 791 found, all read from the flag store.
- **Fixed Chalice Dungeons.** The treasure lists come from the user's own `map/mapstudio/m29_BB_90_00` files and `ItemLotParam` (`tools/gen_chalice.py`, `db_bb/chalice_fixed.json`). The slot record layout that identifies the loaded dungeon is from hazeyxd23/bloodborne_pc_windows_port `docs/party/chalice.md`, read as documentation; the treasure numbering was derived here (`notes/format.md`).
- **Not yet used, decoded and waiting:** `HolygrailExParam` (43 chalice definitions, ritual level, required materials, sub-feature lots), `RitualRequiredMatParam`, `EquipParamWeapon` with `ReinforceParamWeapon` (attack rating and scaling per upgrade), `NpcParam` and `GameAreaParam` (boss souls), `ShopLineupParam` (shop stock), `CharaInitParam` (origins), `ReturnPointParam` (warp points). Regenerate with `python3 tools/params.py <dvdroot_ps4> <Paramdex>/BB/Defs <out>`.
