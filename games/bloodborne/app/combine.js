// Port of bloodborne/combine.py: many summaries -> one history. sha1 is injected (node crypto or SubtleCrypto).
import { summarize, BloodborneError } from './reader.js'
import { render } from './render.js'
import { worldDelta } from './world.js'
import { chaliceDelta, chaliceKills, chaliceTaken } from './chalice.js'
import { pickupsTaken } from './pickups.js'

const STATS = ['vigor', 'endurance', 'strength', 'skill', 'bloodtinge', 'arcane']
const SNAP = /BB_(\d{4}-\d{2}-\d{2})_(\d{2})-(\d{2})-(\d{2})/
const BBPORT = /savedata-backups\/(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})(\d{2})/
const SLOT = /^userdata000\d$/
export const isSlotFile = (name) => SLOT.test(name.split('/').pop())
const cmp = (x, y) => (x < y ? -1 : x > y ? 1 : 0)   // code point order, the same as Python's sorted() on these strings
const fmt = (n) => Number(n).toLocaleString('en-US')
const signed = (n) => (n >= 0 ? `+${fmt(n)}` : `-${fmt(-n)}`)
const hms = (ms) => `${Math.floor(ms / 3600000)}:${String(Math.floor(ms / 60000) % 60).padStart(2, '0')}:${String(Math.floor(ms / 1000) % 60).padStart(2, '0')}`

