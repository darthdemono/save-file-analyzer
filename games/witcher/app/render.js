// summary -> Markdown. A port of witcher/render.py, byte for byte.
export const NOTE = "_Made by Save File Analyzer. Figures worked out from the save rather than stored in it say so where they appear._";

const grp = (x) => (x === 0 ? 0 : x).toLocaleString("en-US", { maximumFractionDigits: 0, useGrouping: true });

/** Whole numbers print whole, whether the source held 5 or 5.0. */
export function n(v) {
  if (typeof v === "number") return Number.isInteger(v) ? grp(v) : v.toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  if (v === null || v === undefined) return "None";
  return String(v);
}

export const table = (head, rows) => ["| " + head.join(" | ") + " |", "|" + "---|".repeat(head.length), ...rows.map((r) => "| " + r.map(n).join(" | ") + " |")];
export const cell = (s) => String(s).replaceAll("|", "/").replaceAll("\n", " ");
const byCount = (c) => Object.entries(c).sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0));
const sumv = (d) => Object.values(d).reduce((a, b) => a + b, 0);

export const fold = (summary, lines) => ["<details>", `<summary>${summary}</summary>`, "", ...lines, "</details>", ""];
const has = (o) => Object.keys(o).length;

export function headOf(m) {
  const me = m.meta, ig = m.integrity;
  return [`- **Area:** ${me.area}`, `- **Header title:** ${me.title}`,
    `- **Difficulty setting:** ${n(me.difficulty)}`, `- **Modules loaded:** ${me.modules.join(", ")}`,
    `- **Files in the save:** ${n(me.files)}, ${n(me.bytes)} bytes`,
    `- **Read integrity:** ${n(ig.files)} files, ${n(ig.gffResources)} resources, ${n(ig.undecodedBytes)} undecoded bytes, ${n(ig.unreferencedBytes)} bytes of leftover table space that nothing points at`, ""];
}

const openSteps = (steps, prefix = "") => steps.flatMap((s) => {
  const path = prefix + cell(s.name);
  return [...(s.state === "open" ? [`- open: ${path}` + (s.optional ? " (optional)" : "")] : []), ...openSteps(s.steps, path + " > ")];
});
/** One line per quest: steps in order, sub-steps in brackets, done unless marked. */
const stepTree = (steps) => steps.map((s) => cell(s.name) + (s.state === "done" ? "" : ` (${s.state})`) + (s.optional ? " (optional)" : "") + (s.steps.length ? ` [${stepTree(s.steps)}]` : "")).join("; ");

export function now(m, h2) {
  const hero = m.hero, h3 = h2 + "#", t = hero.talentPoints;
  const L = [`${h2} Now: ${hero.name || "Hero"}, Day ${hero.day}, ${hero.time}`, "",
    `- **Level:** ${n(hero.level)}  ·  **Experience:** ${n(hero.experience)}  ·  **Gold:** ${n(hero.gold)} orens`,
    `- **Hit points:** ${n(hero.hitPoints)}  ·  **Endurance:** ${n(hero.endurance)}  ·  **Toxicity:** ${n(hero.toxicity)} of ${n(hero.toxicityCap)}`,
    `- **Talent points unspent:** bronze ${n(t.bronze)}, silver ${n(t.silver)}, gold ${n(t.gold)}  ·  quest talents: bronze ${n(t.questBronze)}, silver ${n(t.questSilver)}, gold ${n(t.questGold)}`,
    "- **Signs known:** " + (Object.entries(hero.signs).map(([k, x]) => `${k} ${x}`).join(", ") || "none") + (hero.activeSign ? `  ·  **selected:** ${hero.activeSign}` : ""),
    `- **Position:** ${hero.position.map(n).join(", ")} in area \`${hero.areaTag}\``];
  if (hero.trackedQuest) L.push(`- **Tracked quest:** ${hero.trackedQuest}` + (hero.trackedPhase ? `, phase ${hero.trackedPhase}` : ""));
  L.push("", `${h3} Equipment`, "", "_Effects and price are inferred from the item's own fields, not checked in game._", "",
    ...(hero.equipment.length ? table(["Item", "Kind", "Price", "Effects"], hero.equipment.map((i) => [cell(i.name), i.kind, i.cost, cell(i.effects.join(", "))])) : ["_nothing equipped_"]), "");
  const active = m.quests.list.filter((x) => x.state === "active");
  L.push(`${h3} Active quests (${n(active.length)})`, "");
  for (const x of active) {
    L.push(`#### ${cell(x.title)} (${x.act})`, "");
    if (x.phase || x.hint) L.push(cell([x.phase, x.hint].filter(Boolean).join(": ")), "");
    if (x.desc) L.push(cell(x.desc), "");
    const steps = openSteps(x.steps);
    if (x.unmet.length) steps.push("- still waiting for: " + x.unmet.map(cell).join("; "));
    if (steps.length) L.push(...steps, "");
  }
  return L;
}

