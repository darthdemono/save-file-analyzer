// A folder of saves -> one history. A port of witcher/combine.py.
import { NOTE, appendix, fold, headOf, n, now, people, places, quests, stuff, table } from "./render.js";
import { dayLines, later, span, timeline } from "./days.js";

const SUFFIX = ".TheWitcherSave";
const cmp = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
const slotKey = (m) => (m.meta.slot !== null ? m.meta.slot : -1);
const sum = (a) => a.reduce((x, y) => x + y, 0);
const when = (t) => new Date(t * 1000).toISOString().slice(0, 16).replace("T", " ");
const order = (a, b) => a.mtime - b.mtime || slotKey(a) - slotKey(b) || cmp(a.file, b.file);
const byName = (f) => (f.endsWith(SUFFIX) ? f.slice(0, -SUFFIX.length) : f);

function progress(m) {
  // Everything here only ever grows in a straight playthrough. A quest that goes active to completed keeps its "began" entry.
  // Abilities are left out on purpose: potion effects are abilities too, and they come and go.
  const h = m.hero, s = new Set();
  for (const x of m.quests.list) {
    if (x.state !== "not started") s.add(`began:${x.id}`);
    if (x.state === "completed" || x.state === "failed") s.add(`${x.state}:${x.id}`);
  }
  for (const b of h.books) s.add("book:" + b);
  for (const r of h.recipes) s.add("recipe:" + r.template);
  for (const i of h.identified) s.add("seen:" + i);
  return s;
}

const signature = (m) => JSON.stringify([m.meta.area, m.hero.level, m.hero.experience, m.hero.gold, m.quests.states.completed ?? 0, m.quests.states.active ?? 0, m.quests.states.failed ?? 0,
  m.hero.abilities.length, m.hero.recipes.length, sum(m.hero.inventory.map((i) => i.count)), m.hero.books.length]);

const subset = (a, b) => [...a].every((x) => b.has(x));

function parents(snaps) {
  const prog = snaps.map(progress);
  return snaps.map((_, i) => { for (let j = i - 1; j >= 0; j--) if (subset(prog[j], prog[i])) return j; return null; });
}

function branches(snaps) {
  const par = parents(snaps);
  const kids = new Map();
  par.forEach((p, i) => { if (p !== null) kids.set(p, [...(kids.get(p) || []), i]); });
  const nodes = [], cur = {};
  par.forEach((p, i) => {
    if (p !== null && kids.get(p).length === 1 && p in cur) { cur[i] = cur[p]; nodes[cur[i]].push(i); }
    else { cur[i] = nodes.length; nodes.push([i]); }
  });
  const seen = new Set(), edges = [];
  par.forEach((p, i) => { if (p !== null && cur[p] !== cur[i]) { const e = `${cur[p]},${cur[i]}`; if (!seen.has(e)) { seen.add(e); edges.push([cur[p], cur[i]]); } } });
  edges.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  return [nodes, edges];
}

function chart(snaps) {
  const lab = snaps.map((m) => `d${m.meta.day}`);
  const series = (name, vals) => ["```mermaid", "xychart-beta", `  title "${name}"`, "  x-axis [" + lab.map((x) => `"${x}"`).join(", ") + "]", `  y-axis "${name}" 0 --> ${Math.max(...vals) || 1}`, "  line [" + vals.join(", ") + "]", "```", ""];
  return [...series("Level", snaps.map((m) => m.hero.level)), ...series("Gold (orens)", snaps.map((m) => m.hero.gold)),
    ...series("Quests completed", snaps.map((m) => m.quests.states.completed ?? 0)), ...series("Abilities", snaps.map((m) => m.hero.abilities.length))];
}

