# Where the format facts came from

Every field was checked against real saves. Public projects and wikis were used as documentation; no code was copied.

| Game | Source | Licence | Used for |
|---|---|---|---|
| Skyrim | [UESP, Save File Format](https://en.uesp.net/wiki/Skyrim_Mod:Save_File_Format) | site content | Header, global data and record layout |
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
