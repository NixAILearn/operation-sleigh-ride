"""
Run Operation Sleigh Ride and write the data files the website plays back.

    pip install -r requirements.txt
    python run_simulation.py            # default seed 2026
    python run_simulation.py --seed 7   # a different night, different surprises

Outputs (in ../data):
    mission.json    – every stop, every Elf Radio message, mission stats
    cities.json     – arrival times for a few thousand cities ("find my city")
    land-dots.json  – dots that draw the continents on the globe
"""

import argparse
import json
from pathlib import Path

from sleigh.landdots import land_dots
from sleigh.mission import run_mission

HERE = Path(__file__).parent
OUT = HERE.parent / "data"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed", type=int, default=2026, help="random seed (changes weather and surprises)")
    parser.add_argument("--skip-dots", action="store_true", help="don't rebuild land-dots.json")
    args = parser.parse_args()

    OUT.mkdir(exist_ok=True)
    mission, cities = run_mission(seed=args.seed)
    (OUT / "mission.json").write_text(json.dumps(mission, ensure_ascii=False, separators=(",", ":")))
    (OUT / "cities.json").write_text(json.dumps(cities, ensure_ascii=False, separators=(",", ":")))

    m = mission["meta"]
    print(f"Mission simulated (seed {m['seed']})")
    print(f"  kids:            {m['total_kids']:,}")
    print(f"  homes:           {m['total_homes']:,}")
    print(f"  hubs:            {m['hubs']} in {m['countries']} countries, {m['time_zones']} time zones")
    print(f"  night length:    {m['end_t'] / 3600:.1f} hours")
    print(f"  presents/second: {m['presents_per_second']:,}")
    print(f"  distance:        {m['distance_km']:,} km")
    print(f"  refills / swaps: {m['reloads']} / {m['reindeer_swaps']}")
    print(f"  radio messages:  {len(mission['events'])}")
    print(f"  city lookup:     {len(cities['cities']):,} cities")

    if not args.skip_dots:
        dots = land_dots(HERE / "data" / "land-110m.json")
        (OUT / "land-dots.json").write_text(json.dumps(dots, separators=(",", ":")))
        print(f"  land dots:       {len(dots) // 2:,}")


if __name__ == "__main__":
    main()
