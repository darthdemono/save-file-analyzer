"""db_bb/weapons.json: per weapon row id (the save's weapon id plus 100 per upgrade level, plus 10,000 Uncanny or 20,000 Lost)
[physical attack, Strength needed, Skill needed, durability], from the game's EquipParamWeapon (run tools/params.py first):
    python3 tools/gen_weapons.py <params json dir> db_bb"""
import json
import sys
from pathlib import Path


def main(src: Path, dest: Path):
    rows = json.loads((src / "EquipParamWeapon.json").read_text(encoding="utf-8"))
    out = {k: [v["attackBasePhysics"], v["properStrength"], v["properAgility"], v["durabilityMax"]] for k, v in rows.items() if v["attackBasePhysics"] or v["properStrength"]}
    (dest / "weapons.json").write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    print(len(out), "weapon rows")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
