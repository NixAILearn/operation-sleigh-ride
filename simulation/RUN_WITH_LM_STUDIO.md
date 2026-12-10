# Run the night with real AI elves (LM Studio)

The elves can think with a real language model running on your own computer.
The code still decides *when* an elf has to act and does all the maths; the
model decides *what to do* (which tool to call, with which arguments) and
*what to say* on Elf Radio. Safety rules in code can overrule it, and any
answer that fails a check is retried once and then replaced by the rule.

## 1. Start LM Studio's server

1. Open LM Studio → **Developer** tab.
2. Load a chat model. Tested: **Gemma 4 12B** (best) and Qwen3.5 9B (faster, less reliable).
3. Switch **Status** to **Running** and note the address, e.g. `http://127.0.0.1:1234`.

## 2. Get the code and install (once)

```bash
git clone https://github.com/NixAILearn/operation-sleigh-ride.git
cd operation-sleigh-ride/simulation
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 3. Test run (first 3 hours of the night, about 2 minutes)

```bash
python run_simulation.py --brain lmstudio --url http://localhost:1234/v1 --quick
```

Each decision prints as it happens:

```
[Thu 24 Dec, 16:17 UTC] Route Elf    AI   reroute(direction=east, extra_minutes=5)  4.1s  Rerouting east of Sapporo...
```

A quick run is saved in `simulation/runs/` and doesn't change the website.

## 4. The full night (about 10 minutes), with you as Santa

```bash
python run_simulation.py --brain lmstudio --url http://localhost:1234/v1 --santa-live
```

When the Head Elf needs a decision, the run pauses and asks you in the Terminal.
Pick an option and, if you like, type what Santa says to the team.

This writes `data/mission.json` and `data/cities.json`. The website will then
replay your AI-planned night, show which model made the calls, and show every
tool call, override and fallback.

## More human oversight (Santa decides about 7 times)

```bash
python run_simulation.py --brain lmstudio --url http://localhost:1234/v1 --santa-live --oversight high
```

The run pauses at each big decision. The Head Elf (the AI) lays out the options, recommends one and
says why; you pick, and the sleigh moves on with your choice:

1. Launch: go or wait
2. Surge mode for the biggest rush: all reindeer pull together, or normal pace
3. Big storms (up to two): approve the Route Elf's plan or take the other option
4. Impossible wishes (up to two): approve the Workshop's alternative, or add a note from Santa
5. Halfway: a cocoa break for the reindeer, or keep flying
6. The end: head home, or one last sweep for missed homes

The website shows every human decision, and marks the ones where you went against the AI.

## Options

| Option | What it does |
|---|---|
| `--model google/gemma-4-12b-qat` | Pick a model (default: the one loaded in LM Studio) |
| `--url http://localhost:1234/v1` | Where LM Studio's server is |
| `--quick` | Only the first 3 hours, saved to `runs/` |
| `--santa-live` | You answer Santa's decisions in the Terminal |
| `--oversight high` | Santa decides about 7 times instead of 1–3 |
| `--seed 7` | A different night: other storms, surprises and letters |
| `--brain mock` | Test the AI path with a pretend model, no LM Studio needed |

Every AI run also writes `runs/<time>-lmstudio/trace.jsonl`: the exact prompt,
the raw answer, the decision and the timing for every call.
