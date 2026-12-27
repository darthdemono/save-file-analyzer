"""Matching saved locations to station objects, and what kind of shop each is."""
FACTIONS = (("MERCHANTSGUILD", ("MERCHANT GUILD",)), ("MERCENARIESGUILD", ("MERCENARY GUILD",)),
            ("MILITARY", ("HUMAN MILITARY",)), ("PIRATE", ("HUMAN PIRATE",)), ("SMUGGLING", ("SMUGGLERS",)),
            ("NEUTRAL", ("NEUTRAL", "HUMAN NEUTRAL")))


def station_of(location, stations, ident=None, by_id={}):
    """Saved station object for a location record, as (name, model) or None. The object id wins over the name."""
    if ident in by_id:
        return by_id[ident]
    for name in (location, f"{location} Station", f"{location} Outpost"):
        if name in stations:
            return name, stations[name]
    return None


def sellers(model):
    """Shop factions for a station model; taken from the model's name, so an inference."""
    return next((f for key, f in FACTIONS if key in model.replace(" ", "").upper()), ())
