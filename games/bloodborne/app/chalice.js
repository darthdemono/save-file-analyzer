// Port of bloodborne/chalice.py: chalice dungeon flags from the event flag store, named where the loaded dungeon has a fixed layout.
import { POOL_AFTER_AOB, BLOCK, MAPS, MAP_TYPES, isSet } from './flags.js'

const TYPES = [1, 5, 6, 7]
const RECORD_MAP = 12, BOSS_BIT = 1800, HEADSTONE = 88328, HEADSTONE_SIZE = 125
// [the altar record's seed bytes 12 to 19 as hex, the glyph db_bb/glyphs.json has for them]
const recordIn = (d, lay, slot, table) => {
  const at = lay.inventory + HEADSTONE + slot * HEADSTONE_SIZE
  const key = [...d.slice(at + 12, at + 20)].map((b) => b.toString(16).padStart(2, '0')).join('')
  return [key, (table && table[key]) || null]
}
const block = (lay, slot, t, zone) => lay.aob + POOL_AFTER_AOB + (zone * 115 + 50 + 23 * MAP_TYPES.indexOf(t) + MAPS.length + slot) * BLOCK
const bit = (d, lay, slot, t, flag) => !!(d[block(lay, slot, t, Math.floor(flag / 1000)) + ((flag % 1000) >> 3)] & (0x80 >> ((flag % 1000) & 7)))

// [the loaded map as hex, what the slot says about it when it is one of the fixed dungeons]
function dungeonIn(d, lay, slot, table) {
  const at = block(lay, slot, 9, 0) + RECORD_MAP
  const key = [...d.slice(at, at + 4)].map((b) => b.toString(16).padStart(2, '0')).join('')
  const m = table && table[key]
  if (!m) return [key, null]
  const taken = [], left = []
  for (const t of m.treasures) (t.slot ? bit(d, lay, slot, 5, t.flag) : isSet(d, lay, t.flag) ? true : false) ? taken.push({ layer: t.layer, items: t.items }) : left.push({ layer: t.layer, items: t.items })
  const bosses = m.bosses.map((boss, i) => ({ layer: i + 1, boss, defeated: bit(d, lay, slot, 1, BOSS_BIT + i) }))
  return [key, { chalice: m.chalice, bosses, taken, left }]
}
// Layers 1 to 4 whose boss flag (type 1, bit 1800 + layer - 1) is set in the slot's loaded dungeon.
const layerDeadIn = (d, lay, slot) => [1, 2, 3, 4].filter((n) => bit(d, lay, slot, 1, BOSS_BIT + n - 1))
const bits = (n) => { let c = 0; for (; n; n &= n - 1) c++; return c }

// Dungeon lamps (flag 7290020n, map 29) live in the instance's own type 7 block at the same zone and bit.
const layers = (d, lay, slot, lamps) => {
  const at = lay.aob + POOL_AFTER_AOB + (50 + 23 * MAP_TYPES.indexOf(7) + MAPS.length + slot) * BLOCK
  return lamps.filter((x) => Math.floor(x.flag / 1000) === 72900 && d[at + ((x.flag % 1000) >> 3)] & (0x80 >> ((x.flag % 1000) & 7))).map((x) => x.name)
}

export function readChalice(d, lay, lamps = [], table, glyphTable, lineupTable) {
  const slots = []
  for (let i = 0; i < 6; i++) {
    const byType = {}
    let total = 0
    for (const t of TYPES) {
      let n = 0
      for (let z = 0; z < 10; z++) {
        const key = z * 115 + 50 + 23 * MAP_TYPES.indexOf(t) + MAPS.length + i
        const at = lay.aob + POOL_AFTER_AOB + key * BLOCK
        for (let k = 0; k < BLOCK; k++) n += bits(d[at + k])
      }
      byType['type' + t] = n
      total += n
    }
    if (total) {
      const [map, dungeon] = dungeonIn(d, lay, i, table)
      const [seed, glyph] = recordIn(d, lay, i, glyphTable)
      slots.push({ area: 41 + i, flagsSet: total, byType, layers: layers(d, lay, i, lamps), map, dungeon, seed, glyph, layerDead: layerDeadIn(d, lay, i), lineup: (glyph && lineupTable && lineupTable[glyph]) || null })
    }
  }
  return { slots, flagsSet: slots.reduce((a, s) => a + s.flagsSet, 0) }
}

export function chaliceGuide(held, table, skip = new Set()) {
  const out = []
  for (const [name, d] of Object.entries(table || {})) {
    const mine = d.chalices.filter((c) => held.includes(c))
    if (!mine.length || d.chalices.some((c) => skip.has(c))) continue
    out.push('', `#### ${name} (opened by ${mine.join(', ')})`, '')
    const boss = Object.fromEntries(d.bosses.map((b) => [b.layer, b.boss]))
    const layers = [...new Set([...Object.keys(boss).map(Number), ...Object.keys(d.loot).map(Number)])].sort((a, b) => a - b)
    for (const layer of layers) {
      const loot = d.loot[String(layer)] || []
      out.push(`- **Layer ${layer}:** boss ${boss[layer] || 'unknown'}.` + (loot.length ? ` Loot: ${loot.join(', ')}.` : ''))
    }
  }
  return out
}

