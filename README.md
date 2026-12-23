# Save File Analyzer

Read a game save file in the browser or from the command line. Nothing is uploaded, nothing is written back.

Live at https://savefileanalyzer.darthdemono.com/

| Game family | Folder | Games |
|---|---|---|
| FromSoftware `.sl2` | `games/fromsoftware` | Dark Souls (PtDE, Remastered), Dark Souls II (vanilla, SotFS), Dark Souls III, Elden Ring, Elden Ring Nightreign, Sekiro |
| Bloodborne | `games/bloodborne` | Bloodborne (decrypted PS4 saves) |
| Satisfactory | `games/satisfactory` | Satisfactory `.sav` |
| The Witcher | `games/witcher` | The Witcher `.TheWitcherSave` |
| More games | `games/library` | Skyrim, Terraria, Factorio, Minecraft Java, Civilization VI, Europa Universalis IV, Victoria 3, Subnautica 2, Manor Lords, Frostpunk, Anno 1404, Banished, GTA Vice City, Rebel Galaxy, Offworld Trading Company, Tomb Raider, Phasmophobia, Mass Effect Legendary Edition |

Each of the first four folders is a self-contained reader (Python CLI, browser port, parity gate, tests) with its own README. `games/library` shares one CLI and one browser page that runs the Python itself. Run a game's tests from inside its folder: `python3 -m unittest discover -s tests`.

`python3 tools/build_site.py` writes the whole site to `dist/`: one landing page per game (`/dark-souls-3/`, `/sekiro/`, ...) and one app per family (`/apps/<family>/`). The Pages workflow runs it on every push to main.

This repository began as sl2-analyzer. The Bloodborne, Satisfactory and Witcher analyzers were merged in with their full history.

Apache 2.0, see `LICENSE` and `NOTICE`.
