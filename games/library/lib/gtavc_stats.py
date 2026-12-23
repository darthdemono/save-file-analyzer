"""Offsets of the statistics block, in the order the game writes them."""

INTS = {0x00: "People wasted by you", 0x04: "People wasted by others", 0x08: "Road vehicles destroyed", 0x0C: "Boats destroyed",
        0x10: "Tyres popped", 0x14: "Bullets fired", 0x74: "Planes and helicopters destroyed", 0x80: "Kilos of explosives used",
        0x84: "Bullets that hit", 0x88: "Headshots", 0x8C: "Wanted stars attained", 0x90: "Wanted stars evaded", 0x94: "Times busted",
        0x98: "Hospital visits", 0x9C: "Days passed", 0xA0: "Safehouse visits", 0xA4: "Resprays", 0xB0: "Best insane jump flips",
        0xB4: "Best insane jump rotation", 0xBC: "Unique jumps completed", 0xC0: "Unique jumps total", 0xC4: "Mission attempts",
        0xC8: "Taxi passengers dropped off", 0xCC: "Money made in taxis", 0x100: "People saved by ambulance",
        0x104: "Criminals killed on vigilante", 0x108: "Fires extinguished", 0x10C: "Highest vigilante level",
        0x110: "Highest paramedic level", 0x114: "Fire truck level", 0x118: "Photographs taken", 0x11C: "Rampages passed",
        0x120: "Rampages total", 0x124: "Missions total", 0x128: "Flight time (ms)", 0x12C: "Times drowned", 0x130: "Seagulls sniped",
        0x160: "Longest wheelie (ms)", 0x164: "Longest stoppie (ms)", 0x168: "Longest two wheels (ms)",
        0x16C: "Longest wheelie distance", 0x170: "Longest stoppie distance", 0x174: "Longest two wheels distance",
        0x180: "Property destroyed", 0x184: "Properties owned",
        0x188: "Bloodring kills", 0x18C: "Longest time in Bloodring", 0x213: "Best Hotring result", 0x21B: "Total people killed (rating)", 0x227: "Criminal rating from cheats"}
FLOATS = {0xA8: "Longest insane jump (m)", 0xAC: "Highest insane jump (m)", 0xE4: "Distance on foot", 0xE8: "Distance by car",
          0xEC: "Distance by bike", 0xF0: "Distance by boat", 0xF4: "Distance by golf cart", 0xF8: "Distance by helicopter",
          0xFC: "Distance by plane", 0x134: "Weapon budget", 0x138: "Fashion budget", 0x140: "Stores knocked off",
          0x148: "Assassination contracts completed", 0x14C: "Pizzas delivered", 0x154: "Ice creams sold",
          0x178: "Spent on property", 0x17C: "Spent on repairs and paint", 0x19F: "Highest media attention"}
