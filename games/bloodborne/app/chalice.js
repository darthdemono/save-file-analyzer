// Port of bloodborne/chalice.py: chalice dungeon flags counted per type from the event flag store.
import { POOL_AFTER_AOB, BLOCK, MAPS, MAP_TYPES } from './flags.js'

const TYPES = [1, 5, 6, 7]
const bits = (n) => { let c = 0; for (; n; n &= n - 1) c++; return c }

// Dungeon lamps (flag 7290020n, map 29) live in the instance's own type 7 block at the same zone and bit.
const layers = (d, lay, slot, lamps) => {
  const at = lay.aob + POOL_AFTER_AOB + (50 + 23 * MAP_TYPES.indexOf(7) + MAPS.length + slot) * BLOCK
  return lamps.filter((x) => Math.floor(x.flag / 1000) === 72900 && d[at + ((x.flag % 1000) >> 3)] & (0x80 >> ((x.flag % 1000) & 7))).map((x) => x.name)
}

export function readChalice(d, lay, lamps = []) {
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
    if (total) slots.push({ area: 41 + i, flagsSet: total, byType, layers: layers(d, lay, i, lamps) })
  }
  return { slots, flagsSet: slots.reduce((a, s) => a + s.flagsSet, 0) }
}

export function chaliceGuide(held, table) {
  const out = []
  for (const [name, d] of Object.entries(table || {})) {
    const mine = d.chalices.filter((c) => held.includes(c))
    if (!mine.length) continue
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

export const chaliceDelta = (a, b) => ((b && b.flagsSet) || 0) - ((a && a.flagsSet) || 0)

export function chaliceLines(s, table) {
  const c = s.chalice
  if (!c) return []
  const names = new Set()
  for (const grp of [s.inventory, s.storage, s.keyItems]) for (const g of grp.goods) if ((g.name || '').includes('Chalice')) names.add(g.name)
  const held = [...names].sort()
  const out = ['', `### Chalice dungeons (${c.flagsSet} event flags set in the chalice slot)`, '',
    "_The engine's tables do not name chalice flags, so progress is counted, not named. The flags belong to the dungeon loaded in the slot and are rebuilt when another chalice is used._", '']
  for (const sl of c.slots) {
    const t = sl.byType
    out.push(`- **Slot m${sl.area}:** ${sl.flagsSet} flags (events ${t.type1}, item pickups ${t.type5}, type 6 ${t.type6}, type 7 ${t.type7})`)
    out.push(`- **Dungeon lamps lit (slot m${sl.area}):** ` + (sl.layers.length ? sl.layers.join(', ') : 'none'))
  }
  if (!c.slots.length) out.push('No chalice dungeon entered yet: no chalice flag is set.')
  out.push('- **Chalices held:** ' + (held.length ? held.join(', ') : 'none'))
  out.push(...chaliceGuide(held, table))
  return out
}
