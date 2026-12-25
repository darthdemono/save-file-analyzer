"""Turns the Anno 1404 state tree into plain tables."""
import collections, struct

TICKS = 1000  # ticks and goods are thousandths: seconds and tonnes
MONEY = 1024  # player resources are 22.10 fixed point (checked against the save's stats.xml)
FINE = 4096  # upkeep and hit points are 20.12 fixed point
KONTOR = 20  # tonnes every warehouse holds before storage buildings (full goods sit exactly there)
LEVELS = ("Beggar_on_street", "Beggar_in_hospice", "Outlaw", "Peasant", "Citizen", "Patrician", "Nobleman",
          "Nomad", "Ambassador", "Ruin_of_peasant", "Ruin_of_ambassador")
PLAYER_TYPES = dict([("1", "you"), ("2", "computer opponent"), ("3", "neutral party"), ("4", "other")])


def one(node, key, default=None):
    for k, v in node or []:
        if k == key:
            return v
    return default


def path(node, *keys):
    for key in keys:
        node = one(node, key, [])
    return node


def rows(node, key="i"):
    return [v for k, v in node or [] if k == key]


def kv(node):
    return list(zip(rows(node, "k"), rows(node, "v")))


def walk(node, tag):
    for k, v in node:
        if k == tag:
            yield v
        if isinstance(v, list):
            yield from walk(v, tag)


