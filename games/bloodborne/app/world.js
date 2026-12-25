// Port of bloodborne/world.py: gates, NPC steps, cutscenes and key events from the event flag store. db_bb/world.json is the table.
import { isSet } from './flags.js'

const AREA_FIX = { '21_0': "Hunter's Dream" }
const label = (w, area) => AREA_FIX[area] || (w.areas && w.areas[area]) || (area ? 'map m' + area.replace('_', '_0') : 'global')

export function mapName(mapId, w) {
  const n = Number(mapId)
  const area = `${n >>> 24}_${(n >>> 16) & 0xff}`
  return n >>> 24 === 29 ? 'Chalice Dungeon' : AREA_FIX[area] || (w && w.areas && w.areas[area]) || null
}

function namesOf(rows, d, lay) {
  const seen = new Set()
  for (const r of rows) if (isSet(d, lay, r.flag)) seen.add(r.en || 'event ' + r.event)
  return [...seen]
}

export function readWorld(d, lay, w) {
  if (!w) return null
  const on = (r) => Boolean(isSet(d, lay, r.flag))
  const areas = new Map()
  for (const r of w.gates) { if (!areas.has(r.area)) areas.set(r.area, []); areas.get(r.area).push(r) }
  const byArea = [...areas.keys()].sort().map((a) => {
    const rows = areas.get(a)
    return { area: a, label: label(w, a), open: rows.filter(on).length, total: rows.length, events: namesOf(rows.filter(on), d, lay) }
  })
  const blocks = w.npcBlocks.map((b) => {
    const got = []
    for (let f = b.first; f <= b.last; f++) if (isSet(d, lay, f)) got.push(f)
    return { name: b.name, states: got.map((f) => b.meaning[String(f)] || 'state bit ' + (f - b.first)) }
  })
  return {
    gates: { open: byArea.reduce((a, x) => a + x.open, 0), total: w.gates.length, byArea },
    npc: { blocks, flagsSet: w.npcFlags.filter(on).length, flagsTotal: w.npcFlags.length },
    cutscenes: { seen: namesOf(w.cutscenes, d, lay), flagsSet: w.cutscenes.filter(on).length, total: w.cutscenes.length },
    keyEvents: { set: w.keyEvents.filter(on).length, total: w.keyEvents.length },
  }
}

export function worldDelta(a, b) {
  if (!a || !b) return { gates: {}, npc: [], cutscenes: [] }
  const before = new Map(a.gates.byArea.map((x) => [x.label, x.open]))
  const gates = {}
  for (const x of b.gates.byArea) if (x.open > (before.get(x.label) || 0)) gates[x.label] = x.open - (before.get(x.label) || 0)
  const old = new Set(a.npc.blocks.flatMap((x) => x.states.map((s) => x.name + '\0' + s)))
  const npc = b.npc.blocks.flatMap((x) => x.states.filter((s) => !old.has(x.name + '\0' + s)).map((s) => x.name + ': ' + s))
  return { gates, npc, cutscenes: b.cutscenes.seen.filter((c) => !a.cutscenes.seen.includes(c)) }
}

const NOISE = ['state saved', 'action removed', 'first activation', 'message', 'inspected']
export function worldLines(w) {
  if (!w) return []
  const g = w.gates
  const out = ['', `### Gates, doors and shortcuts (${g.open} of ${g.total} gate flags set)`, '',
    "_A gate flag is set by the script event that owns a door, lever, elevator or ladder; names are the game's event names, and one event can also set bookkeeping flags._", '',
    '| Area | Set | Events with a flag set |', '|---|---|---|']
  for (const a of g.byArea) {
    if (!a.open) continue
    const ev = a.events.filter((e) => !NOISE.some((n) => e.toLowerCase().includes(n)) && !e.startsWith('event '))
    out.push(`| ${a.label} | ${a.open} of ${a.total} | ${ev.length ? ev.slice(0, 6).join('; ') + (ev.length > 6 ? ' ...' : '') : ''} |`)
  }
  const rest = g.byArea.filter((a) => !a.open).map((a) => a.label)
  out.push('', rest.length ? 'No gate flag set yet in: ' + rest.join('; ') + '.' : 'Every area has a gate flag set.')
  const n = w.npc
  out.push('', `### NPC quest steps (${n.flagsSet} of ${n.flagsTotal} NPC flags set)`, '')
  for (const b of n.blocks) out.push(`- **${b.name}:** ${b.states.length ? b.states.join(', ') : 'no state flag set'}`)
  out.push('', '_Only the four NPCs whose state block the engine notes name are listed; the other NPC flags are counted, not named._')
  const c = w.cutscenes
  out.push('', `### Cutscenes and story events (${c.flagsSet} of ${c.total} cutscene flags set; ${w.keyEvents.set} of ${w.keyEvents.total} key-event flags set)`, '')
  out.push(...(c.seen.length ? c.seen.map((x) => '- ' + x) : ['None.']))
  return out
}