export function places(m, h2, first = {}, history = {}) {
  const rows = m.world.map((mod) => {
    const s = mod.lastSeen;
    return [mod.module, first[mod.module] ?? "", s ? `Day ${s.day}, ${s.time}` : "", s ? s.kills : "", s ? s.weather : ""];
  });
  const L = [`${h2} Places`, "", "_Last there, kills and weather code come from the copy of Geralt frozen in each module (inferred for modules other than the current one)._", "",
    ...table(["Module", "First loaded", "Last there", "Kills by then", "Weather code"], rows), ""];
  for (const mod of m.world) {
    const body = history[mod.module] ? [...history[mod.module], ""] : [];
    body.push(...table(["Area", "Creatures", "Placeables", "Doors", "Waypoints", "Monsters", "Killed", "Loot in containers"],
      mod.areas.map((a) => [`${a.name || a.resref} (\`${a.resref}\`)`, a.creatures, a.placeables, a.doors, a.waypoints, a.monsters, a.monstersKilled, a.containerItems])), "");
    for (const [key, title] of [["notes", "Map labels"], ["left", "Quest items left behind"]]) {
      const lines = mod.areas.filter((a) => a[key].length).map((a) => `- \`${a.resref}\`: ` + a[key].map(cell).join(", "));
      if (lines.length) body.push(`**${title}**`, "", ...lines, "");
    }
    L.push(...fold(`Module ${mod.module}`, body));
  }
  return L;
}

export function people(m, h2, talked = {}) {
  const st = m.story, dialogs = m.hero.dialogs;
  return [`${h2} People`, "", `${n(st.npcList.length)} story characters tracked, ${n(has(dialogs))} dialogue files heard (${n(sumv(dialogs))} replies).`, "",
    ...fold("Story characters", [...table(["Character", "Phase now", "Phase before", "State code"], st.npcList.map((x) => [x.npc, x.phase || "", x.previous || "", x.state])), ""]),
    ...fold("Conversations", [...table(["Dialogue file", "First heard", "Replies"], Object.entries(dialogs).map(([k, v]) => [k, talked[k] ?? "", v])), ""])];
}

export function quests(m, h2, when = {}) {
  const q = m.quests;
  const L = [`${h2} Quests`, "", `- **${n(q.total)} quests in the journal database:** ` + Object.entries(q.states).map(([s, x]) => `${x} ${s}`).join(", "),
    `- **Journal pages read:** ${n(q.journalRead)} of ${n(q.journalEntries)}` + (q.unreadQuests.length ? `, unread in quests: ${q.unreadQuests.join(", ")}` : ""), "",
    ...table(["Part", "Completed", "Active", "Failed", "Not started"], Object.entries(q.byAct).map(([a, c]) => [a, c.completed ?? 0, c.active ?? 0, c.failed ?? 0, c["not started"] ?? 0])), ""];
  for (const act of Object.keys(q.byAct)) {
    const mine = q.list.filter((x) => x.act === act), begun = mine.filter((x) => x.state !== "not started"), body = [];
    if (begun.length) {
      body.push(...table(["Quest", "State", "Begun", "Ended"], begun.map((x) => [cell(x.title), x.state, ...(when[x.id] ?? ["", ""])])), "");
      body.push(...begun.filter((x) => x.state === "failed" && x.desc).map((x) => `- failed, ${cell(x.title)}: ${cell(x.desc)}`));
      const steps = begun.filter((x) => x.steps.length).map((x) => `- **${cell(x.title)}:** ${stepTree(x.steps)}`);
      if (steps.length) body.push("", "_Steps are the game's internal notes: in order, sub-steps in brackets, done unless marked._", "", ...steps, "");
    }
    const rest = mine.filter((x) => x.state === "not started").map((x) => cell(x.title));
    if (rest.length) body.push("Not started: " + rest.join("; "), "");
    L.push(...fold(`${act}: ${begun.length} of ${mine.length} started`, body));
  }
  return L;
}

