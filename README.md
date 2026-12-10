# Operation Sleigh Ride

**What if Santa had a team of AI agents to deliver presents to every child on Earth in one night?**

Operation Sleigh Ride is a multi-agent AI simulation, shown as a live mission-control site on a 3D globe. Eight elf agents read the letters, plan the route, pack the sleigh, watch the weather, look after the reindeer and handle surprises at the doorstep. Santa stays in the loop for the big decisions.

**[▶ Watch the live mission](https://nixailearn.github.io/operation-sleigh-ride/)**

![Operation Sleigh Ride mission control](assets/img/preview.gif)

### Try it

- **Find your city.** Search about 6,900 cities and see when Santa arrives in local time, then watch him land. Every city has its own link, like [`?city=london-gb`](https://nixailearn.github.io/operation-sleigh-ride/?city=london-gb) or [`?city=mumbai-in`](https://nixailearn.github.io/operation-sleigh-ride/?city=mumbai-in).
- **Watch the agents talk.** The agent network shows every message travelling from an elf, over Elf Radio, to the agents it's meant for.
- **Click any elf** to see how it works: what it listens for, how it decides, which tools it uses, everything it has said tonight, and a link to its code.

---

## The night in numbers

| | |
|---|---|
| Kids reached | about **2.47 billion** |
| Homes visited | about **1.30 billion** |
| Delivery hubs | **435** cities in **241** countries and territories |
| Time zones | **29**, from Samoa (UTC+13) to Pago Pago (UTC−11) |
| Length of the night | **25 hours**, chasing midnight westward |
| Delivery rate | about **27,400 presents per second** |
| Sack refills / reindeer swaps | **7 / 7** |

All numbers are playful estimates from the simulation (seed 2026).

## Meet the team

| Agent | Job | AI pattern it shows |
|---|---|---|
| **Santa** | Approves the launch and makes the tough calls | Human-in-the-loop approval |
| **Head Elf** | Runs mission control, coordinates the team, escalates to Santa | Supervisor agent (orchestration) |
| **Letter Reader Elf** | Reads every wish letter, in any language, and turns it into a gift order | Language understanding |
| **Workshop Elf** | Plans gift production and handles rush orders | Planning and scheduling |
| **Route Elf** | Plans the flight path, following midnight from time zone to time zone | Route optimisation |
| **Sleigh Loader Elf** | Packs the sack in delivery order and books mid-air refills | Packing optimisation |
| **Weather Elf** | Checks the forecast ahead and warns the Route Elf about storms | Tool use (weather API) |
| **Reindeer Wellness Elf** | Tracks stamina, rotates the team, counts Santa's cookies | Monitoring and alerts |
| **Night Watch Elf** | Kids awake, no chimney, curious pets: always has a Plan B | Exception handling and fallbacks |

## How it works

```mermaid
flowchart TD
    S["🎅 Santa<br/>(human in the loop)"] <-->|approves launch,<br/>makes hard calls| H["Head Elf<br/>(supervisor)"]
    H <--> B(["Elf Radio: shared message bus"])
    B <--> L[Letter Reader]
    B <--> W[Workshop]
    B <--> R[Route]
    B <--> P[Sleigh Loader]
    B <--> WE[Weather]
    B <--> RW[Reindeer Wellness]
    B <--> N[Night Watch]
    WE -.->|tool call| T1[(Weather service)]
```

1. **The simulation (Python)** builds the world from real city and time-zone data, then runs the night. Agents never call each other directly. They publish messages on a shared bus, and every agent that subscribed to that topic reacts. That is the same publish/subscribe pattern real multi-agent systems use.
2. **Every message is logged.** The log becomes *Elf Radio*, and the whole night is exported to `data/mission.json`.
3. **The website (plain HTML + three.js)** plays that night back on a 3D globe: the day/night line, a glowing *midnight line*, Santa's sparkle trail, cities lighting up as they get their presents, live counters, the agents' messages and the live agent network.
4. **Each agent describes itself.** The topics an elf listens for are recorded as it subscribes to the bus, and exported along with its rules and tools, so the "click an elf" panel always matches the code.
5. **City arrival times** come from `simulation/sleigh/cities.py`: every city is served from the nearest delivery hub in its own time zone, a few minutes after the sleigh lands there.

Because the simulation is recorded, the site needs no server and no API keys, so it runs for free on GitHub Pages.

### Real AI elves (optional): a local model in LM Studio

The elves can also think with a real language model on your own computer. The code still decides *when* an elf must act and does all the maths; the model chooses *which tool to call* and *what to say*. Every answer is checked: a bad one gets one retry with feedback, then the elf falls back to its rule, and safety rules in code can overrule the model (for example, it can't keep exhausted reindeer flying or ignore a 95% storm). The site then shows each tool call, override and fallback, plus the model's reasoning in the elf panel.

See [simulation/RUN_WITH_LM_STUDIO.md](simulation/RUN_WITH_LM_STUDIO.md).

**The night on the live site was planned this way:** Gemma 4 12B running locally in LM Studio on a Mac made 98 decisions in about 6 minutes of thinking, in high-oversight mode with a real human as Santa. The AI proposed and the human decided 8 times, going against the AI's recommendation 3 times (twice flying straight through a storm the Head Elf wanted to avoid, and once ordering a last sweep for missed homes). The site marks every human decision.

### What's real and what's pretend

- **Real:** the agent architecture: specialist agents, a supervisor, a message bus, tool calls, cooldowns so no agent floods the channel, and a human approving risky decisions.
- **Real:** the geography: real cities, real UTC offsets on 24 December 2026, and a route that follows local midnight west around the globe.
- **Pretend:** the elves decide with simple rules and seeded dice rolls instead of a language model. Weather, surprises, letters and all statistics are fun approximations.

## Run it yourself

You need Python 3.10+.

```bash
git clone https://github.com/NixAILearn/operation-sleigh-ride.git
cd operation-sleigh-ride

# 1. (optional) re-run the simulation; a new seed gives a new night
cd simulation
pip install -r requirements.txt
python run_simulation.py --seed 7
cd ..

# 2. serve the site
python -m http.server 8000
# open http://localhost:8000
```

The website files are plain HTML, CSS and JavaScript modules, so there's no build step.

If you publish a new simulation run, bump `DATA_VERSION` in `assets/js/mission.js` (and the `?v=` tags in `index.html` and `app.js` if you change code), so visitors' browsers fetch the new files instead of cached ones.

## Project structure

```
operation-sleigh-ride/
├── index.html               mission control page
├── assets/
│   ├── css/style.css
│   ├── js/
│   │   ├── app.js           wires data, globe and panels together
│   │   ├── globe.js         the 3D globe (three.js + custom shaders)
│   │   ├── mission.js       mission data, playback clock, formatting
│   │   ├── network.js       the live agent network diagram
│   │   ├── inspector.js     the "how this elf works" panel
│   │   ├── cityfinder.js    city search, arrival card, shareable links
│   │   └── elves.js         the elf portraits, drawn as SVG in code
│   ├── fonts/               Fraunces and Figtree (SIL Open Font License)
│   └── vendor/three.js      trimmed three.js bundle (MIT)
├── data/
│   ├── mission.json         the recorded night (made by the simulation)
│   ├── cities.json          arrival times for about 6,900 cities
│   └── land-dots.json       dots that draw the continents
├── simulation/
│   ├── run_simulation.py    run this to make a new night
│   └── sleigh/
│       ├── world.py         cities, kids, time zones
│       ├── bus.py           the message bus (Elf Radio)
│       ├── agents.py        Santa, the Head Elf and the seven specialists
│       ├── tools.py         the pretend services agents call
│       ├── brain.py         rules, LM Studio or mock: what the elves think with
│       ├── mission.py       runs the night and exports it
│       ├── cities.py        "when does Santa reach my city?"
│       └── landdots.py      turns coastlines into globe dots
└── teaser/
    ├── video.html           the square teaser, rendered in the browser
    ├── cities.html          the "find your city" clip
    └── record.py            records it frame by frame into an MP4
```

## The teaser video

There are two 1080×1080 clips, rendered frame by frame by `teaser/record.py`, so they are perfectly smooth:

- `teaser/video.html` → `operation-sleigh-ride-teaser.mp4`, the main teaser
- `teaser/cities.html` → `operation-sleigh-ride-find-your-city.mp4`, the city finder, agent network and elf panel

Both soundtracks were generated locally with the open ACE-Step 1.5 music model in ComfyUI.

```bash
pip install playwright && playwright install chromium
python -m http.server 8000 &
python teaser/record.py
python teaser/record.py --url http://localhost:8000/teaser/cities.html --out teaser/operation-sleigh-ride-find-your-city.mp4
```

## Ideas for phase 2

- **Write your own letter** and watch the Letter Reader Elf parse it live.
- **A chaos button**: throw a blizzard or a sleigh malfunction at the team and watch them re-plan.
- **Christmas Eve live mode** that runs in real time with real midnights.
- **Real LLM elves**: swap the rule-based `say()` decisions for model calls, keeping the same bus and roles.

## Credits

- City and country data: [GeoNames](https://www.geonames.org/) (CC BY 4.0), via the `geonamescache` package
- Coastlines: [Natural Earth](https://www.naturalearthdata.com/) (public domain), via [world-atlas](https://github.com/topojson/world-atlas)
- 3D rendering: [three.js](https://threejs.org/) (MIT)
- Fonts: [Fraunces](https://github.com/undercasetype/Fraunces) and [Figtree](https://github.com/erikdkennedy/figtree) (SIL Open Font License)
- Teaser music: generated with [ACE-Step 1.5](https://github.com/ace-step/ACE-Step) in ComfyUI

Santa Claus, his reindeer and the elves are folklore. Everything else is MIT licensed, see [LICENSE](LICENSE).
