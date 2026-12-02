// Port of bloodborne/weapons.py.
export function weaponLines(s, t) {
  if (!t || !Object.keys(t).length) return []
  const stats = s.character.stats
  const seen = new Set()
  const rows = []
  for (const grp of [s.inventory, s.storage]) {
    for (const g of grp.weapons) {
      const k = JSON.stringify([g.id, g.level, g.imprint])
      const now = t[String(g.id + g.level * 100)]
      if (seen.has(k) || g.imprint || !now || !now[0]) continue
      seen.add(k)
      const top = t[String(g.id + 1000)]
      rows.push([g.name, g.level, now, top ? top[0] : null, stats.strength >= now[1] && stats.skill >= now[2]])
    }
  }
  if (!rows.length) return []
  rows.sort((a, b) => b[2][0] - a[2][0] || (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0))
  const out = ['', `### Weapons carried (${rows.length})`, '', '| Weapon | Level | Physical attack | At +10 | Needs Str | Needs Skill | Usable |', '|---|---|---|---|---|---|---|']
  for (const [n, lv, a, top, ok] of rows) out.push(`| ${n} | +${lv} | ${a[0]} | ${top !== null ? top : '-'} | ${a[1]} | ${a[2]} | ${ok ? 'yes' : 'no'} |`)
  out.push('')
  out.push("_Physical attack is the weapon's base value before attribute scaling and gems; scaling is not shown. Usable means your Strength and Skill meet the requirements._")
  return out
}
