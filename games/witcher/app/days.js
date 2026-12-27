// The history by in-game day. A port of witcher/days.py.
import { cell, n } from "./render.js";

const CATS = ["Quests begun", "Quests completed", "Quests failed", "Steps done", "Areas first loaded", "Journal", "Killed", "Conversations",
  "Books read", "Recipes learned", "Abilities learned", "Substances identified", "Saves"];
const cmp = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
export const span = ([a, b]) => (a === b ? `Day ${b}` : `Day ${a} to ${b}`);
export const later = (x, y) => x[1] - y[1] || x[0] - y[0];

const doneSteps = (steps, prefix) => steps.flatMap((s) => {
  const path = `${prefix} > ${s.name}`;
  return [...(s.state === "done" ? [path] : []), ...doneSteps(s.steps, path)];
});

/** [category, key, text] for everything this save can be first to hold. */
function facts(m) {
  const out = [];
  for (const q of m.quests.list) {
    const t = q.title;
    if (q.state === "not started") continue;
    out.push(["Quests begun", q.id, t]);
    if (q.state !== "active") out.push([`Quests ${q.state}`, q.id, t]);
    for (const s of doneSteps(q.steps, t)) out.push(["Steps done", q.id + s, s]);
  }
  for (const mod of m.world) for (const a of mod.areas) out.push(["Areas first loaded", [mod.module, a.resref], `${a.name || a.resref} (${mod.module})`]);
  const h = m.hero;
  for (const [cat, values] of [["Books read", h.books], ["Recipes learned", h.recipes.map((r) => r.name)],
    ["Abilities learned", h.abilities.map((a) => a.name)], ["Substances identified", h.identified]]) {
    for (const v of values) out.push([cat, v, v]);
  }
  return out;
}

export function timeline(snaps, parents) {
  const days = new Map(), first = new Map(), seenKills = new Set(), replies = new Map(), heads = new Map();
  const slot = (w) => { const k = w.join(","); if (!days.has(k)) days.set(k, { w, c: {} }); return days.get(k).c; };
  const add = (w, cat, text) => (slot(w)[cat] ??= []).push(text);
  const mark = (cat, key, w) => {
    const k = JSON.stringify([cat, key]);
    if (first.has(k)) return false;
    first.set(k, { cat, key, w });
    return true;
  };
  snaps.forEach((m, i) => {
    const d = m.meta.day, p = parents[i] ?? i - 1;
    const w = [p >= 0 ? Math.min(snaps[p].meta.day, d) : 1, d];
    for (const [cat, key, text] of facts(m)) if (mark(cat, key, w)) add(w, cat, text);
    for (const j of m.quests.journal) {
      if (mark("Journal", [j.day, j.time, j.category, j.entry], [j.day, j.day])) add([j.day, j.day], "Journal", `${j.time || ""} ${j.category}: ${j.entry}`.trim());
    }
    const kills = new Map();
    m.hero.killList.forEach((name, at) => {
      const k = JSON.stringify([at, name]);
      if (!seenKills.has(k)) { seenKills.add(k); kills.set(name, (kills.get(name) ?? 0) + 1); }
    });
    for (const [name, count] of kills) { const c = (slot(w).Killed ??= new Map()); c.set(name, (c.get(name) ?? 0) + count); }
    let fresh = 0, heard = 0;
    for (const [name, count] of Object.entries(m.hero.dialogs)) {
      if (count > (replies.get(name) ?? 0)) { heard += count - (replies.get(name) ?? 0); replies.set(name, count); }
      if (mark("Talked", name, w)) fresh++;
    }
    if (heard || fresh) add(w, "Conversations", `${fresh} new dialogue files, ${heard} replies heard`);
    add([d, d], "Saves", `${m.file} (${m.meta.time}, ${m.meta.area})`);
    heads.set(d, m);
  });
  return [days, first, heads];
}

export function dayLines(days, heads) {
  const L = [];
  let xp = 0;
  for (const { w, c } of [...days.values()].sort((a, b) => later(a.w, b.w))) {
    const kills = c.Killed ?? new Map();
    const head = [];
    if (c.Saves) {
      const m = heads.get(w[1]), h = m.hero, gain = h.experience - xp;
      head.push(`level ${h.level}`, `XP ${gain < 0 ? "-" : "+"}${n(Math.abs(gain))}`, `${n(h.gold)} orens`, `${m.quests.states.completed ?? 0} quests done`);
      xp = h.experience;
    }
    if (kills.size) head.push(`${[...kills.values()].reduce((a, b) => a + b, 0)} kills`);
    L.push(`### ${span(w)}`, "", head.join(", ") || "No save on this day.", "", "<details>", "<summary>What happened</summary>", "");
    for (const cat of CATS) {
      if (!(cat in c)) continue;
      let v = c[cat];
      if (cat === "Killed") v = [...v].sort((a, b) => b[1] - a[1] || cmp(a[0], b[0])).map(([k, x]) => `${k} ${x}`);
      else if (cat !== "Journal" && cat !== "Saves") v = [...v].sort();
      if (cat === "Areas first loaded") { // many areas share a display name
        const c2 = new Map();
        for (const x of v) c2.set(x, (c2.get(x) ?? 0) + 1);
        v = [...c2].map(([x, k]) => (k === 1 ? x : `${x} ×${k}`));
      }
      if (cat === "Steps done") { // grouped by quest, leaf names only; the whole tree is under Quests
        const by = new Map();
        for (const x of v) { const parts = x.split(" > "); if (!by.has(parts[0])) by.set(parts[0], []); by.get(parts[0]).push(parts[parts.length - 1]); }
        v = [...by].map(([t, s]) => `${t}: ${s.join(", ")}`);
      }
      L.push(`- **${cat}:** ` + v.map(cell).join("; "));
    }
    L.push("", "</details>", "");
  }
  return L;
}
