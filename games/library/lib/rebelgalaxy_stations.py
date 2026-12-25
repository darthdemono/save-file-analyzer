"""Report section for every station in one Rebel Galaxy save."""
from lib.common import bullets, table
from lib.rebelgalaxy_pak import catalogue
from lib.rebelgalaxy_world import sellers, station_of


def md(m):
    game = catalogue() or {"commodities": {}, "items": []}
    goods = lambda n: game["commodities"].get(n, (f"Commodity {n}", None))
    stations, seen = {}, set()
    for location in sorted(set(m["markets"]) | set(m["boards"])):
        found = station_of(location, m["stations"])
        name, model = found or (location, "")
        stations[name] = (location, model)
        seen.add(location)
    L = ["## Station markets, missions and shops", ""]
    L += bullets([("Stations and locations with prices", len(m["markets"])), ("Mission boards saved", len(m["boards"])),
                  ("Missions on them", sum(map(len, m["boards"].values()))),
                  ("Goods, ship and equipment names", "game files (DATA.PAK)" if game["commodities"] else "game files not found")])
    L += ["Price now is the newest of the 16 saved samples. History runs oldest to newest; the save does not say how far apart samples are.",
          "Reference is a second price the save keeps per good; reading it as the station's usual price is an inference.",
          "Ship store and equipment bay stock are not in the save. The lists at the end are what the game files let each kind of station sell, before difficulty and rank limits.", ""]
    L += ["### Where to buy and sell", "", "Lowest and highest current price over all saved stations.", ""]
    rows = []
    for number in range(1, 41):
        prices = sorted((v["history"][-1][number - 1], k) for k, v in m["markets"].items() if v["history"][-1][number - 1])
        if prices:
            rows.append((goods(number)[0], goods(number)[1], prices[0][0], prices[0][1], prices[-1][0], prices[-1][1]))
    L += table(["Good", "Base", "Lowest", "At", "Highest", "At"], rows)
    for name in sorted(stations):
        location, model = stations[name]
        shop = sellers(model)
        L += [f"### {name}", "", f"Station model: {model or 'no station object in the save'}. Shops as: {', '.join(shop).title() or 'unknown'}.", ""]
        if m["boards"].get(location):
            L += ["#### Mission board", ""] + table(["Title", "Client", "Target", "Reward", "Units", "Target position", "Text"], [
                (x["title"], x["client"], x["target"], x["reward"] or None, x["units"] or None,
                 "; ".join(", ".join(f"{v:,.0f}" for v in p) for p in x["points"]), x["text"].replace("|", "/")) for x in m["boards"][location]])
        market = m["markets"].get(location)
        if market:
            rows = []
            for i in range(40):
                past = [h[i] for h in market["history"]]
                price, a, b = market["reference"][i]
                if any(past):
                    rows.append((goods(i + 1)[0], past[-1], min(past), max(past), price if price < 10**6 else None,
                                 f"{a:.3f} / {b:.3f}" if 0.001 < abs(a) < 100 else "", " ".join(map(str, past))))
            L += ["#### Market", ""] + table(["Good", "Now", "Low", "High", "Reference", "Unnamed factors", "History"], rows)
    shops = sorted({sellers(model) for _, model in stations.values()} - {()})
    for shop in shops:
        stock = sorted((i for i in game["items"] if set(shop) & {s.upper() for s in i["sellers"]}), key=lambda i: (i["group"], i["price"]))
        ships = [i for i in stock if i["group"] == "Ships"]
        label = ", ".join(shop).title()
        L += [f"### Ship store: {label}", ""] + table(["Ship", "Price"], [(i["name"], i["price"]) for i in ships])
        L += [f"### Equipment bay: {label}", ""] + table(["Kind", "Item", "Maker", "Price", "Description"],
              [(i["group"], i["name"], i["maker"], i["price"], i["about"].replace("|", "/").replace("\n", " ")) for i in stock if i["group"] != "Ships"])
    return L
