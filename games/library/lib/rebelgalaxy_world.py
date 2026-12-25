"""Station data in a Rebel Galaxy save: prices, price history and mission boards."""
import bisect, struct

GOODS, SAMPLES = 40, 16  # every location record holds 16 price samples of 40 commodity slots, newest last
MARKER = struct.pack("<II", GOODS, SAMPLES)
FACTIONS = (("MERCHANTSGUILD", ("MERCHANT GUILD",)), ("MERCENARIESGUILD", ("MERCENARY GUILD",)),
            ("MILITARY", ("HUMAN MILITARY",)), ("PIRATE", ("HUMAN PIRATE",)), ("SMUGGLING", ("SMUGGLERS",)),
            ("NEUTRAL", ("NEUTRAL", "HUMAN NEUTRAL")))


def markets(d, plain):
    """{location: {"history": [16 lists of 40 prices], "reference": [(price, factor, factor)]}}."""
    ends = [o + 2 + len(t.encode()) for o, t in plain]
    out, p = {}, d.find(MARKER)
    while p >= 0:
        i = bisect.bisect_right(ends, p) - 1
        start = p + 8
        if i >= 0 and len(d) >= start + 4 * GOODS * SAMPLES + 16 * GOODS:
            history = [struct.unpack_from(f"<{GOODS}I", d, start + 4 * GOODS * k) for k in range(SAMPLES)]
            ref = [struct.unpack_from("<Iff", d, start + 4 * GOODS * SAMPLES + 16 * k) for k in range(GOODS)]
            if any(map(any, history)):
                out[plain[i][1]] = {"history": history, "reference": ref}
        p = d.find(MARKER, p + 4)
    return out


def boards(plain):
    """{offering station: [(title, client, target, text)]}; each mission is five strings in a row."""
    out = {}
    for j in range(1, len(plain) - 3):
        (_, title), (o, text), (o2, client), (o3, target), (o4, station) = plain[j - 1 : j + 4]
        if len(text) > 70 and " " in text and len(title) < 60 and len(station) < 45 \
                and o2 == o + 2 + len(text.encode()) and o3 == o2 + 2 + len(client.encode()) and o4 == o3 + 2 + len(target.encode()):
            out.setdefault(station, []).append((title, client, target, text))
    return out


def station_of(location, stations):
    """Saved station object for a location record, as (name, model) or None."""
    for name in (location, f"{location} Station", f"{location} Outpost"):
        if name in stations:
            return name, stations[name]
    return None


def sellers(model):
    """Shop factions for a station model; taken from the model's name, so an inference."""
    return next((f for key, f in FACTIONS if key in model.replace(" ", "").upper()), ())