// One line per layer: "Molotov Cocktail x2, Ritual Blood (3) (2 places)"
function grouped(treasures) {
  return [...new Set(treasures.map((t) => t.layer))].sort((a, b) => a - b).map((layer) => {
    const names = treasures.filter((t) => t.layer === layer).map((t) => t.items)
    return `  - ${layer ? 'Layer ' + layer : 'Layer not known'}: ` + [...new Set(names)].map((n) => { const k = names.filter((x) => x === n).length; return n + (k > 1 ? ` (${k} places)` : '') }).join(', ')
  })
}

function slotLines(sl) {
  const d = sl.dungeon
  const glyph = sl.glyph ? [`- **Glyph in slot m${sl.area}:** ${sl.glyph} (altar record ${sl.seed})`] : []
  if (!d) {
    const dead = sl.layerDead || [], names = sl.lineup || []
    const head = [`- **Dungeon in slot m${sl.area}:** map ${sl.map}, not one of the fixed dungeons (a root chalice builds a random layout), so its treasures are counted only.`]
    if (names.length) head.push("- **Layer bosses in the glyph's lineup:** " + names.map((b, i) => `${i + 1} ${b}` + (dead.includes(i + 1) ? ' (defeated)' : ' (alive)')).join(', '))
    else if (dead.length) head.push('- **Layer boss flags set in this dungeon:** layers ' + dead.join(', ') + " (the glyph's boss names are not in the catalogue)")
    return [...head, ...glyph]
  }
  const out = [`- **Dungeon in slot m${sl.area}:** ${d.chalice} (fixed layout)`,
    '- **Layer bosses:** ' + d.bosses.map((b) => `${b.layer} ${b.boss} (${b.defeated ? 'defeated' : 'alive'})`).join(', '),
    `- **Treasures taken:** ${d.taken.length} of ${d.taken.length + d.left.length}`]
  if (d.left.length) out.push('- **Still there:**', ...grouped(d.left))
  if (d.taken.length) out.push('- **Taken:**', ...grouped(d.taken))
  return [...out, ...glyph]
}

export function chaliceTaken(a, b) {
  const before = new Map(((a && a.slots) || []).map((s) => [s.area, s]))
  const out = []
  for (const s of (b && b.slots) || []) {
    if (!s.dungeon) continue
    const old = before.get(s.area) || {}
    const had = old.map === s.map && old.dungeon ? old.dungeon.taken.map((t) => t.items) : []
    for (const t of s.dungeon.taken) {
      const i = had.indexOf(t.items)
      if (i >= 0) had.splice(i, 1)
      else out.push(t.items)
    }
  }
  return out
}

// Layer bosses one snapshot's slots show as defeated: [{ label, layer, boss }] (boss null when the lineup is unknown).
export function chaliceKills(c) {
  const out = []
  for (const s of (c && c.slots) || []) {
    if (s.dungeon) {
      for (const b of s.dungeon.bosses) if (b.defeated) out.push({ label: s.dungeon.chalice + ' (fixed)', layer: b.layer, boss: b.boss })
      continue
    }
    const names = s.lineup || []
    const label = s.glyph ? 'glyph ' + s.glyph : 'unnamed dungeon ' + s.map
    for (const n of s.layerDead || []) out.push({ label, layer: n, boss: n <= names.length ? names[n - 1] : null })
  }
  return out
}

export const chaliceDelta = (a, b) => ((b && b.flagsSet) || 0) - ((a && a.flagsSet) || 0)

export function chaliceLines(s, table) {
  const c = s.chalice
  if (!c) return []
  const names = new Set()
  for (const grp of [s.inventory, s.storage, s.keyItems]) for (const g of grp.goods) if ((g.name || '').includes('Chalice')) names.add(g.name)
  const held = [...names].sort()
  const out = ['', `### Chalice dungeons (${c.flagsSet} event flags set in the chalice slot)`, '',
    "_The flags belong to the dungeon loaded in the slot and are rebuilt when another chalice is used. Treasures and layer bosses are named from the game's own files for the fixed dungeons._", '']
  for (const sl of c.slots) {
    const t = sl.byType
    out.push(`- **Slot m${sl.area}:** ${sl.flagsSet} flags (events ${t.type1}, item pickups ${t.type5}, type 6 ${t.type6}, type 7 ${t.type7})`)
    out.push(`- **Dungeon lamps lit (slot m${sl.area}):** ` + (sl.layers.length ? sl.layers.join(', ') : 'none'))
    out.push(...slotLines(sl))
  }
  if (!c.slots.length) out.push('No chalice dungeon entered yet: no chalice flag is set.')
  out.push('- **Chalices held:** ' + (held.length ? held.join(', ') : 'none'))
  out.push(...chaliceGuide(held, table, new Set(c.slots.filter((s) => s.dungeon).map((s) => s.dungeon.chalice))))
  return out
}
