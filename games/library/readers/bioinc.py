"""Bio Inc.: AMF3 sections, each a nested AMF3 stream, as copied from Play Games cloud saves."""
from datetime import datetime

from lib import amf3
from lib.common import SaveError, blob, bullets, n, table
from lib.common import find as files

NAME = "Bio Inc."
SUFFIXES = (".bin",)
ROOTS = ("/mnt/*/Backup/Android/play-cloud/Bio Inc.",)


def find(roots):
    return [f for f in files(roots, SUFFIXES) if b"ShopManager" in blob(f)]


def when(ms):
    return datetime.fromtimestamp(ms / 1000).strftime("%d-%m-%Y %H:%M") if isinstance(ms, (int, float)) and ms > 0 else None


def read(path):
    top = amf3.load(blob(path))
    if not isinstance(top, dict) or "AllStageLevel" not in top:
        raise SaveError("not a Bio Inc. save")
    return {k: amf3.load(v) if isinstance(v, bytes) else v for k, v in top.items()}


def md(m):
    shop, settings, user = m.get("Shop") or {}, m.get("GameSettings") or {}, m.get("UserInfo") or {}
    stages = m.get("AllStageLevel") or []
    now = m.get("CurrentStageInfo") or {}
    L = [f"# {NAME}", "", "## At a glance", ""]
    L += bullets([("Installed", when(user.get("InstallDate"))), ("Last played", when(settings.get("LastGamePlayed"))),
                  ("Games played", settings.get("NumOfGamePlayed")), ("Coins", shop.get("TotalCurrentCoins")),
                  ("Stages unlocked", sum(1 for s in stages if s.get("StageUnlocked"))), ("Stars", sum(s.get("StageStarsAcquired") or 0 for s in stages)),
                  ("Coins earned in total", shop.get("TotalCoins")), ("Items bought", len(shop.get("AllBought") or [])),
                  ("Last game started", when(settings.get("LastGameStarted"))), ("Language", settings.get("Langage")),
                  ("Music / sound", " / ".join("on" if settings.get(k) else "off" for k in ("MusicOn", "SoundOn")))])
    L += ["## Stages", ""] + table(["Stage", "Unlocked", "Stars", "Stars required", "Highest score", "Best days", "Finished on difficulty"],
                                   [(s.get("StageNumber"), "yes" if s.get("StageUnlocked") else "no", s.get("StageStarsAcquired"), s.get("StageStarsRequired"),
                                     n(s.get("StageHighestScore") or 0), s.get("StageBestDays"), s.get("StageFinishDifficulty") or None) for s in stages])
    if now.get("IsLoad"):
        L += ["## Case in progress", ""]
        L += bullets([("Bio points", now.get("BioPoints")), ("Cure progress", round(now.get("Cure_Total") or 0, 2)),
                      ("Expected cure days", now.get("Cure_ExpectedCureDays")), ("Stage", now.get("StageLevelNumber")),
                      ("Difficulty", now.get("Difficulty")), ("Patient", now.get("VictimName")),
                      ("Game clock", now.get("CurrentTime")), ("Score", now.get("Score")), ("Finished", "yes" if now.get("IsFinish") else "no"),
                      ("Emergency room used", "yes" if now.get("EmergencyRoomActivated") else "no")])
        health = [(k[7:], round(v, 1)) for k, v in now.items() if k.startswith("Health_")]
        L += table(["Body system", "Health"], health)
        for title, key in (("Condition", "HasConditions"), ("Past condition", "HadConditions"), ("Booster", "Boosters")):
            if now.get(key):
                L += table([title, "Ticks"], [(c.get("Id"), c.get("TickCount")) if isinstance(c, dict) else (c, None) for c in now[key]])
        L += table(["Event that happened", "At game clock"], [(e.get("Id"), e.get("CurrentTime")) for e in now.get("GameEvents") or [] if e.get("Executed")])
    return L


def row(m):
    stages = m.get("AllStageLevel") or []
    return "Progress", {"Games played": (m.get("GameSettings") or {}).get("NumOfGamePlayed"),
                        "Stages unlocked": sum(1 for s in stages if s.get("StageUnlocked")),
                        "Stars": sum(s.get("StageStarsAcquired") or 0 for s in stages)}


def seen(m):
    return {}