function progressOf(snaps) {
  const L = ["## Progress", "", "_Saves in time order look like one line, but loading an older save and playing on forks the run. A save's parent is the latest earlier one whose progress (quests, recipes, books, identified substances) it still contains._", ""];
  const [nodes, edges] = branches(snaps);
  L.push("```mermaid", "flowchart TD");
  nodes.forEach((ch, i) => {
    const a = snaps[ch[0]], z = snaps[ch[ch.length - 1]];
    L.push(`  n${i}["${span([a.meta.day, z.meta.day])}<br/>${ch.length} save${ch.length !== 1 ? "s" : ""} · level ${z.hero.level}<br/>${z.quests.states.completed ?? 0} quests done"]`);
  });
  L.push(...edges.map(([a, b]) => `  n${a} --> n${b}`), "```", "", ...chart(snaps));
  const rows = [];
  let prev = null;
  for (const m of snaps) { const s = signature(m); if (s === prev) rows[rows.length - 1].push(m); else { rows.push([m]); prev = s; } }
  const out = rows.map((ms) => {
    const m = ms[0], h = m.hero, q = m.quests.states;
    const saved = when(m.mtime) + (ms.length > 1 ? ` to ${when(ms[ms.length - 1].mtime)} (${ms.length} saves, no change)` : "");
    return [saved, `${m.meta.day}, ${m.meta.time}`, m.meta.slot, m.meta.area, h.level, h.experience, h.gold, q.completed ?? 0, q.active ?? 0, q.failed ?? 0, h.abilities.length, h.recipes.length, sum(h.inventory.map((i) => i.count))];
  });
  return [...L, ...fold("Saves", ["_Runs of consecutive saves where nothing tracked moved are collapsed to one row._", "",
    ...table(["Saved (UTC)", "Day", "Slot", "Area", "Level", "Experience", "Gold", "Done", "Active", "Failed", "Abilities", "Recipes", "Items"], out), ""])];
}

/** @param {{summary:object|null,name:string,size:number,mtime:number}[]} entries mtime in whole seconds */
export function combined(entries) {
  const skipped = entries.filter((e) => !e.summary).map((e) => e.name);
  const snaps = entries.filter((e) => e.summary).map((e) => ({ ...e.summary, file: e.name, bytes: e.size, mtime: e.mtime }));
  if (!snaps.length) throw new Error("no readable Witcher saves found");
  snaps.sort(order);
  const newest = snaps[snaps.length - 1];
  const [history, first, heads] = timeline(snaps, parents(snaps));
  const hero = newest.hero, done = newest.quests.states.completed ?? 0;
  const L = ["# The Witcher: Combined Playthrough Timeline", "",
    `Day ${hero.day}, ${hero.time}. ${n(snaps.length)} saves. Level ${hero.level}, ${n(hero.experience)} XP, ${n(hero.gold)} orens, ${done} quests done.`, "",
    NOTE, "",
    `_Newest save: ${newest.file}. File times ${when(snaps[0].mtime)} to ${when(newest.mtime)} UTC._`, "", ...headOf(newest),
    ...now(newest, "##"),
    "## Days", "", "_Days and times are the game's own clock. Something first seen in a save happened after that save's parent and no later than it, so a range is printed when the two fall on different days. Journal times are exact._", "",
    ...dayLines(history, heads)];
  const loaded = {}, areas = {}, talked = {};
  for (const { cat, key, w } of first.values()) {
    if (cat === "Talked") talked[key] = span(w);
    if (cat !== "Areas first loaded") continue;
    const [mod, area] = key;
    if (!loaded[mod] || later(w, loaded[mod]) < 0) loaded[mod] = w;
    const ws = (areas[mod] ??= new Map()), k = w.join(",");
    if (!ws.has(k)) ws.set(k, { w, v: [] });
    ws.get(k).v.push(area);
  }
  const past = Object.fromEntries(Object.entries(areas).map(([mod, ws]) => [mod, [...ws.values()].sort((a, b) => later(a.w, b.w)).map(({ w, v }) => `- ${span(w)}: first loaded ` + v.sort().map((a) => `\`${a}\``).join(", "))]));
  const ran = {};
  for (const q of newest.quests.list) {
    ran[q.id] = ["Quests begun", `Quests ${q.state}`].map((cat) => { const f = first.get(JSON.stringify([cat, q.id])); return f ? span(f.w) : ""; });
  }
  L.push(...places(newest, "##", Object.fromEntries(Object.entries(loaded).map(([k, w]) => [k, span(w)])), past), ...people(newest, "##", talked),
    ...quests(newest, "##", ran), ...stuff(newest, "##"), ...progressOf(snaps));
  const extra = [];
  if (skipped.length) extra.push(["Skipped files (not readable as Witcher saves)", [skipped.map((f) => `\`${f}\``).join(", "), ""]]);
  extra.push(["Save files", [...snaps.map((m) => `- \`${m.file}\`: ${when(m.mtime)} UTC, slot ${m.meta.slot}, level ${m.hero.level}, ${n(m.bytes)} bytes`), ""]]);
  L.push(...appendix(newest, "##", extra));
  return L.join("\n").replace(/\s+$/, "") + "\n";
}
