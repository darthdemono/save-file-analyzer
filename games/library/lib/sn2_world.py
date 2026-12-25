"""The world inside a Subnautica 2 save slot: Oodle (Kraken) blocks holding Unreal tagged properties.
Unpacking needs the optional pyooz package; without it the slot report stops at the header."""
import datetime, re, struct
from collections import Counter

from lib.common import SaveError
from lib.gvas import Gvas

try:
    import ooz
except ImportError:  # optional: the standard library has no Oodle decoder
    ooz = None

TAG = b"\xc1\x83\x2a\x9e"


class Wide(Gvas):
    raw_bytes, limit = True, 10**6


def blocks(d):
    """Every compressed archive in the file, unpacked."""
    p = d.find(TAG)
    while p >= 0:
        flags = struct.unpack_from("<Q", d, p)[0] >> 32
        q = p + 16 + (flags == 0x22222222)  # newer headers carry one byte naming the compressor
        total = struct.unpack_from("<qq", d, q)[1]
        q, sizes, done = q + 16, [], 0
        while done < total:
            sizes.append(struct.unpack_from("<qq", d, q))
            q, done = q + 16, done + sizes[-1][1]
        out = bytearray()
        for packed, size in sizes:
            out += ooz.decompress(d[q : q + packed], size)
            q += packed
        yield bytes(out)
        p = d.find(TAG, q)


def documents(d):
    """A document starts with its own length and may span several archives."""
    buf = b""
    for part in blocks(d):
        buf += part
        if len(buf) >= struct.unpack_from("<I", buf)[0] + 4:
            yield buf
            buf = b""


def leaf(path):
    """'/Game/x/BP_Thing.BP_Thing_C' -> 'BP_Thing'."""
    return str(path).split("/")[-1].split(".")[-1].removesuffix("_C")


def name(asset):
    """An asset name as words: DA_CopperWire_ItemType -> Copper Wire."""
    s = leaf(asset)
    s = re.sub(r"^(DA|BP|GA)_", "", s)
    s = re.sub(r"_(ItemType|EquippableItemType|StoryGoal|ScanData|Recipe|U|C)(?=_|$)|_(PassiveBioAbility|ActiveBioAbility)$", "", s)
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s.replace("_", " ")).strip() or str(asset)


def properties(buffer):
    """The tagged properties of one saved component: a control byte, then the stream."""
    return Wide.at(buffer, 1).properties() if buffer and len(buffer) > 6 else {}


def components(top):
    """(owner class, component class, properties) for every saved buffer, joined to the actor records."""
    owners = {}
    for record in top.get("Records", []):
        for key, handle in (record.get("SaveHandles") or {}).items():
            owners[key] = (leaf(record.get("ClassPath", "")), leaf(handle.get("ClassPath", "")))
    for key, value in top.get("SaveData", {}).items():
        owner, kind = owners.get(key, ("", ""))
        yield owner, kind if kind not in ("", "None") else owner, properties(value.get("Data"))


def goals(props):
    return [e.get("StoryGoal", {}).get("PrimaryAssetName", "") for e in (props.get("StoryGoals") or {}).get("Entries", [])]


def vector(props, *path):
    for key in path:
        props = props.get(key) or {}
    return props.get("Translation") if isinstance(props, dict) else None


def depth(position):
    return round(-position[2] / 100) if position else None


def track(into, key, value):
    """One event counter, 'EventTracker.Craft|context|Class:DA_Asset'. The player and the world keep their own copy; the larger one wins."""
    kind, _, rest = str(key).partition("|")
    context, _, asset = rest.partition("|")
    subject = name(asset.split(":")[-1]) if asset else context.split(".")[-1]
    group = into.setdefault(kind.removeprefix("EventTracker."), {})
    group[subject] = max(value, group.get(subject, 0))


def written(top):
    """Sort key: when this world was written, from its own header."""
    stamp = str((top.get("MetaData") or {}).get("LastModified") or "01-01-1970 00:00")
    return datetime.datetime.strptime(stamp, "%d-%m-%Y %H:%M")


def world(data):
    """Facts from the most recently written world in the slot, or None without pyooz."""
    if ooz is None:
        return None
    docs = list(documents(data))
    if not docs:
        raise SaveError("no world data in the save slot")
    tops = [Wide.at(doc, 5).properties() for doc in docs]
    worlds = [t for t in tops if "SaveData" in t]  # the rest are the small slot headers
    if not worlds:
        raise SaveError("no world data in the save slot")
    top = max(worlds, key=written)
    w = {"actors": Counter(leaf(r.get("ClassPath", "")) for r in top.get("Records", [])), "goals": {"Player": [], "World": []},
         "abilities": [], "vitals": {}, "equipment": [], "own": set(), "items": [], "containers": [], "scans": [], "pings": Counter(),
         "creatures": Counter(), "vehicles": [], "base": Counter(), "opened": Counter(), "crafting": [], "position": None,
         "tracked": {}, "playSeconds": None}
    for owner, kind, p in components(top):
        for key, value in zip(p.get("KeysMirroredForSave", []), p.get("ValuesMirroredForSave", [])):
            track(w["tracked"], key, value)
        w["playSeconds"] = p.get("GameDurationSeconds", w["playSeconds"])
        if "StoryGoals" in p:
            w["goals"]["Player" if "Player" in owner or "Player" in kind else "World"] += goals(p)
        if owner == "BP_Character_01":
            w["position"] = vector(p, "SaveData", "Transform") or w["position"]
            w["abilities"] += [(name(a.get("AbilityClassPathName", "")), bool(a.get("bIsActive")))
                               for a in (p.get("SaveData") or {}).get("Abilities", [])]
            w["vitals"].update({a.get("Name"): (a.get("CurrentValue"), a.get("BaseValue")) for a in p.get("AttributeSaveData", [])})
            w["equipment"] += [name(e.get("ItemType", "")) for e in p.get("EquipmentToRespawn", [])]
            if "InventoryId" in p:
                w["own"].add(p["InventoryId"])
        w["containers"] += p.get("StorageContainers", [])
        w["items"] += (p.get("ItemsContainer") or {}).get("Items", [])
        for group in (p.get("RegisteredScannableActorsMapping") or []):
            entries = group.get("Items", []) if isinstance(group, dict) else []
            w["scans"] += [name(e.get("ScanDataAssetId", {}).get("PrimaryAssetName", "")) for e in entries if e.get("InstanceScanned")]
        for ping in p.get("SavedPings", []):
            w["pings"][name(ping.get("PingData", "")).removesuffix(" Ping")] += 1
        for item in (p.get("DynamicItemsSave") or {}).get("DynamicItems", {}).values():
            if "/AI/" in str(item.get("Class", "")):
                w["creatures"][name(leaf(item["Class"]))] += 1
        if kind == "BP_Tadpole" and p.get("CurrentChassisClass"):
            w["vehicles"].append((name(leaf(p["CurrentChassisClass"])), bool(p.get("bBroken")), depth(vector(p, "SaveData", "Transform"))))
        for flag, label in (("CrateHasBeenOpened", "Supply crates opened"), ("HasBeenUsed", "Data cards used"),
                            ("Broken", "Blight damage points broken"), ("IsBlightCleared", "Air fissures cleared"),
                            ("IsBlightRemoved", "Blighted crates cleared")):
            if p.get(flag):
                w["opened"][label] += 1
        w["crafting"] += [name(leaf(c.get("Recipe", ""))) for c in p.get("ActiveCrafts", [])]
    return w
