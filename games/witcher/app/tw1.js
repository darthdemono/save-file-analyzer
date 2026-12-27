// The Witcher 1 summary: a port of witcher/tw1.py. One JSON-able object per save.
const ENGLISH = [4, 2, 6, 0];
const cmp = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

/** Python's round(): halves go to the even neighbour. */
export function pyRound(x, nd = 0) {
  const m = 10 ** nd, y = x * m, fl = Math.floor(y), d = y - fl;
  const r = (d === 0.5 ? (fl % 2 === 0 ? fl : fl + 1) : Math.round(y)) / m;
  return r === 0 ? 0 : r; // never -0
}

export function loc(v, order = ENGLISH) {
  if (!v) return "";
  const d = new Map(v.strings);
  for (const i of order) if (d.get(i)) return d.get(i);
  return "";
}

export function pretty(s) {
  s = s.replaceAll("_", " ").replaceAll("-", " ").replace(/(?<=[a-z])(?=[A-Z0-9])|(?<=[0-9])(?=[A-Za-z])/g, " ");
  return s.replace(/\s+/g, " ").trim();
}

const add = (c, k, n = 1) => { c[k] = (c[k] ?? 0) + n; };
export function label(s) {
  const p = pretty(String(s));
  return p.slice(0, 1).toUpperCase() + p.slice(1);
}

export function srt(c, limit) {
  const items = Object.entries(c).sort((a, b) => b[1] - a[1] || cmp(a[0], b[0]));
  return Object.fromEntries(limit ? items.slice(0, limit) : items);
}
const sum = (a) => a.reduce((x, y) => x + y, 0);
const truthy = (x) => !(x === null || x === undefined || x === 0 || x === "" || x === false);

const ACT_OF = { prologue1: "Prologue", act1: "Act 1", act2: "Act 2", act3: "Act 3", act4: "Act 4", act5: "Act 5", epilogue: "Epilogue" };
export const ACTS = ["Prologue", "Act 1", "Act 2", "Act 3", "Act 4", "Act 5", "Epilogue", "Other"]; // the quest's own MotherDB field

const two = (x) => String(x).padStart(2, "0");
/** Stored day (0-based) and milliseconds into it -> [day number, "HH:MM"]. One game hour lasts mph real minutes. */
export function clock(day, ms, mph) {
  if (!mph) return [day + 1, null];
  ms ||= 0;
  return [day + 1, two(Math.floor(ms / (mph * 60000))) + ":" + two(Math.floor((ms % (mph * 60000)) / (mph * 1000)))];
}
const mphOf = (save) => save.modules.map((m) => m.ifo && m.ifo.root.get("Mod_MinPerHour")).find((v) => v);
const titleOf = (it, db) => { const t = it.get("TemplateResRef") || ""; return loc(it.get("LocalizedName")) || (db.items[t] || {}).name || pretty(t); };
const list = (s, k) => s.get(k) || [];

function itemRow(it, db) {
  const t = it.get("TemplateResRef") || "";
  const name = titleOf(it, db);
  const effects = ["WpnAbilitySelf", "WpnAbilityOpp", "ItemAbilities", "GreaseAbilities"].flatMap((k) => list(it, k).map((a) => pretty(a.get("RnAbName") || "")));
  const base = String(it.get("BaseItem"));
  const market = db.marketcat[String(it.get("MarketCat"))];
  return { name, template: t, kind: label(db.baseitems[base] ?? base), market: market ? label(market) : "", count: it.get("StackSize") || 1, quest: truthy(it.get("QuestItem")), cost: it.get("CustomCost") || 0, effects };
}

