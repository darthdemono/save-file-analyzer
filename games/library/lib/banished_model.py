"""Plain tables out of a decoded Banished game state."""
import collections, re

SLOTS = ("wood", "stone", "iron", "firewood", "tools", "food", "herbs", "clothes", "alcohol", "coal", "textile")
PEOPLE = ("Citizens", "Adults", "Students", "Children", "Health %", "Educated %", "Happiness %", "Coats %")


def pretty(reference):
    """"Template\\StorageBarn.rsc:resource" -> "Storage Barn"; a part after ':' other than resource wins."""
    if not reference:
        return ""
    file, _, part = str(reference).partition(".rsc:")
    text = file.rsplit("\\", 1)[-1] if part in ("", "resource") else part
    text = re.sub(r"^(RawMaterial|NaturalResource|Livestock|WildAnimal|Population)(?=[A-Z])", "", text)
    text = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", text.replace("_", " "))
    return text[:1].upper() + text[1:]


class Town:
    def __init__(self, g):
        self.g, self.o = g, g["objects"]
        self.components = collections.defaultdict(list)
        for obj in self.o.values():
            base = obj.get("base")
            if base and base.get("entity") is not None:
                self.components[obj["type"]].append(obj)
        self.entities = {k: v["entity"]["template"] for k, v in self.o.items() if v["type"] == "ComponentEntity"}
        self.citizens = {k: v for k, v in self.o.items() if v["type"] == "CitizenComponent"}
        listed = [r.get("entity") for r in g["town"]["citizens"]]
        self.living = [c for c in listed if c in self.citizens]
        self.persons = {v["base"]["entity"]: v["citizen"]["name"] for v in self.citizens.values()}

    def building(self, entity):
        return pretty(self.entities.get(entity))

    def place(self, component):
        other = self.o.get(component) if component is not None else None
        if not other:
            return ""
        entity = other["base"]["entity"] if "base" in other else component
        return f"{self.building(entity)} #{entity}" if entity in self.entities else ""

    def name(self, citizen):
        c = self.citizens.get(citizen)
        return c["citizen"]["name"] if c else ""

    def people(self):
        return [(k, self.citizens[k]["citizen"]) for k in self.living]

    def each(self, kind):
        """(entity, fields) of every component of a type, grouped by the block that holds its data."""
        for obj in self.components.get(kind, []):
            data = [v for k, v in obj.items() if k not in ("type", "base", "controller") and isinstance(v, dict)]
            yield obj["base"]["entity"], data[-1] if data else {}

    def series(self):
        return [s["values"] for s in self.g["town"].get("history", [])]

    def stock(self):
        """(slot name, count, limit, used and made since the last sample)."""
        rows = []
        for i, s in enumerate(self.g["town"].get("stock", [])):
            name = SLOTS[i] if i < len(SLOTS) else f"mod slot {i}"
            if i < len(SLOTS) or s["count"] or s["used"] or s["made"]:
                rows.append((name, s["count"], s["limit"], s["used"], s["made"]))
        return rows