// "BB_2026-11-24_12-45-04" or bbport's "20261122-114824" give the time; anything else uses the file's own mtime (ms)
export function stamp(path, mtimeMs = 0) {
  let m = SNAP.exec(path)
  if (m) return `${m[1]}T${m[2]}:${m[3]}:${m[4]}`
  m = BBPORT.exec(path)
  if (m) return `${m[1]}-${m[2]}-${m[3]}T${m[4]}:${m[5]}:${m[6]}`
  const d = new Date(mtimeMs), p = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`
}

const labelOf = (x) => `${x.name || x.id}` + (x.kind === 'weapon' && x.level ? ` +${x.level}` : '')
const gearOf = (s) => new Set(['inventory', 'storage'].flatMap((g) => ['weapons', 'armor'].flatMap((k) => s[g][k].map(labelOf))))
function amountsOf(s) {
  const out = new Map()
  for (const g of ['inventory', 'storage', 'keyItems']) for (const x of s[g].goods) { const k = x.name || String(x.id); out.set(k, (out.get(k) || 0) + x.amount) }
  return out
}
const gemText = (g) => `${g.shape || 'category ' + g.category} ${g.type}: ` + g.effects.map((e) => e.text || String(e.id)).join('; ')
function gained(now, before) {   // multiset difference, order kept
  const left = [...before], out = []
  for (const x of now) { const i = left.indexOf(x); if (i >= 0) left.splice(i, 1); else out.push(x) }
  return out
}

function step(a, b) {
  const sa = a._s, sb = b._s
  const ga = gearOf(sa), gb = gearOf(sb), ma = amountsOf(sa), mb = amountsOf(sb)
  const names = [...new Set([...ma.keys(), ...mb.keys()])].sort(cmp)
  const stats = {}
  for (const k of STATS) if (b.stats[k] !== a.stats[k]) stats[k] = b.stats[k] - a.stats[k]
  return {
    time: b.time, playMs: b.playtimeMs - a.playtimeMs, level: [a.level, b.level], echoes: [a.bloodEchoes, b.bloodEchoes], insight: [a.insight, b.insight], deaths: b.deaths - a.deaths, stats,
    bossesDefeated: b.bosses.filter((x) => !a.bosses.includes(x)),
    gear: { gained: [...gb].filter((x) => !ga.has(x)).sort(cmp), lost: [...ga].filter((x) => !gb.has(x)).sort(cmp) },
    goods: {
      new: names.filter((n) => !ma.has(n)).map((n) => `${n} x${mb.get(n)}`), gone: names.filter((n) => !mb.has(n)),
      changed: names.filter((n) => ma.has(n) && mb.has(n) && ma.get(n) !== mb.get(n)).map((n) => `${n} ${ma.get(n)} to ${mb.get(n)}`),
    },
    gems: gained(sb.gems.map(gemText), sa.gems.map(gemText)),
    lampsLit: sb.lanterns.lit.filter((x) => !sa.lanterns.lit.includes(x)),
    world: worldDelta(sa.world, sb.world),
    chalice: chaliceDelta(sa.chalice, sb.chalice),
    chaliceTaken: chaliceTaken(sa.chalice, sb.chalice),
    pickups: pickupsTaken(sa.pickups, sb.pickups),
    restored: b.playtimeMs < a.playtimeMs,
  }
}

const progressIn = (a, b) => b.playtimeMs >= a.playtimeMs && b.deaths >= a.deaths && a.bosses.every((x) => b.bosses.includes(x)) && a._s.lanterns.lit.every((x) => b._s.lanterns.lit.includes(x))

// Runs of snapshots; a snapshot's parent is the latest earlier one whose progress it still contains (reloading an older save forks the run)
function makeBranches(rows) {
  const parent = rows.map((r, i) => { for (let j = i - 1; j >= 0; j--) if (progressIn(rows[j], r)) return j; return null })
  const kids = rows.map((_, i) => parent.filter((p) => p === i).length)
  const runOf = [], runs = []
  parent.forEach((p, i) => {
    if (p === null || kids[p] !== 1) { runs.push({ parent: p === null ? null : runOf[p], members: [i] }); runOf.push(runs.length - 1) }
    else { runs[runOf[p]].members.push(i); runOf.push(runOf[p]) }
  })
  return runs.map((r, n) => {
    const a = rows[r.members[0]], z = rows[r.members[r.members.length - 1]]
    return { id: n, parent: r.parent, first: a.time, last: z.time, snapshots: r.members.length, playFrom: a.playtime, playTo: z.playtime, levelFrom: a.level, levelTo: z.level, bosses: z.bosses.length, lamps: z._s.lanterns.lit.length }
  })
}

// files: [{ path, bytes, mtimeMs }]
export async function history(files, db, sha1) {
  let rows = [], skipped = []
  let empty = 0
  const seen = new Map()
  const ordered = files.map((f) => ({ ...f, t: stamp(f.path, f.mtimeMs) })).sort((a, b) => cmp(a.t, b.t))
  for (const f of ordered) {
    let s
    try { s = summarize(f.bytes, '', db) } catch (e) {
      if (e instanceof BloodborneError) { skipped.push([f.path, e.message]); continue }
      throw e
    }
    if (s.empty) { empty++; continue }
    const digest = await sha1(f.bytes)
    if (seen.has(digest)) { seen.get(digest).copies++; continue }
    const row = { time: f.t, path: f.path, copies: 1, playtimeMs: s.header.playtimeMs, playtime: s.header.playtime, ...s.character, bosses: s.bosses.defeated, lamps: s.lanterns.lit.length, gates: s.world ? s.world.gates.open : 0, npcFlags: s.world ? s.world.npc.flagsSet : 0, chalice: s.chalice ? s.chalice.flagsSet : 0, pickups: s.pickups ? s.pickups.found : 0, kills: chaliceKills(s.chalice), _s: s }
    seen.set(digest, row)
    rows.push(row)
  }
  rows.sort((a, b) => cmp(a.time, b.time) || a.playtimeMs - b.playtimeMs)
  const notes = [], steps = []
  for (let i = 1; i < rows.length; i++) {
    const a = rows[i - 1], b = rows[i]
    for (const k of STATS) if (b.stats[k] < a.stats[k]) notes.push(`${b.time}: ${k} dropped from ${a.stats[k]} to ${b.stats[k]} (a respec, or a different character)`)
    if (b.name !== a.name) notes.push(`${b.time}: the name changed from ${a.name} to ${b.name}`)
    if (b.playtimeMs < a.playtimeMs) notes.push(`${b.time}: play time went back from ${a.playtime} to ${b.playtime}, so an older save was restored`)
    if (b.deaths < a.deaths) notes.push(`${b.time}: deaths went back from ${a.deaths} to ${b.deaths} (an older save was restored)`)
    const gone = a.bosses.filter((x) => !b.bosses.includes(x))
    if (gone.length) notes.push(`${b.time}: ${gone.join(', ')} no longer defeated (an older save was restored)`)
  }
  for (let i = 1; i < rows.length; i++) steps.push(step(rows[i - 1], rows[i]))
  const branches = makeBranches(rows)
  const firstSeen = new Map()
  for (const r of rows) for (const x of r.bosses) if (!firstSeen.has(x)) firstSeen.set(x, r.time)
  const lampSeen = new Map()
  for (const r of rows) for (const x of r._s.lanterns.lit) if (!lampSeen.has(x)) lampSeen.set(x, r.time)
  const chaliceSeen = []
  for (let i = 1; i < rows.length; i++) if (rows[i].chalice > rows[i - 1].chalice) chaliceSeen.push({ time: rows[i].time, flagsSet: rows[i].chalice, added: rows[i].chalice - rows[i - 1].chalice })
  const killSeen = new Map()
  for (const r of rows) for (const k of r.kills) { const key = JSON.stringify([k.label, k.layer]); if (!killSeen.has(key)) killSeen.set(key, { ...k, firstSeenDefeated: r.time }) }
  const latest = rows.length ? rows[rows.length - 1]._s : null
  for (const r of rows) { delete r._s; delete r.kills }
  return { snapshots: rows, emptySlots: empty, branches, skipped, notes, changes: steps, bossTimeline: [...firstSeen].map(([boss, t]) => ({ boss, firstSeenDefeated: t })),
    lampTimeline: [...lampSeen].map(([lamp, t]) => ({ lamp, firstSeenLit: t })), chaliceTimeline: chaliceSeen, chaliceKills: [...killSeen.values()], latest }
}

function stepLines(c) {
  const out = []
  if (c.restored) out.push('- **An older save was restored here**: play time went back, so the numbers below are against the snapshot before it.')
  if (c.level[0] !== c.level[1]) out.push(`- Level ${c.level[0]} to ${c.level[1]} (${signed(c.level[1] - c.level[0])})`)
  if (Object.keys(c.stats).length) out.push('- Stats: ' + Object.entries(c.stats).map(([k, v]) => `${k} ${signed(v)}`).join(', '))
  if (c.echoes[0] !== c.echoes[1]) out.push(`- Blood Echoes ${fmt(c.echoes[0])} to ${fmt(c.echoes[1])}`)
  if (c.insight[0] !== c.insight[1]) out.push(`- Insight ${c.insight[0]} to ${c.insight[1]}`)
  if (c.deaths) out.push(`- Deaths ${signed(c.deaths)}`)
  if (c.bossesDefeated.length) out.push('- Defeated: ' + c.bossesDefeated.join(', '))
  if (c.gear.gained.length) out.push('- New gear: ' + c.gear.gained.join(', '))
  if (c.gear.lost.length) out.push('- Gear gone: ' + c.gear.lost.join(', '))
  if (c.goods.new.length) out.push('- New items: ' + c.goods.new.join(', '))
  if (c.goods.gone.length) out.push('- Used up or gone: ' + c.goods.gone.join(', '))
  if (c.goods.changed.length) out.push('- Amounts: ' + c.goods.changed.join(', '))
  if (c.gems.length) out.push('- New blood gems and runes: ' + c.gems.join('; '))
  if (c.lampsLit.length) out.push('- Lamps lit: ' + c.lampsLit.join(', '))
  const wd = c.world
  if (Object.keys(wd.gates).length) out.push('- Gate flags opened: ' + Object.entries(wd.gates).map(([k, v]) => k + ' +' + v).join(', '))
  if (wd.npc.length) out.push('- NPC states: ' + wd.npc.join(', '))
  if (wd.cutscenes.length) out.push('- Cutscenes seen: ' + wd.cutscenes.join(', '))
  if (c.chalice) out.push(`- Chalice dungeon flags ${signed(c.chalice)}`)
  if (c.chaliceTaken.length) out.push('- Dungeon treasures taken: ' + c.chaliceTaken.join(', '))
  if (c.pickups.length) out.push('- Item pickups taken: ' + c.pickups.join(', '))
  return out.length ? out : ['- No change in the tracked values.']
}

const moveKey = (r) => JSON.stringify([r.level, r.deaths, r.insight, STATS.map((k) => r.stats[k]), r.bosses.length, r.lamps, r.gates, r.npcFlags, r.chalice, r.pickups])

function mermaid(br) {
  const out = ['```mermaid', 'flowchart TD']
  for (const b of br) {
    const span = b.snapshots === 1 ? b.playFrom : `${b.playFrom} to ${b.playTo}`
    const lv = b.levelFrom === b.levelTo ? `lv${b.levelFrom}` : `lv${b.levelFrom} to lv${b.levelTo}`
    out.push(`  n${b.id}["${span}<br/>${b.snapshots} snapshot${b.snapshots === 1 ? '' : 's'} · ${lv}<br/>${b.bosses} bosses · ${b.lamps} lamps"]`)
  }
  for (const b of br) if (b.parent !== null) out.push(`  n${b.parent} --> n${b.id}`)
  out.push('```')
  return out
}

