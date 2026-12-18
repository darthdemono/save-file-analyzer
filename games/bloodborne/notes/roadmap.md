# Roadmap against sl2-analyzer

Each feature of `~/Code/sl2-analyzer`, and where Bloodborne stands. "Blocked" means the save fields are not decoded yet, so there is nothing to show; the blocker is the format reader, not the UI.

| sl2-analyzer feature | Bloodborne | Notes |
|---|---|---|
| Markdown report for one save | done | name, level, stats, health, stamina, echoes, insight |
| JSON output + `schema.json` | done | `tools/gen_schema.py`, `tests/test_schema_validate.py` |
| Combined history of a folder | done | folds identical copies, reports a stat that drops |
| `--validate` ("does this save add up") | done | level rule, stat range, name, health |
| Tests on real saves | done | level = stat sum - 50 on every snapshot |
| Browser app + parity gate (`app/*.js`, `tools/parity.mjs`) | done | page, JS port of the reader, renderer and history; parity on 130 real saves; checked in headless Chromium at phone width |
| Derived stats (HP, stamina, damage from attributes) | partial | health and stamina are read from the save and proved to be a function of vigor and endurance alone (test on real saves); damage and attack rating formulas still need the game's param tables |
| Inventory, storage, key items | done | named from the game's own message files; equipped gear not yet |
| Gems and runes, gem slots | done | shape, effects named from the game, which weapon or armor each is fitted to |
| Equipped gear | done | worn weapons (stored order) and armor |
| Bosses defeated | done | 22 flags read; 11 confirmed on 10-12-2026 (each turns on in exactly one snapshot and never clears across 76 distinct saves: Father Gascoigne, Blood Starved Beast, Vicar Amelia, Cleric Beast, Witch of Hemwick, Dark Beast Paarl, Shadow of Yharnam, Rom, Amygdala, Celestial Emissary, Ebrietas); the other 11 not yet seen |
| Lanterns (lamps) lit | done | 53 lamps from the game's text, read through the event flag store (`bloodborne/flags.py`), checked against boss offsets |
| Gates (doors, levers, elevators, ladders), NPC quest steps, cutscenes, key events | done, partly named | 407 gate flags by area with the game's own event names (EMELD, put into English by hand), four NPC blocks with the meanings the engine notes give, 24 cutscene flags, 55 key-event flags; counts grow monotonically across 38 real snapshots (gates 21 to 58, NPC flags 38 to 87). A gate event's name is generic ("door opened"), so a named door or shortcut is not possible from the game files alone |
| Chalice dungeons | fixed done, root partly | the ten fixed dungeons name layer bosses and every treasure from the game files (`db_bb/chalice_fixed.json`); root chalices (random layout) are counted per flag type, and when the altar glyph is in the community catalogue (`db_bb/glyph_bosses.json`, `tools/gen_glyphs.py`) its boss lineup is named and the layer boss flags are read; the combined history lists every chalice boss seen defeated in any snapshot (Python and web port agree, checked with `tools/parity.mjs`) |
| Item pickups (1,287 flags) | ids known, names not | needs ItemLotParam rows |
| Play time, deaths, NG cycle | done | play time also exposes restored saves in the history |
| Map position | blocked | searched for float triples relative to the file start, the username and the aob marker on 76 snapshots: none; only the loaded map id is stored in a findable place |
| Item names from the game's own files (`tools/gamefiles.py`) | done | goods, weapons, armor; origin names and gem effects still to do |
| Progress inference with "a floor" wording | blocked | needs flags |
| Timeline charts | done | two Mermaid line charts in the combined report (level, and bosses with lamps, against play time), identical in the Python and browser renderers |
| Owner account check | not applicable | a PS4 save is bound to an account id, but the decrypted bbport files carry none |
| Save editing (steam id swap, slot clearing) | not applicable | BB-Recover and BB-Save in the pwsh profile cover safe restore; writing stats is out of scope |

## What is left

The stream is read by anchors, not parsed end to end, and that works for everything above. Still open, in order of value: equipped gear and gems (the 60-byte equipment blocks and 40-byte gem records), lanterns and other event flags (find them by diffing snapshots taken around one event, as the boss flags will be confirmed), map position, appearance and origin names, then the service worker / install manifest the sibling apps have, and the timeline chart.
