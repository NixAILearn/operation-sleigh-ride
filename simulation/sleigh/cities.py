"""
"When does Santa reach my city?"

The mission only flies to a few hundred delivery hubs. Every other city is
served from the nearest hub in its own time zone, a few minutes after the
sleigh arrives there. This module works out that arrival time for a few
thousand of the world's larger cities so the website can look them up.
"""

from __future__ import annotations

import geonamescache

from .world import Hub, great_circle_km, utc_offset_minutes

MIN_POPULATION = 90_000


def build_city_lookup(stops: list[Hub], end_t: float) -> dict:
    gc = geonamescache.GeonamesCache()
    countries = gc.get_countries()
    cities = [c for c in gc.get_cities().values() if c["population"] >= MIN_POPULATION]

    # every hub must be findable too, even small ones like Apia
    hub_keys = {(h.name, h.country_code) for h in stops}
    for c in gc.get_cities().values():
        if (c["name"], c["countrycode"]) in hub_keys and c["population"] < MIN_POPULATION:
            cities.append(c)

    by_offset: dict[int, list[int]] = {}
    for i, h in enumerate(stops):
        by_offset.setdefault(h.utc_offset_min, []).append(i)

    # how long each hub is "being worked" (until the next hub's arrival)
    window = []
    for i, h in enumerate(stops):
        nxt = stops[i + 1].arrival_t if i + 1 < len(stops) else end_t
        window.append(max(60.0, min(nxt - h.arrival_t, 40 * 60.0)))

    assigned: dict[int, list[tuple[float, dict, int]]] = {}
    seen = set()
    for c in cities:
        key = (c["name"], c["countrycode"])
        if key in seen:
            continue
        seen.add(key)
        try:
            off = utc_offset_minutes(c["timezone"])
        except Exception:
            continue
        candidates = by_offset.get(off) or range(len(stops))
        best = min(candidates, key=lambda i: great_circle_km(c["latitude"], c["longitude"], stops[i].lat, stops[i].lon))
        d = great_circle_km(c["latitude"], c["longitude"], stops[best].lat, stops[best].lon)
        is_hub = key == (stops[best].name, stops[best].country_code)
        assigned.setdefault(best, []).append((-1.0 if is_hub else d, c, off))

    rows = []
    for i, group in assigned.items():
        group.sort(key=lambda x: x[0])
        n = len(group)
        for rank, (_, c, off) in enumerate(group):
            # the hub city first, then the rest spread through the hub's window
            t = stops[i].arrival_t + window[i] * 0.85 * rank / max(n, 1)
            rows.append([c["name"], c["countrycode"], round(c["latitude"], 3), round(c["longitude"], 3),
                         round(t), off, i, c["population"]])
    rows.sort(key=lambda r: -r[7])
    used = {r[1] for r in rows}
    return {
        "fields": ["name", "cc", "lat", "lon", "t", "offset_min", "hub", "population"],
        "countries": {cc: countries[cc]["name"] for cc in used if cc in countries},
        "cities": rows,
    }
