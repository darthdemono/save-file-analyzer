// Port of bloodborne/pickups.py: item pickup flags from the game's item lots, read through the event flag store.
import { isSet } from './flags.js'

export function readPickups(d, lay, t) {
  if (!t) return null
  const areas = []
  let found = 0, total = 0, unreadable = 0
  for (const [key, a] of Object.entries(t.areas)) {
    let got = 0, n = 0
    const missed = []
    for (const [flag, items] of Object.entries(a.flags)) {
      const state = isSet(d, lay, Number(flag))
      if (state === null) { unreadable++; continue }
      n++
      if (state) got++
      else missed.push(items.join(' or '))
    }
    found += got
    total += n
    areas.push({ area: key, label: a.label, found: got, total: n, missed })
  }
  return { found, total, unreadable, areas }
}

export function pickupsTaken(a, b) {
  if (!a || !b) return []
  const out = []
  const before = new Map(a.areas.map((x) => [x.area, [...x.missed]]))
  for (const x of b.areas) {
    const left = [...x.missed]
    for (const item of before.get(x.area) || []) {
      const i = left.indexOf(item)
      if (i >= 0) left.splice(i, 1)
      else out.push(item)
    }
  }
  return out
}

export function pickupsLines(s) {
  const p = s.pickups
  if (!p) return []
  const out = ['', `### Item pickups (${p.found} of ${p.total} found)`, '', '| Area | Found | Of |', '|---|---|---|']
  for (const a of p.areas) out.push(`| ${a.label} | ${a.found} | ${a.total} |`)
  const seen = p.areas.filter((a) => a.found && a.missed.length)
  if (seen.length) {
    out.push('', '#### Not picked up yet, in areas you have been to', '')
    for (const a of seen) out.push(`- **${a.label}:** ` + [...a.missed].sort().join(', '))
  }
  return out
}
