"""Pulls the facts out of the decoded game systems of one Frostpunk save."""
import collections, datetime

from lib.frostpunk_names import NEVER, UNIT, day, dicts, internal, name, num, pairs, text, when


def resources(s):
    eco, stats = s("Economy"), s("Statistics")
    stock = [(name(k), v) for k, v in pairs(eco.get("Resources")) if isinstance(v, dict)]
    daily = {}
    for field, label in (("ResourceEarnings", "earned"), ("ResourceSpendings", "spent")):
        by_day = collections.defaultdict(dict)
        for guid, series in pairs(stats.get(field)):
            for t, v in pairs(series):
                by_day[int(t / UNIT // 300)][name(guid)] = v
        daily[label] = sorted(by_day.items())
    fields = ("Amount", "TotalCap", "GatheredAmount", "TotalRecentEarnings", "TotalRecentSpendings", "Visible")
    samples = ("MinAmount", "MaxAmount", "Earnings", "Spendings", "Upkeep")
    return dict(
        daily=daily,
        historyAt=eco.get("HistoryPosition"),
        resources=[(k, *(v.get(f) for f in fields)) for k, v in stock],
        history={k: [tuple(h.get(f) for f in samples) for h in dicts(v.get("History"))] for k, v in stock},
    )


def story(s):
    """Diary, quests, decisions and fired events."""
    quests = []
    for number, q in pairs(s("Quest").get("Quests")):
        if isinstance(q, dict):
            goals = ", ".join(f"{g.get('Progress')}/{g.get('MaxProgress')}" for g in dicts(q.get("Objectives")))
            start, end = day(q.get("StartTime")), day(q.get("FinishTime"))
            quests.append((number, internal(q.get("Quest")), q.get("Result") or "running", start, end, goals))
    decisions = []
    for guid, v in pairs(s("Dilemma").get("DilemmaStates")):
        if isinstance(v, dict) and v.get("OccurrenceCount"):
            picked = "; ".join(f"{name(c)} ×{times}" for c, times in pairs(v.get("ChoicesSelectionCount")))
            decisions.append((v.get("LastOccurrenceTime", 0), internal(guid), v.get("OccurrenceCount"), picked))
    events = [(v.get("LastExecutionTime", 0), internal(k), v.get("ExecutionCount"))
              for k, v in pairs(s("GameEvent").get("EventExecutionStatus")) if isinstance(v, dict) and v.get("ExecutionCount")]
    diary = [(when(x.get("Time")), text(x.get("TextLocalized") or x.get("Text"), x.get("TextLocalizedArguments")),
              text(x.get("DescriptionLocalized") or x.get("Description"))) for x in dicts(s("Diary").get("DiaryLines"))]
    return dict(
        diary=diary,
        quests=quests,
        decisions=[(day(t), *rest) for t, *rest in sorted(decisions)],
        events=[(day(t), *rest) for t, *rest in sorted(events)],
    )


def people(s):
    lost, unrest, hope = s("LostAgent"), s("CitizenDiscontent"), s("CitizenHope")
    rescued = dicts(s("AbsentCitizen").get("RescuedSurvivors"))
    citizens = unrest.get("AverageDiscontentCitizenCount") or hope.get("AverageHopeCitizenCount") or 0
    changes = [(when(c.get("Time")), name(c.get("ChangeReason")), num(c.get("Change")), c.get("AffectedCitizenCount"))
               for c in dicts(unrest.get("RecentDiscontentChanges"))]
    mean = lambda total: num(total / citizens) if citizens else ""
    return dict(
        citizens=citizens,
        changes=changes,
        discontent=mean(unrest.get("TotalDiscontent", 0.0)),
        hope=mean(hope.get("TotalHope", 0.0)) if hope.get("HopeEnabled") else "not shown in this game state",
        deaths=lost.get("TotalDeathCount"),
        losses=lost.get("TotalLossCount"),
        absent=lost.get("TotalAbsentDeathCount"),
        causes=[(internal(k), v) for k, v in pairs(lost.get("LossOfTypeCount"))],
        rescued=len(rescued),
        rescuedFrom=collections.Counter(name(x.get("OriginTemplateGUID")) or "no origin recorded" for x in rescued).most_common(),
        gameplay=[(internal(k), num(v)) for k, v in pairs(s("GameplayStatistics").get("StatisticValues"))],
        needs=[(name(k), v) for k, v in pairs(s("CitizenNeeds").get("UnsatisfiedCitizenNeedCount"))],
    )


def progress(s):
    """Research, laws, policies, abilities, weather and expeditions."""
    tech, social, weather = s("Technology"), s("Sociotech"), s("Weather")
    current = (tech.get("TechnologyResearchProgress") or {}).get("Value")
    laws = [(k, v) for k, v in pairs(social.get("Sociotechs")) if isinstance(v, dict)]
    sites = pairs(s("ExpeditionSite").get("ExpeditionSitesOfTypeHighestState"))
    building = s("Building")
    return dict(
        researched=sorted(name(k) for k, v in pairs(tech.get("Technologies")) if v == "Researched"),
        technologies=[(name(k), internal(k), v) for k, v in pairs(tech.get("Technologies"))],
        researching=name(tech.get("TechnologyBeingResearched")),
        progress=current.get("CurrentValue") if isinstance(current, dict) else None,
        laws=sorted((day(v.get("ActivationTime")) or 0, name(k), internal(k)) for k, v in laws if v.get("State") != "Inactive"),
        lawStates=collections.Counter(v.get("State") for _, v in laws).most_common(),
        policies=sorted((internal(k), internal(v)) for k, v in pairs(s("Policy").get("CurrentPolicies"))),
        abilities=[(name(k), v.get("UseCount")) for k, v in pairs(s("Ability").get("AbilitiesGlobalData")) if isinstance(v, dict)],
        weather=[(when(t), internal(v)) for t, v in pairs(weather.get("WeatherTimeline"))],
        weatherNow=internal(weather.get("CurrentWeather")),
        expeditions=collections.Counter(v for _, v in sites).most_common(),
        sites=sorted((v, name(k)) for k, v in sites),
        buildings=(building.get("ActiveBuildingCount"), building.get("ConstructedBuildingCount")),
    )


def upkeep(s):
    """The game's own running-out estimates, the hope-side meters and the generator."""
    estimates = []
    for k, v in pairs(s("EconomicEstimates").get("ResourceEstimates")):
        left = v.get("TimeToRunOutOfResource")
        lasts = num(left / UNIT / 300) if isinstance(left, int) and 0 < left < NEVER // 2 else ""
        estimates.append((name(k), num(v.get("DailyIncome")), num(v.get("DailyUpkeep")), lasts))
    meters = [(name(k), num(v.get("Value")), "yes" if v.get("Enabled") else "no") for k, v in pairs(s("Alignment").get("Alignments"))
              if isinstance(v, dict) and not name(k).startswith("[TO BE REMOVED]")]
    generator = s("Generator")
    stability = (s("CitizenStability").get("Stability") or {}) if s("CitizenStability").get("StabilityEnabled") else {}
    heat = [("Generator steam level", name(generator.get("SteamLevel"))), ("Target steam level", name(generator.get("TargetSteamLevel"))),
            ("Highest steam level unlocked", name(generator.get("HighestUnlockedSteamLevel"))),
            ("Global heat zone modifier", s("Heat").get("GlobalHeatZoneModifier")),
            ("People in frostland shelters", s("FrostlandShelter").get("ShelteredPeopleCount")),
            ("Stability, base value", num(stability.get("Base")))]
    return dict(estimates=estimates, meters=meters, heat=heat)


def extract(meta, systems):
    s = lambda system: systems.get(system) if isinstance(systems.get(system), dict) else {}
    now = s("Time").get("CurrentTime", meta.get("GameTime", 0))
    version = meta.get("GameVersion")
    head = dict(
        city=meta.get("CityName"),
        save=meta.get("GameSaveName"),
        written=datetime.datetime.fromtimestamp(meta.get("Timestamp", 0)).strftime("%d-%m-%Y %H:%M"),
        version="{Major}.{Minor}.{Patch}".format(**version) if isinstance(version, dict) else "",
        scenario=text(meta.get("ScenarioDisplayName")),
        game=str(meta.get("GameId", ""))[:8],
        ironman=meta.get("IronmanMode"),
        difficulty=[(name(k), name(v)) for k, v in pairs(meta.get("Difficulty"))],
        now=when(now),
        day=day(now),
        temperature=s("Temperature").get("CurrentTemperature"),
        systems=len(systems),
    )
    return {**head, **people(s), **resources(s), **story(s), **progress(s), **upkeep(s)}
