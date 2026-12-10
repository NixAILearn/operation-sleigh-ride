"""
Run Operation Sleigh Ride and write the data files the website plays back.

    pip install -r requirements.txt

    python run_simulation.py                      # fixed rules, no AI (seconds)
    python run_simulation.py --brain lmstudio     # real AI elves via LM Studio
    python run_simulation.py --brain lmstudio --quick       # test: first 3 hours only
    python run_simulation.py --brain lmstudio --santa-live  # you answer as Santa
    python run_simulation.py --brain lmstudio --santa-live --oversight high   # ...about 7 times

Outputs (in ../data):
    mission.json    – every stop, every Elf Radio message, mission stats
    cities.json     – arrival times for a few thousand cities ("find my city")
    land-dots.json  – dots that draw the continents on the globe
A quick run writes to runs/ instead, so the website's data is untouched.
Every AI run also saves a full trace (prompts, answers, timings) in runs/.
"""

import argparse
import json
import random
import time
from datetime import datetime
from pathlib import Path

from sleigh.brain import LMStudioBrain, MockBrain, RuleBrain
from sleigh.mission import run_mission

HERE = Path(__file__).parent
OUT = HERE.parent / "data"
RUNS = HERE / "runs"


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--seed", type=int, default=2026, help="random seed (changes weather and surprises)")
    p.add_argument("--brain", choices=["rules", "lmstudio", "mock"], default="rules",
                   help="what the elves think with (default: rules)")
    p.add_argument("--model", help="LM Studio model id (default: the first loaded model)")
    p.add_argument("--url", default="http://localhost:1234/v1", help="LM Studio server address")
    p.add_argument("--quick", action="store_true", help="test run: only the first 3 hours of the night")
    p.add_argument("--santa-live", action="store_true", help="answer Santa's decisions yourself")
    p.add_argument("--oversight", choices=["normal", "high"], default="normal",
                   help="high: Santa also approves surge mode, big storms, odd wishes, a break and the finish")
    p.add_argument("--skip-dots", action="store_true", help="don't rebuild land-dots.json")
    args = p.parse_args()

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = RUNS / f"{stamp}-{args.brain}{'-quick' if args.quick else ''}"
    if args.brain == "rules":
        brain = RuleBrain()
    else:
        run_dir.mkdir(parents=True, exist_ok=True)
        trace = run_dir / "trace.jsonl"
        if args.brain == "mock":
            brain = MockBrain(random.Random(args.seed + 1), trace_path=trace)
        else:
            brain = LMStudioBrain(model=args.model, url=args.url, trace_path=trace)
        print(f"Elves are thinking with: {brain.kind} ({brain.model}). Trace: {trace}")

    t0 = time.time()
    mission, cities = run_mission(seed=args.seed, brain=brain, santa_live=args.santa_live,
                                  hours=3 if args.quick else None, oversight=args.oversight)
    took = time.time() - t0

    out = run_dir if args.quick else OUT
    out.mkdir(parents=True, exist_ok=True)
    (out / "mission.json").write_text(json.dumps(mission, ensure_ascii=False, separators=(",", ":")))
    if not args.quick:
        (OUT / "cities.json").write_text(json.dumps(cities, ensure_ascii=False, separators=(",", ":")))

    m = mission["meta"]
    print(f"\nMission simulated (seed {m['seed']}) in {took:.0f}s -> {out / 'mission.json'}")
    print(f"  kids:            {m['total_kids']:,}")
    print(f"  hubs:            {m['hubs']} in {m['countries']} countries, {m['time_zones']} time zones")
    print(f"  presents/second: {m['presents_per_second']:,}")
    print(f"  refills / swaps: {m['reloads']} / {m['reindeer_swaps']}")
    print(f"  radio messages:  {len(mission['events'])}")
    b = m["brain"]
    if b["kind"] != "rules":
        print(f"  AI decisions:    {b['calls']} calls, {b['tokens']:,} tokens, {b['seconds']}s thinking, "
              f"{b['fallbacks']} fallbacks to rules, {b['overrides']} safety overrides")
    if m.get("santa_decisions"):
        print(f"  Santa decisions: {m['santa_decisions']} ({m['santa_overrules']} against the AI's recommendation)")
    if not args.quick:
        print(f"  city lookup:     {len(cities['cities']):,} cities")

    if not args.skip_dots and not args.quick and not (OUT / "land-dots.json").exists():
        from sleigh.landdots import land_dots   # needs shapely; only for rebuilding the map
        dots = land_dots(HERE / "data" / "land-110m.json")
        (OUT / "land-dots.json").write_text(json.dumps(dots, separators=(",", ":")))
        print(f"  land dots:       {len(dots) // 2:,}")


if __name__ == "__main__":
    main()
