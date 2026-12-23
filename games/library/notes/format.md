# Where the format facts came from

Every field was checked against real saves. Public projects and wikis were used as documentation; no code was copied.

| Game | Source | Licence | Used for |
|---|---|---|---|
| Skyrim | [UESP, Save File Format](https://en.uesp.net/wiki/Skyrim_Mod:Save_File_Format) | site content | Header, global data and record layout |
| Terraria | [Official Terraria wiki](https://terraria.wiki.gg/) data modules | CC BY-NC-SA 4.0 | `db/terraria.json` (item and NPC names) |
| Civilization VI | [pydt/civ6-save-parser](https://github.com/pydt/civ6-save-parser) | MIT | Chunk layout |
| Frostpunk | [Mystik738/frostract](https://github.com/Mystik738/frostract) | MIT | Game archive layout, for the name table tool |
| Anno 1404 | [NiHoel/Anno1404UXEnhancer](https://github.com/NiHoel/Anno1404UXEnhancer) | Apache-2.0 | `db/anno1404.json` (names by GUID) |
| Banished | [tanepiper/unbanished](https://github.com/tanepiper/unbanished) | Apache-2.0 | `db/banished_schema.json` (object layouts) |
| GTA Vice City | GTAMods wiki, "Saves (GTA VC)"; GTA Connected wiki | site content | Block layout and name tables |
| Tomb Raider | [asilz/TombRaiderSaveEditor](https://github.com/asilz/TombRaiderSaveEditor) | none stated | Facts only: header, chunk framing and ids, objective states (written for the sequel; block 17 holds the objectives in this game, block 15 the player data) |
| Tomb Raider | [DnitCopilot/Arsenal-TR2013](https://github.com/DnitCopilot/Arsenal-TR2013) | none stated | Facts only: inventory and ammunition offsets, item ids, weapon and upgrade names, upgrade flags and counters |
| Phasmophobia | Community save editors | | The game's Easy Save 3 password; ghost order read from the game's own metadata |

Factorio, Minecraft (NBT is long documented on the Minecraft wiki), EU4, Victoria 3, Subnautica 2, Manor Lords, Rebel Galaxy, Offworld Trading Company and Mass Effect were worked out from the save files themselves and, for Unreal saves, the engine's GVAS layout.