def num(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def ints(v):
    return list(struct.unpack("<%di" % (len(v) // 4), v[: len(v) // 4 * 4])) if isinstance(v, bytes) else []


def wide(v):
    return v.decode("utf-16-le", "replace").rstrip("\0") if isinstance(v, bytes) else (v or "")


def flat(node, prefix=""):
    """Scalar fields of a node as (name, value), one level of nesting."""
    out = []
    for k, v in node:
        if isinstance(v, str) and v:
            out.append((prefix + k, v))
        elif isinstance(v, list) and not prefix:
            out += flat(v, k + " / ")
    return out


def players(engine):
    out = []
    for p in rows(one(engine, "m_Players", [])):
        if one(p, "m_IsPlayerActive") != "1":
            continue
        money = [num(v) / MONEY for _, v in one(p, "m_Resource", [])] + [0, 0, 0]
        counters = one(p, "m_PlayerCounter", [])
        stats = {}
        for kind, block in one(p, "GameStats", []):
            if isinstance(block, list):
                for _, values in kv(block):
                    stats[kind] = [(one(path(key, "pair1"), "AchievementConditionValueType"), num(one(key, "pair2")), num(v))
                                   for key, v in kv(values)]
        out.append(dict(
            id=num(one(p, "m_PlayerID")), name=wide(one(p, "m_Name")) or "(unnamed)",
            type=PLAYER_TYPES.get(one(p, "m_Type"), one(p, "m_Type")), human=one(p, "m_Type") == "1",
            gold=money[0], honour=money[1], third=money[2], kontors=num(one(p, "m_KontorCount")),
            kills=num(one(p, "m_KillCount")), city=one(path(p, "m_highestCityStatusEver"), "CityStatus"),
            solved=[(k, num(v)) for k, v in one(p, "m_SolvedQuestMissions", []) if num(v)],
            started=[(k, num(v)) for k, v in one(p, "m_StartedQuestMissions", []) if num(v)],
            counters=[(one(k, "PlayerCounter"), num(v)) for k, v in kv(counters)],
            stats=stats, reputation=ints(one(p, "m_Reputation")), items=ints(one(p, "m_UsedItems")),
            routes=routes(p)))
    return out


def routes(player):
    out = []
    for r in rows(path(player, "m_tradeRouteManager", "m_TradeRoutes")):
        stops = []
        for stop in rows(one(r, "m_Waypoints", [])):
            where = one(stop, "m_kontorID", [])
            wares = [(num(one(w, "m_productType")), num(one(w, "m_tradeType")), num(one(w, "m_quantity")))
                     for w in rows(one(stop, "m_ware", [])) if num(one(w, "m_productType"))]
            stops.append((num(one(where, "islandID")), num(one(where, "playerID")), wares))
        out.append((wide(one(r, "m_Name")), stops))
    return out


def islands(world, manager):
    out = {}
    for config in (one(v, "IslandConfig") for v in rows(one(world, "Islands", []), "v")):
        if not config:
            continue
        i = num(one(config, "IslandID"))
        fertile = one(config, "m_FertilityV2", [])
        out[i] = dict(
            id=i, file=(one(config, "Filename") or "").rsplit("/", 1)[-1], level=one(config, "Name"),
            size=f"{one(config, 'Width')}x{one(config, 'Height')}", south=one(config, "Clime") == "1",
            fertility=[[num(v) for _, v in entry] for entry in rows(fertile)],
            slots=len(one(config, "NativeSlots", [])), cities={}, people={}, morale={}, tax={}, supply={},
            stores={}, upkeep={}, trades=[])
    for key, node in manager:
        if not key.startswith("Island_"):
            continue
        isl = out.get(num(key[7:], -1))
        if not isl:
            continue
        for k, v in node:
            if k.startswith("m_CityName") and v:
                isl["cities"][num(k[10:])] = wide(v)
            elif k.startswith("Warehouse") and one(v, "m_productsMap") is not None:
                owner = num(one(v, "m_PlayerID"))
                stock = [(num(p), num(a) / TICKS) for p, a in kv(one(v, "m_productsMap", []))]
                capacity = num(one(v, "m_storage")) // TICKS + KONTOR
                isl["stores"][owner] = (capacity, [s for s in stock if s[1]])
                for entry in rows(one(v, "m_tradeLog", [])):
                    partner = num(one(entry, "m_tradePartnerID"))
                    for act in rows(one(entry, "m_tradeActionList", [])):
                        isl["trades"].append((owner, partner, num(one(act, "m_tradedProductType")),
                                              num(one(act, "m_tradeAmount")),
                                              num(one(path(act, "m_transferredMoney"), "m_goldPrice"))))
        levels = one(node, "ResidentLevels", [])
        for level in LEVELS:
            for target, field in (("people", "m_ResidentCountPerLevel"), ("morale", "m_MoralePerLevel"),
                                  ("tax", "m_TaxPerLevel"), ("supply", "m_GoodsSupplyQuotePerLevel")):
                for player, value in enumerate(ints(one(levels, field + level))):
                    if value:
                        isl[target].setdefault(player, {})[level] = value
        for kind, values in one(node, "m_Maintenance", []):
            for player, value in enumerate(rows(values)):
                if num(value):
                    isl["upkeep"].setdefault(player, {})[kind] = num(value) // FINE
    return out


def objects(world):
    """Buildings, production, house needs and ships from the object list."""
    buildings = collections.Counter()  # (owner, island, guid)
    works = collections.defaultdict(lambda: [0, [], 0.0, 0.0])  # (owner, guid): count, productivity, out, in
    needs = collections.defaultdict(list)  # (owner, house guid, need): supply %
    ships, military = [], collections.Counter()
    for o in (v for _, v in path(world, "Objects", "Handle", "Objects")):
        d = dict(o)
        owner, guid = num(d.get("m_PlayerID")), num(d.get("m_GUID"))
        island = num(d.get("islandID"), -1)
        if "PropertyMesh" in d:
            buildings[owner, island, guid] += 1
        for kind in ("Factory", "Farm"):
            if kind in d:
                entry = works[owner, guid]
                entry[0] += 1
                if one(d[kind], "m_Productivity") is not None:
                    entry[1].append(num(one(d[kind], "m_Productivity")))
                entry[2] += num(one(d[kind], "m_Goods")) / TICKS
                entry[3] += (num(one(d[kind], "m_RawGoods1")) + num(one(d[kind], "m_RawGoods2"))) / TICKS
        if "ResidenceBuilding" in d:
            for need, fields in one(d["ResidenceBuilding"], "m_DemandQuote", []):
                if isinstance(fields, list) and one(fields, "quote") is not None:
                    needs[owner, guid, need].append(num(one(fields, "quote")))
        if "Ship" in d:
            cargo = [(num(one(s, "m_productType")), num(one(s, "m_amount")))
                     for s in rows(one(d.get("Transport", []), "m_slotList", []))]
            at = ints(d.get("m_Position"))  # x, height, y in 20.12 fixed point
            health = one(d.get("Hitpoints", []), "m_HitpointsR")
            ships.append(dict(owner=owner, guid=guid, name=wide(d.get("m_HandleName")),
                              hp=None if health is None else num(health) / FINE,
                              at=f"{at[0] / FINE:.0f}, {at[2] / FINE:.0f}" if len(at) >= 3 else "",
                              route=num(one(d["Ship"], "m_tradeRouteID"), -1),
                              active=one(d["Ship"], "m_isTradeRouteActive") == "1",
                              cargo=[c for c in cargo if c[0] and c[1]]))
        if "MilitaryObject" in d:
            military[owner, guid] += 1
    return dict(buildings=buildings, works=dict(works), needs=dict(needs), ships=ships, military=military)


def extract(root):
    world = one(root, "WorldConfig", [])
    engine = one(world, "m_GameEngine", [])
    manager = one(engine, "m_WorldManager", [])
    quests = collections.Counter((one(q, "m_QuestState"), num(one(q, "QuestGUID")))
                                 for q in walk(one(world, "m_QuestManager", []), "Quest"))
    return dict(
        venice=one(root, "AddonVersion") == "1",
        version=next((v for v in walk(one(engine, "VersionInfos", []), "k")), None),
        game_id=one(world, "gameId"), scenario=one(world, "ScenarioID"),
        settings=[(k, v) for k, v in world if isinstance(v, str) and v and k[:2] != "m_" and k != "LevelFilename"],
        played=num(one(path(engine, "m_pmsgQueue"), "m_idleTime")) / TICKS,
        products=[k for k, _ in one(manager, "m_isProductKnown", [])],
        known=[k for k, v in one(manager, "m_isProductKnown", []) if v == "1"],
        players=players(engine), islands=islands(world, manager), quests=quests, **objects(world))