const tenths = (ms) => {
  const t = Math.floor((ms * 10 + 1800000) / 3600000) // hours to one decimal, half up, in integers like the Python side
  return `${Math.floor(t / 10)}.${t % 10}`
}

function charts(pts) {
  if (pts.length < 2) return ['_Not enough snapshots to draw a chart._']
  const x = pts.map((r) => tenths(r.playtimeMs)).join(', ')
  const top = (vals) => (Math.floor(Math.max(...vals) / 10) + 1) * 10
  const lv = pts.map((r) => r.level)
  const bo = pts.map((r) => r.bosses.length)
  const lp = pts.map((r) => r.lamps)
  return ['```mermaid', 'xychart-beta', '    title "Level by play time (hours)"', `    x-axis [${x}]`, `    y-axis "Level" 0 --> ${top(lv)}`,
    `    line [${lv.join(', ')}]`, '```', '',
    '```mermaid', 'xychart-beta', '    title "Bosses defeated and lamps lit by play time (hours)"', `    x-axis [${x}]`,
    `    y-axis "Count" 0 --> ${top([...bo, ...lp])}`, `    line [${bo.join(', ')}]`, `    line [${lp.join(', ')}]`, '```']
}

export function renderHistory(h, db = {}) {
  const rows = h.snapshots
  const out = ['# Bloodborne: Combined Playthrough Timeline', '']
  if (!rows.length) return [...out, 'No saves with a character were found.', ''].join('\n')
  const first = rows[0], last = rows[rows.length - 1], s = h.latest
  out.push(`_Reconstructed from ${rows.length} distinct saves (${rows.reduce((a, r) => a + r.copies - 1, 0)} identical copies folded in), ${first.time} to ${last.time}. Every value comes from the save files; lamp and boss rows are event flags, which never clear._`, '',
    `_Span: ${first.playtime} (lv${first.level}) to ${last.playtime} (lv${last.level}). Final: ${last.bosses.length} of ${s.bosses.tracked} bosses, ${s.lanterns.lit.length} of ${s.lanterns.known} lamps._`, '', '---', '',
    `# Part 1: Current State (newest save: ${last.playtime}, lv${last.level})`, '')
  out.push(...render(s, db).split('\n').slice(2).map((ln) => (ln.startsWith('#') ? '#' + ln : ln)))
  out.push('', '# Part 2: Timeline', '', '## Branches', '',
    "_Saves sorted by play time look like one line, but reloading an older save and playing on forks the run. A snapshot's parent is the latest earlier one whose progress it still contains (play time, deaths, bosses and lamps never go down)._", '')
  const forks = h.branches.filter((b) => b.parent !== null).length
  out.push(forks ? `_${forks} fork${forks === 1 ? '' : 's'}._` : '_No forks: one straight line._', '', ...mermaid(h.branches))
  out.push('', '## Snapshots', '', '_Runs of consecutive snapshots where nothing tracked moved are collapsed to one row (echoes swing with every death, so they do not count as movement)._', '',
    '| Play time | Time | Lv | Deaths | Echoes | Insight | Vig | End | Str | Skl | Blt | Arc | Bosses | Lamps | Gates | NPC flags |', '|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|')
  const pts = []
  for (let i = 0; i < rows.length;) {
    let j = i
    while (j + 1 < rows.length && moveKey(rows[j + 1]) === moveKey(rows[i])) j++
    const r = rows[j]
    const when = j > i ? `${rows[i].playtime} - ${r.playtime} (${j - i + 1} snapshots, no change)` : r.playtime
    out.push(`| ${when} | ${r.time} | ${r.level} | ${r.deaths} | ${fmt(r.bloodEchoes)} | ${r.insight} | ` + STATS.map((k) => r.stats[k]).join(' | ') + ` | ${r.bosses.length} | ${r.lamps} | ${r.gates} | ${r.npcFlags} |`)
    pts.push(r)
    i = j + 1
  }
  out.push('', '## Progress charts', '', ...charts(pts))
  out.push('', '## Checks', '')
  if (h.notes.length) out.push(...h.notes.map((n) => `- ${n}`))
  else out.push('- Stats and play time only grow across the snapshots: a straight line.')
  out.push('', '## Bosses: first appearance', '')
  if (h.bossTimeline.length) out.push(...h.bossTimeline.map((b) => `- ${b.boss}: first seen defeated in the snapshot of ${b.firstSeenDefeated}`))
  else out.push('No boss defeated in any snapshot.')
  out.push('', '## Lamps: first appearance', '')
  if (h.lampTimeline.length) out.push(...h.lampTimeline.map((l) => `- ${l.lamp}: first seen lit in the snapshot of ${l.firstSeenLit}`))
  else out.push('No lamp lit in any snapshot.')
  out.push('', '## Chalice dungeons: flags set per snapshot', '')
  if (h.chaliceTimeline.length) out.push(...h.chaliceTimeline.map((c) => `- ${c.time}: ${c.flagsSet} chalice flags set (${signed(c.added)})`))
  else out.push('No chalice dungeon flag set in any snapshot.')
  out.push('', '## Chalice bosses seen defeated', '', '_A chalice dungeon keeps its boss flags only while it is loaded in an altar slot, so a kill shows here only when a snapshot was taken with that dungeon loaded. Glyph dungeons are named from the community catalogue when it knows the glyph; the boss flags are assumed to work as in the fixed dungeons._', '')
  if (h.chaliceKills.length) out.push(...h.chaliceKills.map((k) => `- ${k.label}, layer ${k.layer}: ${k.boss || 'boss name not known'} (first seen defeated in the snapshot of ${k.firstSeenDefeated})`))
  else out.push('No chalice boss shows as defeated in any snapshot.')
  if (h.changes.length) {
    out.push('', '## Between snapshots', '')
    for (const c of h.changes) out.push(`### ${c.time} (${c.playMs >= 0 ? '+' : '-'}${hms(Math.abs(c.playMs))} played since the previous snapshot)`, '', ...stepLines(c), '')
  }
  out.push(`- **Empty slots passed over:** ${h.emptySlots}`)
  if (h.skipped.length) {
    out.push('', `## Unreadable (${h.skipped.length})`, '')
    for (const [p, why] of h.skipped) { const parts = p.split('/'); out.push(`- ${parts[parts.length - 3] ?? ''}/${parts[parts.length - 1]}: ${why}`) }
  }
  return out.join('\n') + '\n'
}