function heroOf(save, db) {
  const h = save.hero.root, g = (k) => h.get(k);
  const areas = new Map();
  for (const m of save.modules) if (m.ifo) for (const a of m.ifo.root.get("Mod_Area_list") || []) areas.set(a.get("ObjectId"), a.get("Area_Name"));
  const spells = {};
  for (const sp of g("KnownList0") || []) {
    const info = db.spells[String(sp.get("Spell"))];
    if (info) spells[info.sign] = Math.max(spells[info.sign] ?? -1, info.level);
    else spells["Spell " + sp.get("Spell")] = 0;
  }
  const active = db.spells[String(g("ActiveSpellID"))];
  const inv = (g("ItemList") || []).map((i) => itemRow(i, db));
  const eq = (g("Equip_ItemList") || []).map((i) => ({ ...itemRow(i, db), slot: i.get("WeaponSlot") }));
  const kc = {};
  for (const x of g("KillList") || []) add(kc, (x.get("OppTag") || "").split(";")[0]);
  const styles = (g("StyleList") || []).map((st) => ({ id: st.get("StyleID"), weapon: st.get("StyleWeaponType"), attacks: sum(st.fields.filter(([, t]) => t === 15).map(([, , v]) => v.length)),
    names: st.fields.filter(([, t]) => t === 15).flatMap(([, , v]) => v.map((f) => f.get("StyleAttackName")).filter(Boolean)) }));
  const recipes = (g("AlchKnowledge") || []).map((r) => {
    const name = r.get("AlchRecipName") || "";
    const ing = {};
    for (const k of ["Vitriol", "Rebis", "Aether", "Quebrith", "Hydragenum", "Vermilion", "Albedo", "Nigredo", "Rubedo"]) if (r.get(k)) ing[k] = r.get(k);
    return { name: (db.items[name] || {}).name || pretty(name), template: name, base: r.get("AlchBaseType"), ingredients: ing };
  });
  const books = (g("READBOOK_lst") || []).map((x) => { const t = x.get("READBOOK_tmpl"); return (db.items[t] || {}).name || pretty(t); });
  const kinds = {};
  for (const [k, v] of Object.entries(kc)) kinds[pretty(k)] = v;
  const tp = (k) => g(k);
  const [day, time] = clock(g("RegDay") || 0, g("RegTime"), mphOf(save));
  return {
    day, time, killList: (g("KillList") || []).map((x) => pretty((x.get("OppTag") || "").split(";")[0])),
    dialogs: Object.fromEntries((g("drss_dialog") || []).map((d) => [d.get("drss_dialogname"), list(d, "drss_replies").length])),
    name: loc(g("FirstName")), level: g("ExpLevel"), experience: g("Experience"), gold: g("Gold"),
    hitPoints: g("CurrentHitPoints"), endurance: g("CurrentEndurance"), toxicity: pyRound(g("CurrentToxicity") || 0, 1), toxicityCap: g("CurrentToxinCap"),
    talentPoints: { bronze: tp("TalentBronze"), silver: tp("TalentSilver"), gold: tp("TalentGold"), questBronze: tp("QTalentBronze"), questSilver: tp("QTalentSilver"), questGold: tp("QTalentGold") },
    advancementPoints: g("AdvPointsRemain"),
    position: [pyRound(g("XPosition") || 0), pyRound(g("YPosition") || 0), pyRound(g("ZPosition") || 0)],
    areaTag: areas.get(g("AreaId")) ?? null,
    signs: Object.fromEntries(Object.entries(spells).sort((a, b) => cmp(a[0], b[0]))), activeSign: active ? active.sign : null,
    abilities: (g("CharAbilities") || []).map((x) => ({ name: pretty(x.get("RnAbName")), stack: x.get("RnAbStk") || 0 })), styles,
    books: [...books].sort(), identified: (g("AlchIdent") || []).map((x) => { const t = x.get("AlchSubstance"); return (db.items[t] || {}).name || pretty(t); }).sort(),
    recipes, kills: { total: sum(Object.values(kc)), byKind: srt(kinds) },
    inventory: inv, equipment: eq, reputationEntries: (g("PersonalRepList") || []).length,
    trackedQuest: g("DiaryTrackedQues") || null, trackedPhase: g("DiaryTrackedPhas") || null,
  };
}

const stateOf = (p) => (truthy(p.get("Completed")) ? "done" : truthy(p.get("Failed")) ? "failed" : "open");
const stepsOf = (phases) => phases.filter((p) => p.get("Name")).map((p) => ({ name: p.get("Name"), state: stateOf(p), optional: truthy(p.get("Optional")), steps: stepsOf(list(p, "Phases")) }));
/** Names of the conditions the phase still waits for (the Type numbers are unknown). */
const unmet = (phase) => (phase ? list(phase, "Conditions").flatMap((c) => list(c, "Parameters").filter((x) => x.get("P1") && !truthy(x.get("MarkedAsTrue"))).map((x) => x.get("P1"))) : []);

