"""The per-entity half of a Frostpunk scene stream, which follows the game systems: one record per building,
citizen or prop, each a 16-byte id, a u32 size, a struct index and a list of typed components. Before the
records sits the scene's name list ("Tent*11334", entity id, layer id, template id)."""
import collections, re, struct

from lib import liquid
from lib.frostpunk_names import day, internal, name

LOST, AGENT = "FrostpunkLostAgentComponent", "FrostpunkAgentComponent"
ABSENT = "FrostpunkAbsentCitizenComponent"


def tail(blob):
    """(archive, offset of the entity area): what follows the root object with the game systems."""
    a = liquid.Archive(blob)
    return a, a.root_at + 16 + sum(struct.unpack_from("<3I", blob, a.root_at + 4))


def records(a, start):
    """{entity id: (components by class, offset, layer id)}"""
    wrapper = next((i for i, t in enumerate(a.types) if t and [f[0] for f in t[1]] == ["CompoundEntity"]), 0)
    out = {}
    if not wrapper:
        return out
    for m in re.finditer(re.escape(struct.pack("<I", wrapper)), a.b[start:]):
        p = start + m.start()
        size = struct.unpack_from("<I", a.b, p - 4)[0]
        if not 100 < size <= len(a.b) - p:
            continue
        try:
            body, q = a.object(wrapper, p + 4, p + size)
            entity = body["CompoundEntity"]["Entity"]
            if q == p + size:
                parts = {c["@class"]: c for c in entity["Components"] if isinstance(c, dict)}
                out[a.b[p - 20 : p - 4]] = (parts, p - 20, bytes.fromhex(entity["Scene"]))
        except (ValueError, KeyError, TypeError, struct.error, IndexError):
            continue
    return out


def names(blob, start, end, layers):
    """{entity id: (name, template id)} from the scene's name list."""
    out = {}
    for layer in layers:
        for m in re.finditer(re.escape(layer), blob[start:end]):
            i = start + m.start()
            found = re.search(rb"([ -~]{2,80})\0$", blob[i - 97 : i - 16])
            if found:
                out[blob[i - 16 : i]] = (found.group(1).decode(), blob[i + 16 : i + 32].hex())
    return out


def ids(data):
    """A u32 count followed by 16-byte ids."""
    if not isinstance(data, bytes) or len(data) < 4:
        return []
    n = struct.unpack_from("<I", data)[0]
    return [data[4 + 16 * i : 20 + 16 * i] for i in range(n)] if len(data) == 4 + 16 * n else []


def groups(data):
    """{"Home": [ids], ...}: a u32 count, then per group a zero-terminated name, a u32 count and ids."""
    out = {}
    try:
        p = 4
        for _ in range(struct.unpack_from("<I", data)[0]):
            z = data.index(b"\0", p)
            key, n = data[p:z].decode(), struct.unpack_from("<I", data, z + 1)[0]
            p = z + 5 + 16 * n
            out[key] = [data[z + 5 + 16 * i : z + 21 + 16 * i] for i in range(n)]
    except (ValueError, TypeError, struct.error):
        return {}
    return out


def raw(value):
    return bytes.fromhex(value) if isinstance(value, str) else value


def xz(vector):
    return (round(vector[0], 1), round(vector[2], 1))


def position(parts):
    place = parts.get("FrostpunkPlaceForAgentComponent", {}).get("LastFramePosition")
    walk = parts.get("FrostpunkCitizenMovementComponent", {}).get("CurrentPosition")
    point = place or walk
    return xz(point) if isinstance(point, list) else ("", "")


def extract(blob):
    a, start = tail(blob)
    found = records(a, start)
    if not found:
        return dict(people=[], lost=[], buildings=[], counts=[], entities=0)
    first = min(p for _, p, _ in found.values())
    listed = names(blob, start, first, {layer for *_, layer in found.values()})
    ent = {k: v[0] for k, v in found.items()}

    # building types: the entity's own list name, else what other buildings with the same template are called
    built = {k: v for k, v in ent.items() if "FrostpunkBuildingComponent" in v}
    template = lambda parts: parts["FrostpunkBuildingComponent"]["ComponentBase"]["TemplateGUID"]
    kinds = collections.defaultdict(set)
    for k, parts in built.items():
        if k in listed:
            kinds[template(parts)].add(listed[k][0].split("*")[0])

    def kind(k):
        if k in listed:
            return listed[k][0].split("*")[0]
        return " or ".join(sorted(kinds.get(template(built[k]), ()))) or internal(template(built[k]))

    order = sorted(built, key=lambda k: (kind(k), k))
    number = {k: f"{kind(k)} #{i}" for i, k in enumerate(order, 1)}
    homes, jobs, buildings = {}, {}, []
    for k in order:
        parts = built[k]
        use = parts.get("FrostpunkPlaceActivityComponent", {})
        assigned = groups(parts.get("FrostpunkPlaceForAgentComponent", {}).get("AssignedCitizens"))
        for group, table in (("Home", homes), ("Work", jobs)):
            for who in assigned.get(group, []):
                table[who] = number[k]
        mine = parts.get("FrostpunkResourceExtractionComponent", {}).get("Resource")
        state = use.get("State", "") if parts["FrostpunkBuildingComponent"].get("Constructed") else "under construction"
        buildings.append((number[k], state, "yes" if use.get("TurnedOff") else "", *position(parts),
                          len(assigned.get("Home", [])), len(assigned.get("Work", [])), name(mine) if mine else ""))

    person = lambda k: ent[k][AGENT].get("DisplayName", "") if AGENT in ent.get(k, {}) else ""
    people, lost = [], []
    for k, parts in ent.items():
        agent = parts.get(AGENT)
        if not agent:
            continue
        tags = [internal(g.hex()) for g in ids(parts.get("FrostpunkAgentLabelsComponent", {}).get("Labels"))]
        cls = next((t.split("_", 1)[1] for t in tags if t.startswith("SocialClass_")), agent.get("AgentType"))
        if LOST in parts:
            gone = parts[LOST]
            lost.append((day(gone.get("LossTime")), gone.get("LossTime", 0), agent.get("DisplayName"), agent.get("Gender"),
                         cls, internal(gone.get("LossType"))))
            continue
        family = parts.get("FrostpunkCitizenFamilyComponent", {})
        mood = parts.get("FrostpunkCitizenDiscontentComponent")
        x, z = position(parts)
        if ABSENT in parts:
            cls, x, z = f"{cls} (absent)", "", ""
        people.append((
            agent.get("DisplayName"), agent.get("Gender"), cls, homes.get(k, ""), jobs.get(k, ""),
            parts.get("FrostpunkCitizenNutritionComponent", {}).get("LastMealQuality", ""),
            round(mood["BaseDiscontent"] + mood["TotalDiscontentModification"], 2) if mood else "",
            person(raw(family.get("Spouse"))), len(ids(family.get("Children"))) or "",
            ", ".join(t for t in tags if not t.startswith(("SocialClass_", "Gender_"))), x, z))
    return dict(
        people=sorted(people),
        lost=[(d, *rest) for d, _, *rest in sorted(lost, key=lambda r: (r[1], str(r[2])))],
        buildings=buildings,
        counts=collections.Counter("Automaton" if r[2] == "Automaton" else "Absent citizen" if "(absent)" in r[2] else "Citizen"
                                   for r in people).most_common(),
        entities=len(ent),
    )
