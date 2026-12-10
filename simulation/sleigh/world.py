"""
The world Santa has to cover: cities, children and time zones.

Everything here is deliberately "fun and approximate". We use the free
GeoNames city list that ships with the `geonamescache` package, estimate
how many children live in each country, and spread them over a few
"delivery hubs" (big cities) per country. Each hub stands for the whole
region around it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

import geonamescache

# Rough share of the population that is under 18, per continent.
# (Fun approximations, not official statistics.)
CHILD_SHARE = {
    "AF": 0.47,  # Africa
    "AS": 0.28,  # Asia
    "EU": 0.19,  # Europe
    "NA": 0.24,  # North America
    "SA": 0.27,  # South America
    "OC": 0.25,  # Oceania
    "AN": 0.00,  # Antarctica (sorry, penguins)
}

WORLD_POPULATION_2026 = 8.25e9   # used to scale the (older) GeoNames figures
KIDS_PER_HOME = 1.9              # average children per home that has children
COOKIE_HOMES = 0.35              # share of homes that leave a cookie out
HOP_KM_PER_HOME = 0.12           # average roof-to-roof hop between homes

CONTINENT_NAMES = {
    "AF": "Africa", "AS": "Asia", "EU": "Europe", "NA": "North America",
    "SA": "South America", "OC": "Oceania",
}


@dataclass
class Hub:
    """A delivery hub: one city that stands for the region around it."""
    name: str
    country: str
    country_code: str
    continent: str
    lat: float
    lon: float
    population: int
    utc_offset_min: int
    kids: int = 0
    homes: int = 0
    # filled in by the mission planner
    arrival_t: float = 0.0
    extra: dict = field(default_factory=dict)


def utc_offset_minutes(tz_name: str) -> int:
    """UTC offset of a time zone on Christmas Eve 2026, in minutes."""
    tz = ZoneInfo(tz_name)
    off = datetime(2026, 12, 24, 12, 0, tzinfo=tz).utcoffset()
    return int(off.total_seconds() // 60)


def hubs_per_country(kids: float) -> int:
    """Bigger countries get more hubs so the map looks well covered."""
    return max(1, min(9, round(math.sqrt(kids / 1.5e6))))


def build_world() -> list[Hub]:
    gc = geonamescache.GeonamesCache()
    countries = gc.get_countries()
    cities = list(gc.get_cities().values())

    raw_world_pop = sum(c["population"] for c in countries.values())
    scale = WORLD_POPULATION_2026 / raw_world_pop

    by_country: dict[str, list[dict]] = {}
    for c in cities:
        by_country.setdefault(c["countrycode"], []).append(c)

    hubs: list[Hub] = []
    for code, country in countries.items():
        share = CHILD_SHARE.get(country["continentcode"], 0.25)
        kids = country["population"] * scale * share
        if kids < 1 or code not in by_country:
            continue
        top = sorted(by_country[code], key=lambda c: -c["population"])
        chosen = top[: hubs_per_country(kids)]
        total_pop = sum(c["population"] for c in chosen)
        if total_pop <= 0:
            continue
        for c in chosen:
            try:
                offset = utc_offset_minutes(c["timezone"])
            except Exception:
                continue
            hub_kids = int(kids * c["population"] / total_pop)
            continent = country["continentcode"]
            if code == "RU" and c["longitude"] > 60:   # Russia east of the Urals
                continent = "AS"
            hubs.append(Hub(
                name=c["name"],
                country=country["name"],
                country_code=code,
                continent=continent,
                lat=round(c["latitude"], 3),
                lon=round(c["longitude"], 3),
                population=c["population"],
                utc_offset_min=offset,
                kids=hub_kids,
                homes=int(hub_kids / KIDS_PER_HOME),
                extra={"languages": country.get("languages", "")},
            ))
    return hubs


def great_circle_km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))
