# Where the format facts came from

Every field was checked against real saves. Public projects and wikis were used as documentation; no code was copied.

| Game | Source | Licence | Used for |
|---|---|---|---|
| Skyrim | [UESP, Save File Format](https://en.uesp.net/wiki/Skyrim_Mod:Save_File_Format) | site content | Header, global data and record layout |
| Skyrim | [UESP wiki](https://en.uesp.net/wiki/Skyrim:Skyrim) | CC BY-SA 2.5 | `db/skyrim_names.json` (names by FormID) |
| Skyrim | [richardthe3rd/skyrim-save-explorer](https://github.com/richardthe3rd/skyrim-save-explorer) | MIT | Documentation only: player change form layout |
| Terraria | [Official Terraria wiki](https://terraria.wiki.gg/) data modules | CC BY-NC-SA 4.0 | `db/terraria.json` (item and NPC names) |
| Civilization VI | [pydt/civ6-save-parser](https://github.com/pydt/civ6-save-parser) | MIT | Header chunk layout |
| Civilization VI | [callanriggs/civ6-chronicle](https://github.com/callanriggs/civ6-chronicle) | MIT | Game-state layouts (moments, statistics history); `db/civ6.json` names, built by `tools/civ6_names.py` |
| Civilization VI | [SamuelH91/Civ6EGRM](https://github.com/SamuelH91/Civ6EGRM) | MIT | Tile records, city register, war records (as documented by civ6-chronicle) |
| Civilization VI | [bestander/civ6-savegame-parser](https://github.com/bestander/civ6-savegame-parser) | none stated | Facts only: player research and policy tables, city header, unit record, diplomacy blocks, envoys |
| Civilization VI | [Civilization Wiki](https://civilization.fandom.com/wiki/List_of_wonders_in_Civ6) | CC BY-SA | Wonders and natural wonders added by DLC (names only) |
| Frostpunk | [Mystik738/frostract](https://github.com/Mystik738/frostract) | MIT | Game archive layout, for the name table tool |
| Anno 1404 | [NiHoel/Anno1404UXEnhancer](https://github.com/NiHoel/Anno1404UXEnhancer) | Apache-2.0 | `db/anno1404.json` (names by GUID) |
| Banished | [tanepiper/unbanished](https://github.com/tanepiper/unbanished) | Apache-2.0 | `db/banished_schema.json` (object layouts) |
| GTA Vice City | GTAMods wiki, "Saves (GTA VC)"; GTA Connected wiki | site content | Block layout and name tables |
| Tomb Raider | [asilz/TombRaiderSaveEditor](https://github.com/asilz/TombRaiderSaveEditor) | none stated | Facts only: header, chunk framing and ids, objective states (written for the sequel; block 17 holds the objectives in this game, block 15 the player data) |
| Tomb Raider | [DnitCopilot/Arsenal-TR2013](https://github.com/DnitCopilot/Arsenal-TR2013) | none stated | Facts only: inventory and ammunition offsets, item ids, weapon and upgrade names, upgrade flags and counters |
| Phasmophobia | Community save editors | | The game's Easy Save 3 password; ghost order read from the game's own metadata |

Factorio, Minecraft (NBT is long documented on the Minecraft wiki), EU4, Victoria 3, Subnautica 2, Manor Lords, Rebel Galaxy, Offworld Trading Company and Mass Effect were worked out from the save files themselves and, for Unreal saves, the engine's GVAS layout.

## Civilization VI game state

Every type is `~crc32(name)` (CRC-32 without the final complement). Checked on 73 saves of this machine:

- Tables are `u32 n` then `n` entries of `(hash, value)`; their order is the game's database row order under that save's DLC, which is why row numbers in historic moments are resolved from the save itself.
- Player objects come in slot order, with 62 (Free Cities) and 63 (Barbarians) after the first ten. Per player: three tech flag tables (researched, eureka, a third not used) and one progress table (×256), two civic flag tables and one progress table, treasury at researched-table + 1410.
- City header: `id, x, y, owner, founder, founder, -1, id, population`, accepted only when the tile at x,y belongs to the owner.
- Inferred: suzerain (from envoy counts), eliminated (a civilization with no city after turn 30).
- Older autosaves of one game were compared turn by turn: research, cities and score move together with the game's own per-turn figures.

## Factorio map data

No public description of the 2.0 map format was used: everything here comes from comparing 13 saves of one 2.0.76 map. `level.dat0`, `level.dat1`, ... are zlib streams of 1 MiB each; joined in numeric order they are one stream. Counts marked "short" are one byte, or `255` and a `u32`.

- **Id tables**, near the start: per base category a count of prototype types, then per type its name, a count and `(name, id)` pairs. The width of counts and ids (1, 2 or 4 bytes) is fixed per category. This maps every number below to a prototype name.
- **Play time**: the tick count as `u64`, three times in a row, just before the map generator settings. Autosaves five minutes apart differ by exactly 18,000.
- **Seed**: the `u32` before the default map width and height (2,000,000 twice).
- **Force records** start `u8 index, name` (1 player, 2 enemy, 3 neutral), then `u8 0, u16 surfaces` and per surface `u16` index and six `f64`: evolution, its pollution share, unused, time share, unused, nest share. Checked against `time x 0.000004` per second and `0.002` per nest killed.
- **Research** (in the force): `u16 technologies+1`, then per technology in id order `1, 0, u8 levels finished, u8 has trigger progress`, and when set 6 bytes (craft triggers: `u16`, `u32` crafted) or 2 (other triggers). Then `u8 1, f64, f64 progress, u8, u16 current, u16 previous, u32 queue length, u16...`.
- **Statistics** (in the force): after each statistic's history samples come two counted maps, what was gained and what was spent. Items and entities are `u16 id, u8 quality, u64`; fluids are `u16 id, f64`. The order is items (made, used), fluids, kills (killed, lost), builds (placed, picked up). Checked: every total only grows across the saves, and the Milestones mod's thresholds agree with the item totals.

Not read: entities and their positions, inventories, characters, electric network and pollution statistics, achievement state, and statistics of any surface besides the first.

## Victoria 3 (.v3)

Header line, then an uncompressed metadata block, then a zip whose "gamestate" member is the binary save. Field names are
numbers. 64-bit fixed-point values are hundred-thousandths (EU4 uses 1/32768); head counts are stored unscaled, so
multiply back. Record databases sit under field 05AB of each manager. Identified from values in 1.8.7 saves:
pops 3160 (workforce 2FD5, dependents 573A, profession 00E1, state 2819, wealth 5459, literate 573B, acceptance 57B8),
buildings 337C (state 01B7, level 3A52, production methods 5925), interest groups 30A6 (clout 4F3A, approval 52DD),
country series 3F16 GDP, 2939 prestige, 4F2F standard of living, 2FA7 literacy (inferred), one value a week.
Checks used: pop sum against the country population totals, pop averages against the recorded series.

## Subnautica 2 world (.sav slot)

The slot is GVAS; its byte arrays hold Unreal compressed archives (tag C1 83 2A 9E, Oodle Kraken, unpacked with the
optional pyooz package). Each document starts with a 4-byte length, then a control byte, then tagged properties.
World documents have SaveData (GUID to buffer) and Records (actor class and the GUIDs of its saved components);
joining them gives the class that owns every buffer. The slot keeps more than one world; the one with the latest
LastModified is read. Positions are centimetres, so depth is -Z / 100.

## League of Legends `.rofl`

Starts `RIOT` then `02 00`. Byte 14 is the length of the game version string that follows. The play-by-play chunks are compressed and not read. Near the end sits a JSON object with `gameLength` (milliseconds) and `statsJson`, itself a JSON string holding one object per player with about 340 string values. Bots have an empty `PUUID` and `SUMMONER_ID` -1. Worked out from the owner's own replays, patches 16.4 and 16.5.

## Among Us and Far Cry 3

Plain JSON (`settings.amogus`) and XML (`GamerProfile.xml`, `TutorialProfile.xml`). The host option blocks in Among Us are base64 binary and are not decoded.

## Fallout Shelter and Subnautica

- **Fallout Shelter**: base64 text around AES-256-CBC JSON with the game's fixed key and IV, as in [dneverson/fallout-shelter-save-editor](https://github.com/dneverson/fallout-shelter-save-editor) (MIT). `survivalW` lists are one flag letter plus the item's code.
- **Subnautica**: protobuf-net records, each length-prefixed: object header, component count, then name and message per component. Field numbers follow the game's `ProtoMember` attributes, checked on two slots. Base cell counts follow `Base.CellType`; the taken cells add up to each piece's footprint. Child transforms are local and are carried up through parents for depth. Names: [Nautilus](https://github.com/SubnauticaModding/Nautilus) (GPL-3.0), [Subnautica_Autosplitter](https://github.com/Sprinter31/Subnautica_Autosplitter) (MIT), [universal-save-editor](https://github.com/Lucasifium/universal-save-editor) (GPL-3.0), used to build a local table only.
- Save locations: [PCGamingWiki](https://www.pcgamingwiki.com/).

## Shadow of the Tomb Raider (saveN.dat)

A zlib stream of exactly 4 MiB. Header: clock at 8 (year, ms, month, weekday, day, h, m, s), play seconds 24,
region hash 28, percent (float) 40, difficulty 48. A size word at 49104 (low 24 bits), then blocks whose head is
kind | (size << 6). Header and framing follow asilz/TombRaiderSaveEditor (Rise; facts only).
Block 15 objectives: count at 16, 28-byte entries from 24, state in the second word. Block 16: region count at
33896, 272-byte records; word 1 region hash, words 11-30 found, 31-50 total. Block 17: 1024 trait flags at 32.
Identified from public saves (amar-fayaz/sottr-saves, dixiedream/sottr) and matched to the per-region lists of
PowerPyx, TheGamer and IGN. Challenge tombs are matched by their total only.
- https://www.powerpyx.com/shadow-of-the-tomb-raider-collectible-locations-100-maps/
- https://www.powerpyx.com/shadow-of-the-tomb-raider-archivist-maps-explorer-backpacks-locations/
- https://www.thegamer.com/shadow-of-the-tomb-raider-all-explorer-backpacks-archivist-maps-locations/
- https://www.ign.com/wikis/shadow-of-the-tomb-raider/Collectibles

## Crusader Kings II (.ck2)

Clausewitz text starting CK2txt, usually inside a zip; read with lib/paradox.py. CK2bin (ironman) is refused.
Sections used: player, dynasties, character, title, provinces, active_war, active_plot, active_faction,
relation, society, artifacts, nomad, character_history. Trait numbers are positions in the game's trait files
(tools/ck2_names.py). Worked out from two public saves (HeBaSoft/CK2Parser, MIT; maxortner01/ck2-Save-Parser).

## Mass Effect careers (.pcsav)

Unreal archive, version 59 for Mass Effect 3 (original and Legendary), 29 and 30 for Mass Effect 2 (original, Legendary), with a trailing non-reflected CRC32. Mass Effect 1 Legendary careers start with magic C1 83 2A 9E and hold zlib chunks. Field order from KarlitosVII/trilogy-save-editor (CeCILL 2.1) and gibbed/Gibbed.MassEffect3 (zlib). Plot and item names come from the former's databases and are built locally, not committed.

## Spaceflight Simulator

One folder per world of JSON text files (WorldState, Rockets, Astronauts, progress and blueprint files). Worked out from public world folders.

## Surviving Mars (.savegame.sav)

A "BPUL" pack with savegame_metadata (a Lua table), persist and a screenshot. persist is wrapped in ZSTD or LZ4 chunks, and the script state follows the first "LUA\0". Container and value encoding from rako233/SurvivingMarsEditor (MIT); field names from HaemimontGames/SurvivingMars. Not yet tried on a real save.

## Beyond All Reason (.sdfz)

A gzipped Recoil demo file, version 5: header, start script, command stream, winning ally teams, player statistics, team statistics. Layout from rts/System/LoadSave/demofile.h and DemoRecorder.cpp in beyond-all-reason/RecoilEngine.

## Online games

CS2 convar files are Valve KeyValues, Crossout configs are XML and Warframe's EE.cfg is an INI-like file with nested binding blocks. They hold settings only.

## Cell to Singularity

`savedGames.gd` is a .NET BinaryFormatter stream (published as [MS-NRBF]) holding one `SaveFile` object: dictionaries of
string variables (`customVars`), tree nodes (`metaVars`, `mainItems`, `dinoItems`, `beyondItems`, `eventItems`) and lists of
ranks with their missions. `lib/nrbf.py` reads the records into plain dictionaries and instantiates nothing.

## Unciv

JSON, either plain or gzip then base64. The ranking history letters are `RankingType.idForSerialization` in the game's source.

## Far Cry 3 campaign saves (not read)

From public sample saves: a 552 byte Uplay header (length 0x224, then a UTF-16 timestamp), the bytes `CC DD EE FF`, then
data encrypted in 8 byte blocks with no chaining, so equal plaintext blocks give equal ciphertext. The key is not known here.

## Play Games cloud saves (Google Takeout)

`Google Play Games Services/Games/<game>/Saved Games/<slot>/Data.bin`, with the last-modified time in `Metadata.html`.
The bytes are whatever the game wrote: 2048 and Cell to Singularity a .NET stream, Dead Effect 2 UTF-16 JSON, Plague Inc.
JSON preferences, Bio Inc. AMF3 sections holding nested AMF3 (`lib/amf3.py`), Cut the Rope: Magic a Java `TreeMap`
(`lib/javaser.py`, no class is loaded), Fallout Shelter the same encrypted text as its `.sav` (`.sv2`).

## EU4 campaign history (lib/eu4_timeline.py)

Verified on real binary saves and against the open-source `eu4save` crate (rakaly/jomini, MIT) and PDX Tools.
- Country `history`: `changed_tag_from` (binary 0x2d1f) marks a tag switch; on the start date it is a custom nation's placeholder.
- `nation_size_statistics`, `income_statistics`, `score_statistics` (points, not places), `inflation_statistics`: `ledger_data` = {name, data: {year: value}}.
- Province `history` dated `owner` entries give the map over time. Console and release changes may leave none.
- Wars: `outcome` 1 white peace, 2 attacker won, 3 defender won. Battle `result` yes = attacker won.
- `losses.members`: 7 unit types (infantry, cavalry, artillery, heavy, light, galley, transport) x 3 (battle, attrition, other).
- `ledger` arrays: 19 income and 38 expense slots, order as in `eu4_timeline.py`.

## EU4 diplomacy, trade and estates (lib/eu4_world.py, lib/eu4_loc.py)

- Top level `diplomacy`: one block per relation (`first`, `second`, `start_date`, maybe `end_date`); ended links stay in the file.
- Top level `trade`: one `node` per trade node, keyed inside by country tag. An entry with `type` 1 earns by steering (inferred).
- Country `estate`, `loan`, `active_policy`, `rival` blocks. Names come from the game install's `localisation` folder.

## EU4 binary field names (tools/eu4_tokens.py)

Ids are learned from your own saves in three passes: aligning whole trees, then matching the same country, trade node
or relation in a text and a binary save (country histories also name values, such as governments), then telling relation kinds apart by their fields and how common they are.
No single pass is enough: the first guesses some names wrong, and the second may take them back.
