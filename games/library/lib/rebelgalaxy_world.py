"""Matching saved locations to station objects, and what kind of shop each is."""
FACTIONS = (("MERCHANTSGUILD", ("MERCHANT GUILD",)), ("MERCENARIESGUILD", ("MERCENARY GUILD",)),
            ("MILITARY", ("HUMAN MILITARY",)), ("PIRATE", ("HUMAN PIRATE",)), ("SMUGGLING", ("SMUGGLERS",)),
            ("NEUTRAL", ("NEUTRAL", "HUMAN NEUTRAL")))


def station_of(location, stations):
    """Saved station object for a location record, as (name, model) or None."""
    for name in (location, f"{location} Station", f"{location} Outpost"):
        if name in stations:
            return name, stations[name]
    return None


def sellers(model):
    """Shop factions for a station model; taken from the model's name, so an inference."""
    return next((f for key, f in FACTIONS if key in model.replace(" ", "").upper()), ())