function questsOf(save) {
  const out = [];
  for (const q of save.quests) {
    const r = q.gff.root, mp = (r.get("MainPhase") || [null])[0];
    if (mp === null || mp === undefined) continue;
    const phases = mp.get("Phases") || [], cur = mp.get("CurrPhase");
    const cp = Number.isInteger(cur) && cur >= 0 && cur < phases.length ? phases[cur] : null;
    const began = truthy(mp.get("QuestBegan")), done = truthy(mp.get("Completed")), failed = truthy(mp.get("Failed"));
    const state = failed ? "failed" : done ? "completed" : began ? "active" : "not started";
    const desc = state === "active" ? loc(mp.get("LocDescription")) : state === "failed" ? loc(mp.get("FailedLocDesc")) : "";
    out.push({
      id: q.id, act: ACT_OF[r.get("MotherDB")] ?? "Other", title: loc(r.get("QuestLocName")) || loc(mp.get("LocName")) || pretty(q.id),
      state, primary: truthy(r.get("Primary")), phases: phases.length, phasesDone: phases.filter((p) => truthy(p.get("Completed"))).length,
      phase: (cp ? loc(cp.get("LocPhaseName")) : "") || null, hint: (cp ? loc(cp.get("LocShortDescript")) : "") || null,
      desc: desc || null, unmet: state === "active" ? [...unmet(mp), ...unmet(cp)] : [], steps: stepsOf(phases),
    });
  }
  out.sort((a, b) => cmp(a.id, b.id));
  return out;
}

function journalOf(save, journal) {
  const mph = mphOf(save);
  return journal.map((j) => {
    const entry = j.get("Entry") || "", i = entry.indexOf(":");
    const [day, time] = clock(j.get("EntryCD") || 0, j.get("EntryTOD"), mph);
    return { day, time, category: i < 0 ? "Other" : label(entry.slice(0, i)), entry: i < 0 ? entry : entry.slice(i + 1), read: truthy(j.get("EntryRead")) };
  });
}

function storesOf(smm, db) {
  return (smm ? smm.get("StoreList") || [] : []).map((s) => ({ tag: (s.get("Tag") || "").split(";")[0], storage: truthy(s.get("IsStorage")),
    lastUsed: list(s, "VarTable").filter((v) => v.get("Name") === "iLastDayUsed").map((v) => v.get("Value") + 1)[0] ?? null,
    items: (s.get("ItemList") || []).map((i) => itemRow(i, db)).map((r) => ({ name: r.name, count: r.count })) }));
}

/** The module's frozen copy of Geralt: the last time he was in it. */
function lastSeen(ifo) {
  const r = ifo.root, p = (r.get("Mod_PlayerList") || [null])[0];
  if (!p) return null;
  const [day, time] = clock(p.get("RegDay") || 0, p.get("RegTime"), r.get("Mod_MinPerHour"));
  const areas = new Map(list(r, "Mod_Area_list").map((a) => [a.get("ObjectId"), a.get("Area_Name")]));
  return { day, time, experience: p.get("Experience"), kills: list(p, "KillList").length, area: areas.get(p.get("AreaId")) ?? null, weather: r.get("Mod_CurrWeather") };
}

function worldOf(save, db) {
  return save.modules.map((m) => {
    const areas = Object.keys(m.areas).sort().map((name) => {
      const are = m.areas[name].ARE, git = m.areas[name].GIT;
      const row = { resref: name, name: are ? loc(are.root.get("Name")) : "", creatures: 0, placeables: 0, doors: 0, waypoints: 0, monsters: 0, monstersKilled: 0, containerItems: 0, notes: [], left: [] };
      if (git) {
        const gr = git.root, pl = list(gr, "Placeable List"), mn = list(gr, "MonsterNPCs"), wp = list(gr, "WaypointList");
        row.creatures = list(gr, "Creature List").length;
        row.placeables = pl.length;
        const held = pl.flatMap((p) => list(p, "ItemList"));
        row.containerItems = sum(held.map((i) => i.get("StackSize") || 1));
        row.left = [...held, ...list(gr, "List")].filter((i) => truthy(i.get("QuestItem"))).map((i) => `${titleOf(i, db)} ×${i.get("StackSize") || 1}`);
        row.doors = list(gr, "Door List").length;
        row.waypoints = wp.length;
        row.notes = wp.filter((w) => truthy(w.get("MapNoteEnabled"))).map((w) => loc(w.get("MapNote"))).filter(Boolean);
        row.monsters = mn.length;
        row.monstersKilled = mn.filter((x) => truthy(x.get("WasKilled"))).length;
      }
      return row;
    });
    return { module: m.name, areas, scripts: m.scripts, lastSeen: m.ifo ? lastSeen(m.ifo) : null };
  });
}