export function stuff(m, h2) {
  const hero = m.hero, st = m.story, groups = {};
  for (const i of hero.inventory) { const g = i.market || "Other"; (groups[g] ??= {}); groups[g][i.name] = (groups[g][i.name] ?? 0) + i.count; }
  const total = hero.inventory.reduce((a, i) => a + i.count, 0);
  const L = [`${h2} Inventory, alchemy and books`, "",
    `${n(total)} items in ${n(hero.inventory.length)} stacks, ${n(hero.abilities.length)} abilities, ${n(hero.recipes.length)} recipes, ${n(hero.identified.length)} substances identified, ${n(hero.books.length)} books read.`, ""];
  let body = [];
  for (const g of Object.keys(groups).sort()) body.push(`**${g} (${n(sumv(groups[g]))})**`, "", ...table(["Item", "×"], byCount(groups[g])), "");
  const questItems = [...new Set(hero.inventory.filter((i) => i.quest).map((i) => i.name))].sort();
  if (questItems.length) body.push("**Quest items:** " + questItems.join(", "), "");
  L.push(...fold("Inventory", body));
  body = [hero.abilities.map((a) => a.name).join(", ") || "_none_", ""];
  if (hero.styles.length) body.push(...table(["Style", "Weapon", "Attacks", "Attack names"], hero.styles.map((s) => [s.id, s.weapon, s.attacks, cell(s.names.join(", "))])), "");
  L.push(...fold("Abilities and sword styles", body));
  body = ["**Identified:** " + (hero.identified.join(", ") || "none"), ""];
  if (hero.recipes.length) body.push(...table(["Recipe", "Base", "Ingredients"], hero.recipes.map((r) => [cell(r.name), r.base || "", Object.entries(r.ingredients).map(([k, x]) => `${k} ${x}`).join(", ")])), "");
  L.push(...fold("Alchemy", body));
  L.push(...fold("Books and scrolls read", [...hero.books.map((b) => `- ${b}`), ""]));
  L.push(...fold(`Kills (${n(hero.kills.total)})`, [...table(["Kind", "Count"], Object.entries(hero.kills.byKind)), ""]));
  const shops = st.stores.filter((s) => !s.storage);
  L.push(...fold(`Merchants (${n(shops.length)})`, [...table(["Merchant", "Stacks", "Items on sale", "Last used, day (inferred)"],
    shops.map((s) => [cell(s.tag), s.items.length, s.items.reduce((a, i) => a + i.count, 0), s.lastUsed || ""])), ""]));
  for (const s of st.stores.filter((s) => s.storage)) {
    L.push(...fold(`Storage ${s.tag}`, [...(s.items.length ? table(["Item", "×"], s.items.map((i) => [cell(i.name), i.count])) : ["_empty_"]), ""]));
  }
  return L;
}

export function appendix(m, h2, extra = []) {
  const st = m.story, v = m.variables, flags = Object.entries(st.flags);
  const L = [`${h2} Appendix`, "", `- **Story phase:** ${st.phases.join(", ")}  ·  **Map regions:** ${n(st.mapRegions)}  ·  **Modules visited:** ${st.modulesVisited.join(", ")}`,
    `- **${n(v.total)} script variables**, ${n(v.monologues)} monologue flags, ${n(v.cutscenes)} cutscene flags`, ""];
  L.push(...fold("Script variables", [...table(["Variable", "Value"], Object.entries(v.all).map(([k, x]) => [cell(k), cell(n(x))])), ""]));
  L.push(...fold(`Dialogue flags (${n(flags.length)}, meaning of the values unknown)`, [flags.map(([k, x]) => `${cell(k)} ${x}`).join(", "), ""]));
  const killed = st.spawns.filter((x) => x.killed);
  L.push(...fold(`Spawn sets with kills (${n(killed.length)}, inferred)`, [...table(["Set", "Creature", "Killed", "Spawned"], killed.map((x) => [x.set, x.template, x.killed, x.spawned])), ""]));
  L.push(...fold("Field census", ["_How often each field occurs in this save. Everything not spelled out above is engine or level data whose meaning is unused or unknown._", "",
    ...Object.entries(m.census).map(([g, c]) => `- **${g}:** ` + Object.entries(c).map(([k, x]) => `${k} ${n(x)}`).join(", ")), ""]));
  for (const [title, lines] of extra) L.push(...fold(title, lines));
  return L;
}

function journal(m, h2) {
  const entries = m.quests.journal;
  if (!entries.length) return [];
  const L = [`${h2} Journal`, "", "_Day and time are the in-game clock when the entry was written._", ""], by = new Map();
  for (const j of entries) { if (!by.has(j.day)) by.set(j.day, []); by.get(j.day).push(j); }
  for (const day of [...by.keys()].sort((a, b) => a - b)) {
    L.push(...fold(`Day ${day} (${by.get(day).length} entries)`, [...by.get(day).map((j) => `- ${j.time || ""} ${j.category}: ${cell(j.entry)}` + (j.read ? "" : " (unread)")), ""]));
  }
  return L;
}

export function md(m, source = null, heading = "#") {
  const h2 = heading + "#";
  const L = [`${heading} The Witcher save: ${m.meta.saveName}`, ""];
  if (source) L.push(`_Source: \`${source}\`_`, "");
  L.push(NOTE, "", ...headOf(m), ...now(m, h2), ...places(m, h2), ...people(m, h2), ...quests(m, h2), ...stuff(m, h2), ...journal(m, h2), ...appendix(m, h2));
  return L.join("\n").replace(/\s+$/, "") + "\n";
}
