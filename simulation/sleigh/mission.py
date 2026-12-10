"""
The mission: wire up the elves, run Christmas Eve, and export the result.

Simulation time is measured in seconds, with 0 = launch (the moment the
first time zone reaches midnight). Pre-flight checks happen before 0.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from .agents import ELF_CLASSES, MIN, TOPICS, MissionState, RouteElf, Santa
from .brain import RuleBrain
from .bus import Message, MessageBus
from .world import COOKIE_HOMES, HOP_KM_PER_HOME, build_world, great_circle_km


def run_mission(seed: int = 2026, brain=None, santa_live: bool = False, hours: float | None = None,
                oversight: str = "normal"):
    """
    brain:      RuleBrain (default), LMStudioBrain or MockBrain (see brain.py)
    santa_live: True to answer Santa's questions yourself in the Terminal
    hours:      only fly the first N hours (a quick test run)
    oversight:  "normal" (Santa approves the launch and the worst storms) or
                "high" (Santa also approves surge mode, big storms, odd wishes, a break and the finish)
    """
    rng = random.Random(seed)
    brain = brain or RuleBrain()
    hubs = build_world()

    bus = MessageBus()
    state = MissionState(
        rng=rng,
        hubs=hubs,
        total_kids=sum(h.kids for h in hubs),
        total_homes=sum(h.homes for h in hubs),
        oversight=oversight,
    )

    santa = Santa(bus, state, brain)
    santa.interactive = santa_live
    elves = {cls.id: cls(bus, state, brain) for cls in ELF_CLASSES}
    route: RouteElf = elves["route"]

    # 1. The Route Elf plans the whole night before take-off (maths, done in code).
    ordered = route.plan(hubs)
    state.hubs = ordered
    first_offset = ordered[0].utc_offset_min
    launch_utc = datetime(2026, 12, 25, tzinfo=timezone.utc) - timedelta(minutes=first_offset)
    state.launch_utc = launch_utc

    # 2. Pre-flight checks, then Santa approves the launch.
    bus.publish(Message(-90 * MIN, "world", "mission.preflight"))
    bus.publish(Message(-20 * MIN, "world", "mission.preflight_done"))

    # 3. Fly! Every stop is announced on the bus; the elves react.
    bus.publish(Message(0, "world", "mission.launch", data={"first": ordered[0]}))
    windows = iter(route.windows)
    next_window = next(windows, None)

    stops = []
    for i, hub in enumerate(ordered):
        t = hub.arrival_t
        if hours is not None and t > hours * 3600:
            break
        while next_window and next_window["start"] <= t:
            bus.publish(Message(next_window["start"], "world", "window.opened", data=next_window))
            next_window = next(windows, None)

        prev = ordered[i - 1] if i else None
        hop = great_circle_km(prev.lat, prev.lon, hub.lat, hub.lon) if prev else 0.0
        rooftops = hub.homes * HOP_KM_PER_HOME
        dt = max(t - prev.arrival_t, 30.0) if prev else 60.0
        state.distance_km += hop + rooftops
        state.kids_done += hub.kids
        state.homes_done += hub.homes
        state.previous, state.current = prev, hub

        bus.publish(Message(t, "world", "stop.arrived", data={"hub": hub}))

        stops.append({
            "n": hub.name, "c": hub.country, "cc": hub.country_code,
            "la": hub.lat, "lo": hub.lon, "o": hub.utc_offset_min,
            "t": round(t, 1), "k": hub.kids, "h": hub.homes,
            # speed while working this hub: flight hop + rooftop hops, km/s
            "sp": round((hop + rooftops) / dt, 1),
            "st": round(state.stamina, 1), "sk": round(state.sack, 3),
        })

    end_t = route.windows[-1]["end"]
    if hours is None:
        bus.publish(Message(end_t, "world", "mission.complete"))

    # 4. Export everything the website needs.
    events = sorted(bus.log, key=lambda m: m.t)
    mission = {
        "meta": {
            "title": "Operation Sleigh Ride",
            "seed": seed,
            "launch_utc": launch_utc.isoformat(),
            "preflight_t": -90 * MIN,
            "end_t": end_t,
            "total_kids": state.total_kids,
            "total_homes": state.total_homes,
            "hubs": len(ordered),
            "countries": len({h.country_code for h in ordered}),
            "time_zones": len(route.windows),
            "distance_km": round(state.distance_km),
            "presents_per_second": round(state.total_kids / end_t),
            "cookie_share": COOKIE_HOMES,
            "reloads": state.reloads,
            "reindeer_swaps": state.swaps,
            "surprises": state.surprises,
            "weather_minutes": state.weather_minutes,
            "brain": brain.summary(),
            "santa": "live" if santa_live else "scripted",
            "oversight": oversight,
            "santa_decisions": state.santa_decisions,
            "santa_overrules": state.santa_overrules,
            "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        },
        "team": [santa.profile()] + [e.profile() for e in elves.values()],
        "topics": TOPICS,
        "windows": [
            {k: (round(v, 1) if isinstance(v, float) else v) for k, v in w.items()}
            for w in route.windows
        ],
        "stops": stops,
        "events": [export_event(m) for m in events],
    }
    from .cities import build_city_lookup
    return mission, build_city_lookup(ordered, end_t)


def export_event(m: Message) -> dict:
    e = {"t": round(m.t, 1), "from": m.sender, "to": m.to, "topic": m.topic, "text": m.text}
    d = m.data.get("decision")
    if d is not None:
        e["tool"] = {"name": d.action, "args": d.args}
        e["src"] = d.source
        if d.thought:
            e["thought"] = d.thought
        if d.note:
            e["note"] = d.note
        if d.ms:
            e["ms"] = d.ms
    return e
