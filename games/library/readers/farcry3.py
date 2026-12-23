"""Far Cry 3: GamerProfile.xml and TutorialProfile.xml. Campaign saves belong to Ubisoft's launcher and are separate."""
import os
import xml.etree.ElementTree as ET

from lib.common import SaveError, blob, bullets, table

NAME = "Far Cry 3"
SUFFIXES = ("GamerProfile.xml",)
_TAIL = "Documents/My Games/Far Cry 3"
ROOTS = (f"~/{_TAIL}", f"/mnt/*/Backup/{_TAIL}", f"/mnt/*/{_TAIL}")
PRIVATE = {"UplayProfile", "Accounts"}  # account token and login entries


def settings(element, out):
    if element.tag in PRIVATE:
        return out
    if element.attrib:
        out.setdefault(element.tag, []).extend(element.attrib.items())
    for child in element:
        settings(child, out)
    return out


def read(path):
    root = ET.fromstring(blob(path).decode("utf-8-sig"))
    if root.tag != "GamerProfile":
        raise SaveError("not a Far Cry 3 profile")
    m = {"settings": settings(root, {}), "played": None, "lessons": []}
    tutorial = os.path.join(os.path.dirname(str(path)), "TutorialProfile.xml")
    if os.path.isfile(tutorial):
        t = ET.fromstring(blob(tutorial).decode("utf-8-sig"))
        m["played"] = float(t.get("fTotalPlayTime") or 0)
        m["lessons"] = [(s.get("sName"), float(s.get("fLastTaughtTotalTime") or 0) > 0, float(s.get("fLastUsedTotalTime") or 0) > 0)
                        for s in t.iter("Subject")]
    return m


def md(m):
    flat = {k: v for pairs in m["settings"].values() for k, v in pairs}
    used = sum(u for _, _, u in m["lessons"])
    L = [f"# {NAME}: profile", "", "## At a glance", ""]
    L += bullets([("Language", flat.get("Language")), ("Resolution", f"{flat.get('ResolutionX')} x {flat.get('ResolutionY')}"),
                  ("Quality preset", flat.get("Quality")), ("Autosave", "on" if flat.get("Autosave") == "1" else "off"),
                  ("Play time recorded by the tutorial (s)", m["played"]),
                  ("Tutorial lessons used", f"{used} of {len(m['lessons'])}" if m["lessons"] else None)])
    L += ["These are the settings and tutorial files. Campaign saves sit in Ubisoft's launcher folder and are encrypted, "
          "so there is no mission or skill data.", ""]
    for section, pairs in m["settings"].items():
        L += [f"## {section}", ""] + table(["Setting", "Value"], pairs)
    L += ["## Tutorial lessons", ""] + table(["Lesson", "Shown", "Used"], m["lessons"])
    return L


def row(m):
    return "Profile", {"Lessons used": sum(u for _, _, u in m["lessons"])}


def seen(m):
    return {"Lessons used": [name for name, _, u in m["lessons"] if u]}
