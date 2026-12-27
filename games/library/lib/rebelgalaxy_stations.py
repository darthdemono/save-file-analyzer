"""Report section for every station in one Rebel Galaxy save."""
from lib.common import table
from lib.rebelgalaxy_pak import catalogue
from lib.rebelgalaxy_world import sellers, station_of


DAY = 81  # seconds on the save's clock; every observed update fits 80 to 82.5 (inferred)


def stitch(updates):
    """{day: prices} from one station's (updated, history) pairs, given oldest save first.
    The newest sample belongs to the day of the update. Overlapping samples fix how many days lie between two updates."""
    days, last = {}, None
    for updated, history in updates:
        history = [tuple(sample) for sample in history]
        if last and updated == last[0]:
            continue
        if last and updated > last[0]:
            passed = (updated - last[0]) / DAY
            fits = [n for n in range(len(history)) if abs(passed - n) < 1.5 and last[1][n:] == history[: len(history) - n]]
            newest = last[2] + (min(fits, key=lambda n: abs(passed - n)) if fits else max(1, round(passed)))
        else:  # first sight, or an older save was restored and time went back
            newest = int(updated // DAY)
            days = {d: v for d, v in days.items() if d <= newest}
        for i, sample in enumerate(history):
            if any(sample):
                days[newest - len(history) + 1 + i] = sample
        last = (updated, history, newest)
    return days


def day(clock):
    return int(clock // DAY)


def ago(clock, then):
    n = max(0, day(clock) - day(then))
    return "today" if not n else f"{n} day{'s' if n > 1 else ''} ago"


def good(number):
    return (catalogue() or {"commodities": {}})["commodities"].get(number, (f"Commodity {number}", None))


def station(location, m):
    """(name, model) of the station object at a saved location: by id, else by name."""
    place = m["places"].get(location, {})
    return station_of(location, m["stations"], place.get("station_id"), m["ids"]) or (location, "")


def history(saves):
    """{location: {day: prices}} over every save, given in clock order."""
    updates = {}
    for m in saves:
        for location, market in m["markets"].items():
            updates.setdefault(location, []).append((market["updated"], market["history"]))
    return {location: stitch(u) for location, u in updates.items()}


def trade(m):
    rows = []
    for number in range(1, 41):
        prices = sorted((v["history"][-1][number - 1], k) for k, v in m["markets"].items() if v["history"][-1][number - 1])
        if prices:
            rows.append((*good(number), prices[0][0], prices[0][1], prices[-1][0], prices[-1][1]))
    return ["### Where to buy and sell", "", "Lowest and highest current price over all saved stations.", ""] + \
        table(["Good", "Base", "Lowest", "At", "Highest", "At"], rows)


def shops(m):
    """One table of what the game files let the saved kinds of station sell."""
    game = catalogue() or {"items": []}
    kinds = sorted({sellers(station(location, m)[1]) for location in m["places"]} - {()})
    rows = []
    for i in sorted(game["items"], key=lambda i: (i["group"], i["price"])):
        sold = ["/".join(k).title() for k in kinds if set(k) & {s.upper() for s in i["sellers"]}]
        if sold:
            rows.append((i["group"], i["name"], i["maker"], i["price"], ", ".join(sold),
                         i["about"].replace("|", "/").replace("\n", " ")))
    return table(["Kind", "Item", "Maker", "Price", "Sold at", "Description"], rows)


def md(m, days, key, faction):
    """One fold per location with a market or a mission board. key(text) cites the mission text table."""
    L = ["Price now is the newest of the 16 saved samples. Reference is a second price the save keeps per good; "
         "reading it as the station's usual price is an inference, "
         "and at many stations it holds zero, a small running number or a leftover value instead. "
         "History has one row per game day; days no save covers are missing.", "",
         "Ship store and equipment bay stock are not in the save.", ""]
    for location in sorted(set(m["markets"]) | set(m["boards"]) | set(days), key=lambda x: station(x, m)[0]):
        name, model = station(location, m)
        place, market = m["places"].get(location, {}), m["markets"].get(location)
        body = [f"Faction: {faction(place.get('faction'))}. Station model: {model or 'no station object in the save'}. "
                f"Shops as: {', '.join(sellers(model)).title() or 'unknown'}."]
        if market:
            body.append(f"Prices last updated {ago(m['clock'], market['updated'])}.")
        if place:
            body.append(f"Last visit: {'never' if not place['visited'] else ago(m['clock'], place['visited'])}. "
                        f"Person: {place['person'] or 'none'}. Position: {', '.join(f'{v:,.0f}' for v in place['position'])}.")
        body = [x for line in body for x in (line, "")]
        if market:
            rows = []
            for i in range(len(market["history"][-1])):
                past = [h[i] for h in market["history"]]
                price = market["reference"][i][0]
                if any(past):
                    rows.append((good(i + 1)[0], past[-1], min(past), max(past), price if price < 10**6 else None))
            body += ["**Market now**", ""] + table(["Good", "Now", "Low", "High", "Reference"], rows)
        if m["boards"].get(location):
            body += ["**Mission board**", ""] + table(["Title", "Client", "Target", "Reward", "Units", "Target position", "Text"], [
                (x["title"], x["client"], x["target"], x["reward"] or None, x["units"] or None,
                 "; ".join(", ".join(f"{v:,.0f}" for v in p) for p in x["points"]), key(x["text"])) for x in m["boards"][location]])
        past = days.get(location)
        if past:
            used = [i for i in range(len(next(iter(past.values())))) if any(v[i] for v in past.values())]
            body += ["**History by day**", ""] + table(["Day", *[good(i + 1)[0] for i in used]],
                                                       [(d, *[past[d][i] or None for i in used]) for d in sorted(past)])
        L += ["<details>", f"<summary>{name}</summary>", "", *body, "</details>", ""]
    return L