/** How many times each field occurs, per resource type: the record of everything the report does not spell out. */
function censusOf(save) {
  const groups = { player: [save.hero], quests: save.quests.map((q) => q.gff), questdb: [save.qdb], mapstate: [save.smm],
    module: save.modules.map((m) => m.ifo), areas: save.modules.flatMap((m) => Object.values(m.areas).flatMap((a) => Object.values(a))) };
  const out = {};
  for (const [name, gffs] of Object.entries(groups)) {
    const c = new Map();
    for (const g of gffs) if (g) for (let i = 0; i < g.fc; i++) { const l = g.labels[g.v.getUint32(g.fo + i * 12 + 4, true)]; c.set(l, (c.get(l) ?? 0) + 1); }
    out[name] = Object.fromEntries([...c].sort((a, b) => cmp(a[0], b[0])));
  }
  return out;
}

function spawnsOf(smm) {
  return (smm ? smm.get("MonsterNPCs") || [] : []).flatMap((x) => list(x, "SpawnPhases").filter((p) => truthy(p.get("NumKilled")) || truthy(p.get("SpawnedSoFar")))
    .map((p) => ({ set: x.get("MonsterNPC"), template: p.get("Template"), note: p.get("Identifier") || "", killed: p.get("NumKilled") || 0, spawned: p.get("SpawnedSoFar") || 0 })));
}

export function summarize(save, db) {
  const h = save.header, a = save.audit;
  const smm = save.smm ? save.smm.root : null, qdb = save.qdb ? save.qdb.root : null;
  const qs = questsOf(save);
  const states = {};
  for (const q of qs) add(states, q.state);
  const byAct = {};
  for (const act of ACTS) { const c = {}; for (const q of qs) if (q.act === act) add(c, q.state); if (Object.keys(c).length) byAct[act] = Object.fromEntries(Object.entries(c).sort((x, y) => cmp(x[0], y[0]))); }
  const mnum = /^(\d+)/.exec(save.saveName);
  const variables = {};
  for (const m of save.modules) if (m.ifo) for (const v of m.ifo.root.get("VarTable") || []) variables[v.get("Name")] = v.get("Value");
  for (const v of save.hero.root.get("VarTable") || []) variables[v.get("Name")] = v.get("Value");
  const all = {};
  for (const k of Object.keys(variables).sort()) if (k && ["number", "string"].includes(typeof variables[k])) all[k] = variables[k];
  const unread = qdb ? (qdb.get("JournalQ") || []).map((x) => x.get("UnReadQName")) : [];
  const journal = qdb ? qdb.get("Journal") || [] : [];
  const hero = heroOf(save, db);
  return {
    meta: { day: hero.day, time: hero.time, saveName: save.saveName, slot: mnum ? Number(mnum[1]) : null, area: h.area, title: h.title, files: save.files.length, modules: save.modules.map((m) => m.name), bytes: a.fileBytes,
      difficulty: smm ? smm.get("GameDiffSetting") : null, startingModule: smm ? smm.get("StartingMod") : null, note: save.note.trim() },
    integrity: { files: save.files.length, gffResources: a.gffs, undecodedBytes: a.gapBytes + a.erfGap + a.headerUndecoded, unreferencedBytes: a.gffUnreferenced },
    hero,
    quests: { total: qs.length, states: Object.fromEntries(Object.entries(states).sort((x, y) => cmp(x[0], y[0]))), byAct, list: qs, journalEntries: journal.length,
      journalRead: journal.filter((j) => truthy(j.get("EntryRead"))).length, unreadQuests: [...unread].sort(), journal: journalOf(save, journal) },
    story: { phases: qdb ? qdb.fields.filter(([k]) => k === "StoryPhase").map(([, , v]) => String(v)) : [],
      npcList: (smm ? smm.get("StoryNPC_list") || [] : []).map((x) => ({ npc: x.get("StoryNPC"), phase: x.get("StoryPhase"), previous: x.get("PrevStoryPhase"), state: x.get("FSMState") })),
      flags: Object.fromEntries((smm ? smm.get("DlgFlagList") || [] : []).map((x) => [x.get("DlgFlagName"), x.get("DlgFlagValue")])), spawns: spawnsOf(smm),
      modulesVisited: smm ? (smm.get("Meta_Mod_list") || []).map((x) => x.get("Mod_Name")) : [], mapRegions: smm ? (smm.get("MapWorldRegions") || []).length : 0, stores: storesOf(smm, db) },
    variables: { total: Object.keys(variables).length, all, monologues: Object.keys(variables).filter((k) => k && k.startsWith("bMonologue")).length,
      cutscenes: Object.keys(variables).filter((k) => k && k.toLowerCase().includes("played")).length },
    world: worldOf(save, db),
    census: censusOf(save),
  };
}
