"""
The elf team: eight AI agents, plus Santa as the human in the loop.

Each elf:
  * has one clear job (a "role"),
  * listens to the topics it cares about on the message bus,
  * may call tools (see tools.py),
  * talks on Elf Radio, with a cooldown so nobody hogs the channel.

The Head Elf is the supervisor. It does not do the specialist work itself;
it watches the whole mission, announces milestones, and escalates the
hard calls to Santa.
"""

from __future__ import annotations

import inspect
import random
from dataclasses import dataclass, field

from .bus import Message, MessageBus
from .tools import LANGUAGES, Rotator, WeatherService
from .world import (
    COOKIE_HOMES, CONTINENT_NAMES, HOP_KM_PER_HOME, Hub, great_circle_km,
)

MIN = 60.0  # one minute of simulation time, in seconds


def fmt_big(n: float) -> str:
    """1_234_000_000 -> '1.23 billion'."""
    if n >= 1e9:
        return f"{n / 1e9:.2f} billion"
    if n >= 1e6:
        return f"{n / 1e6:.0f} million"
    if n >= 1e3:
        return f"{n / 1e3:.0f} thousand"
    return f"{n:.0f}"


def fmt_offset(minutes: int) -> str:
    sign = "+" if minutes >= 0 else "−"
    h, m = divmod(abs(minutes), 60)
    return f"UTC{sign}{h}" + (f":{m:02d}" if m else "")


@dataclass
class MissionState:
    """Shared facts every elf can read (like a shared memory / blackboard)."""
    rng: random.Random
    hubs: list[Hub]
    total_kids: int
    total_homes: int
    kids_done: int = 0
    homes_done: int = 0
    distance_km: float = 0.0
    stamina: float = 100.0
    sack: float = 1.0            # fraction of the magic sack still full
    sack_capacity: int = 350_000_000
    reloads: int = 0
    swaps: int = 0
    escalations: int = 0
    surprises: int = 0
    current: Hub | None = None
    previous: Hub | None = None
    seen_continents: set = field(default_factory=set)


class Elf:
    id = "elf"
    name = "Elf"
    role = ""
    concept = ""
    color = "#ffffff"
    cooldown = 0.0  # minimum simulation seconds between radio messages

    short = "Elf"          # short label for the network diagram
    tools: list[str] = []  # the tools this agent can call
    rules: list[str] = []  # how it decides, in plain words
    why = ""               # what this pattern is for in real AI systems

    def __init__(self, bus: MessageBus, state: MissionState) -> None:
        self.bus = bus
        self.state = state
        self.rng = state.rng
        self.last_spoke = -1e12
        self.topics: list[str] = []
        self.subscribe()

    def subscribe(self) -> None:  # overridden by each elf
        pass

    def listen(self, topic: str, handler) -> None:
        """Subscribe to a topic on the bus, and remember it for the website."""
        if topic not in self.topics:
            self.topics.append(topic)
        self.bus.subscribe(topic, handler)

    def ready(self, t: float) -> bool:
        return t - self.last_spoke >= self.cooldown

    def say(self, t: float, text: str, to: str = "all",
            topic: str = "radio", **data) -> None:
        self.last_spoke = t
        self.bus.publish(Message(t=t, sender=self.id, topic=topic,
                                 text=text, to=to, data=data))

    def profile(self) -> dict:
        return {"id": self.id, "name": self.name, "short": self.short,
                "role": self.role, "concept": self.concept, "color": self.color,
                "listens": self.topics, "tools": self.tools, "rules": self.rules,
                "why": self.why, "cooldown_min": round(self.cooldown / MIN),
                "code": type(self).__name__,
                "code_line": inspect.getsourcelines(type(self))[1]}


# --------------------------------------------------------------------------
# Santa: the human in the loop
# --------------------------------------------------------------------------
class Santa(Elf):
    id = "santa"
    name = "Santa"
    role = "Human in the loop. Approves the launch and makes the tough calls."
    concept = "Human-in-the-loop approval"
    color = "#e2484f"
    short = 'Santa'
    tools = []
    rules = [
        'Only steps in when the Head Elf asks for a decision.',
        'Must approve the launch before the sleigh can leave.',
        'Chooses between the options the Head Elf lays out, such as safety versus speed.',
    ]
    why = ('Real agent systems keep a person in charge of risky or irreversible actions. The agents prepare the decision and a human makes it.')

    def subscribe(self):
        self.listen("escalation.santa", self.decide)

    def decide(self, msg: Message):
        choice = msg.data.get("santa_says", "Approved.")
        self.say(msg.t + 1.5 * MIN, choice, to="head")


# --------------------------------------------------------------------------
# Head Elf: the supervisor / orchestrator
# --------------------------------------------------------------------------
class HeadElf(Elf):
    id = "head"
    name = "Head Elf"
    role = "Runs mission control. Coordinates the team and escalates big decisions to Santa."
    concept = "Supervisor agent (orchestration)"
    color = "#ffc768"
    short = 'Head Elf'
    tools = []
    rules = [
        'Asks Santa for a go once every elf has reported in.',
        'Announces milestones: new continents and 25, 50, 75 and 90% delivered.',
        'Turns on surge mode when a time zone has more than 6 million kids per minute.',
        'Escalates the worst storms to Santa, at most twice a night.',
    ]
    why = ("A supervisor agent doesn't do the specialist work. It watches the big picture, sends problems to the right agent and decides when a human must be involved.")

    def subscribe(self):
        self.listen("mission.preflight_done", self.ask_for_launch)
        self.listen("mission.launch", self.launch)
        self.listen("window.opened", self.on_window)
        self.listen("stop.arrived", self.on_stop)
        self.listen("weather.severe", self.escalate_weather)
        self.listen("mission.complete", self.complete)
        self.milestones = [0.25, 0.5, 0.75, 0.9]

    def ask_for_launch(self, msg):
        self.say(msg.t, "Every elf reports green. Santa, we're ready for launch. Do we have a go?", to="santa")
        self.bus.publish(Message(msg.t, self.id, "escalation.santa",
                                 data={"santa_says": "Go! Ho ho ho, let's fly."}))

    def launch(self, msg):
        first = msg.data["first"]
        self.say(msg.t, f"Wheels up! First stop is {first.name}, {first.country}, where it has just turned midnight. "
                        "From here we chase midnight westward around the planet.")

    def on_window(self, msg):
        d = msg.data
        rate = d["kids"] / max(d["minutes"], 1)
        if rate > 6e6:
            self.say(msg.t + 0.5 * MIN,
                     f"Surge mode for {fmt_offset(d['offset'])}: {fmt_big(d['kids'])} kids in {d['minutes']:.0f} minutes. "
                     "All elves, this window gets priority.")

    def on_stop(self, msg):
        s = self.state
        hub: Hub = msg.data["hub"]
        if hub.continent not in s.seen_continents and hub.continent in CONTINENT_NAMES:
            s.seen_continents.add(hub.continent)
            if len(s.seen_continents) > 1:
                self.say(msg.t, f"Crossing into {CONTINENT_NAMES[hub.continent]}. First stop there: {hub.name}, {hub.country}.")
        done = s.kids_done / s.total_kids
        if self.milestones and done >= self.milestones[0]:
            m = self.milestones.pop(0)
            self.say(msg.t + 0.3 * MIN, f"{int(m * 100)}% of the world's kids have their presents. Sleigh is on schedule.")

    def escalate_weather(self, msg):
        if self.state.escalations >= 2:
            return
        self.state.escalations += 1
        hub: Hub = msg.data["hub"]
        cond = msg.data["condition"]
        self.say(msg.t + 1 * MIN,
                 f"Santa, I need a call on {cond} near {hub.name}. Fly around it (+6 min) or straight through (reindeer lose 10% stamina)?",
                 to="santa")
        answer = ("Fly around it. Nobody gets hurt on my watch, and we've got time in the schedule."
                  if self.state.escalations == 1 else
                  "Straight through, carefully. The kids there are waiting and the team is strong tonight.")
        self.bus.publish(Message(msg.t + 1 * MIN, self.id, "escalation.santa", data={"santa_says": answer}))
        if self.state.escalations == 2:
            self.state.stamina = max(5, self.state.stamina - 10)

    def complete(self, msg):
        s = self.state
        self.say(msg.t, f"Mission complete. {fmt_big(s.kids_done)} kids, {fmt_big(s.homes_done)} homes, "
                        f"{len(s.hubs)} hubs in {len({h.country for h in s.hubs})} countries and territories. "
                        "Nobody missed. Great work, team.")


# --------------------------------------------------------------------------
# Specialist elves
# --------------------------------------------------------------------------
class LetterReaderElf(Elf):
    id = "letters"
    name = "Letter Reader Elf"
    role = "Reads every wish letter, in any language, and turns it into a gift order."
    concept = "Language understanding"
    color = "#8fd3ff"
    short = 'Letters'
    tools = ['Letter archive (pretend)']
    rules = [
        'Reads and sorts every letter before take-off.',
        'About one stop in twelve brings a late letter, which becomes a rush order for the Workshop Elf.',
        'Waits at least 200 minutes between late-letter calls.',
    ]
    why = ('Language models are good at turning messy human writing, in any language, into clean structured data that other systems can act on.')
    cooldown = 200 * MIN

    WISHES = [
        ("a telescope, to spot the sleigh next year", "Telescope built, wrapped and loaded. Slightly smaller sleigh-spotting range than requested."),
        ("a robot that does their homework", "We made a robot that helps with homework. Doing it for them is against Workshop policy."),
        ("a puppy that never grows up", "One extra-soft plush puppy, guaranteed to stay small forever."),
        ("snow, where it never snows", "Packed a snow globe and a recipe for paper snowflakes."),
        ("a bike with rocket boosters", "Bike: yes. Rocket boosters: no. Added a very loud bell instead."),
        ("a real dinosaur", "Real dinosaurs are on backorder for 66 million years. Sent a dinosaur model kit."),
        ("a book where they are the hero", "Printed a personalised storybook with them as the hero. Took 38 seconds."),
        ("a present for their little brother instead", "Done, and we added one for them too. Kindness counts double."),
    ]

    def subscribe(self):
        self.listen("mission.preflight", self.preflight)
        self.listen("stop.arrived", self.late_letter)
        self.wishes = Rotator(self.WISHES, self.rng)

    def preflight(self, msg):
        s = self.state
        self.say(msg.t, f"All {fmt_big(s.total_kids)} wish letters read and sorted, in 140+ languages. "
                        "Top wishes this year: building bricks, bikes, books, art kits and anything that glows.",
                 to="workshop")

    def late_letter(self, msg):
        hub: Hub = msg.data["hub"]
        if not self.ready(msg.t) or self.rng.random() > 0.08:
            return
        langs = hub.extra.get("languages", "")
        code = langs.split(",")[0].split("-")[0] if langs else ""
        lang = LANGUAGES.get(code, "the local language")
        wish, reply = self.wishes.next()
        self.say(msg.t, f"Late letter from {hub.name}, written in {lang}: they want {wish}. Workshop, can you make it in time?",
                 to="workshop")
        self.bus.publish(Message(msg.t + 0.8 * MIN, self.id, "letter.late", data={"reply": reply}))


class WorkshopElf(Elf):
    id = "workshop"
    name = "Workshop Elf"
    role = "Plans gift production and inventory so every order is ready on time."
    concept = "Planning and scheduling"
    color = "#ff9b6b"
    short = 'Workshop'
    tools = ['Production scheduler (pretend)']
    rules = [
        'Confirms all production is finished before take-off.',
        'Answers every rush order from the Letter Reader Elf.',
    ]
    why = ('Planning agents break a goal into tasks, schedule them, and fit in new requests as they arrive.')

    def subscribe(self):
        self.listen("mission.preflight", self.preflight)
        self.listen("letter.late", self.rush_order)

    def preflight(self, msg):
        self.say(msg.t + 4 * MIN, "Production finished 3 hours early. Every gift is made, wrapped, labelled and matched to its letter.",
                 to="loader")

    def rush_order(self, msg):
        self.say(msg.t, msg.data["reply"], to="letters")


class RouteElf(Elf):
    id = "route"
    name = "Route Elf"
    role = "Plans the flight path around the globe, following midnight from time zone to time zone."
    concept = "Route optimisation"
    color = "#5fe3c0"
    short = 'Route'
    tools = ['Time zone table', 'Great-circle distance']
    rules = [
        'Groups all hubs by time zone, earliest midnight first.',
        "Gives each time zone a window from its local midnight until the next zone's midnight.",
        'Inside a window, visits the nearest hub next and gives big cities more time.',
        'Replans around every storm the Weather Elf reports.',
    ]
    why = ('Optimisation is classic AI: searching a huge space of possible routes for a good plan quickly, then replanning when the world changes.')
    cooldown = 75 * MIN

    def subscribe(self):
        self.listen("mission.preflight", self.preflight)
        self.listen("weather.alert", self.reroute)
        self.listen("window.opened", self.on_window)
        self.alts = Rotator([
            "Rerouting {dir} of it. Adds {n} minutes, still on schedule.",
            "New path plotted {dir} of the cell. {n} minutes slower, zero bumps.",
            "Climbing above it and dropping back in {dir} of town. Costs {n} minutes.",
        ], self.rng)

    def plan(self, hubs: list[Hub], window_end_minutes: float = 60) -> list[Hub]:
        """
        The core planning step.
        1. Group hubs by time zone, earliest midnight first.
        2. Each time zone gets a delivery window: from its local midnight
           until the next time zone reaches midnight.
        3. Inside a window, visit hubs with a nearest-neighbour route and
           give bigger hubs more of the window's time.
        """
        groups: dict[int, list[Hub]] = {}
        for h in hubs:
            groups.setdefault(h.utc_offset_min, []).append(h)
        offsets = sorted(groups, reverse=True)
        first = offsets[0]
        ordered: list[Hub] = []
        self.windows = []
        pos = None
        for i, off in enumerate(offsets):
            start = (first - off) * MIN
            end = (first - offsets[i + 1]) * MIN if i + 1 < len(offsets) else start + window_end_minutes * MIN
            group = groups[off]
            route = self._nearest_neighbour(group, pos)
            total = sum(h.kids for h in route) or 1
            cum = 0
            for h in route:
                h.arrival_t = start + (end - start) * 0.9 * cum / total
                cum += h.kids
            ordered += route
            pos = route[-1]
            self.windows.append({"offset": off, "start": start, "end": end,
                                 "kids": total, "hubs": len(route),
                                 "minutes": (end - start) / MIN,
                                 "label": max(route, key=lambda h: h.kids).name})
        return ordered

    @staticmethod
    def _nearest_neighbour(group: list[Hub], pos: Hub | None) -> list[Hub]:
        left = list(group)
        route = []
        cur = pos or max(left, key=lambda h: h.lat)
        while left:
            nxt = min(left, key=lambda h: great_circle_km(cur.lat, cur.lon, h.lat, h.lon))
            left.remove(nxt)
            route.append(nxt)
            cur = nxt
        return route

    def preflight(self, msg):
        n = len(self.windows)
        self.say(msg.t + 6 * MIN, f"Flight plan ready: {len(self.state.hubs)} hubs across {n} time zones. "
                                  "We start where midnight arrives first and follow it west.", to="head")
        self.last_spoke = -1e12

    def on_window(self, msg):
        d = msg.data
        if (d["kids"] > 40e6 or d["hubs"] >= 10) and self.ready(msg.t):
            self.say(msg.t, f"Midnight reaches {fmt_offset(d['offset'])}. Next {d['minutes']:.0f} minutes: "
                            f"{d['hubs']} hubs around {d['label']} and {fmt_big(d['kids'])} kids.")

    def reroute(self, msg):
        n = self.rng.randint(2, 5)
        direction = self.rng.choice(["north", "south", "east", "west"])
        self.say(msg.t + 0.7 * MIN, self.alts.next().format(dir=direction, n=n), to="weather")


class LoaderElf(Elf):
    id = "loader"
    name = "Sleigh Loader Elf"
    role = "Packs the magic sack in delivery order and plans mid-air refills."
    concept = "Packing optimisation"
    color = "#c9a0ff"
    short = 'Loader'
    tools = ['Sack inventory']
    rules = [
        'Packs presents in the order they will be delivered.',
        'Calls a refill pod when the sack drops below 12%.',
    ]
    why = ('Agents that watch resources and act before they run out keep a system from failing halfway through a job.')

    def subscribe(self):
        self.listen("mission.preflight", self.preflight)
        self.listen("stop.arrived", self.on_stop)

    def preflight(self, msg):
        self.say(msg.t + 8 * MIN, f"Sack packed in delivery order: first {fmt_big(self.state.sack_capacity)} presents on board. "
                                  "Refill pods are waiting along the route.", to="head")

    def on_stop(self, msg):
        s = self.state
        hub: Hub = msg.data["hub"]
        s.sack -= hub.kids / s.sack_capacity
        if s.sack < 0.12 and s.kids_done < s.total_kids * 0.97:
            s.reloads += 1
            s.sack = 1.0
            self.say(msg.t + 0.4 * MIN, f"Sack below 12%. Refill pod #{s.reloads} docked over {hub.name}: "
                                        f"{fmt_big(s.sack_capacity)} presents loaded in 90 seconds.")


class WeatherElf(Elf):
    id = "weather"
    name = "Weather Elf"
    role = "Watches the forecast ahead of the sleigh and warns the Route Elf about storms."
    concept = "Tool use (weather API)"
    color = "#9fb8ff"
    short = 'Weather'
    tools = ['Weather service: forecast(lat, lon)']
    rules = [
        'Checks the forecast at every stop.',
        "Warns the Route Elf when a storm's severity is 75% or more.",
        'Flags anything above 95% as severe, so the Head Elf can involve Santa.',
        'Waits 85 minutes between alerts.',
    ]
    why = ("Tool use lets an agent fetch facts it can't know on its own, like calling a weather service, instead of guessing.")
    cooldown = 85 * MIN

    def subscribe(self):
        self.tool = WeatherService(self.rng)
        self.listen("mission.preflight", self.preflight)
        self.listen("stop.arrived", self.check)

    def preflight(self, msg):
        self.say(msg.t + 10 * MIN, "Global outlook: snow across the northern half, summer storms down south, "
                                   "a calm night over most oceans. I'll call out anything nasty ahead.", to="route")

    def check(self, msg):
        hub: Hub = msg.data["hub"]
        if not self.ready(msg.t):
            return
        f = self.tool.forecast(hub.lat, hub.lon)
        if f["severity"] < 0.75:
            return
        self.say(msg.t, f"Heads up: {f['condition']} ahead near {hub.name}, {hub.country}. Severity {f['severity']:.0%}.",
                 to="route", topic="weather.alert", severity=f["severity"])
        if f["severity"] > 0.95:
            self.bus.publish(Message(msg.t, self.id, "weather.severe",
                                     data={"hub": hub, "condition": f["condition"]}))


class WellnessElf(Elf):
    id = "wellness"
    name = "Reindeer Wellness Elf"
    role = "Tracks reindeer stamina, rotates the team, and keeps count of Santa's cookies."
    concept = "Monitoring and alerts"
    color = "#ff7f9e"
    short = 'Wellness'
    tools = ['Stamina monitor', 'Cookie counter']
    rules = [
        'Lowers reindeer stamina with every rooftop visited.',
        'Swaps in a fresh pair when stamina drops below 30%.',
        'Reports cookie milestones.',
    ]
    why = ('Monitoring agents watch health signals and fix things automatically, before a small problem becomes a big one.')

    TEAMS = ["Dasher and Dancer", "Prancer and Vixen", "Comet and Cupid", "Donner and Blitzen"]
    COOKIE_NOTES = [
        "Santa has now had {c} cookie bites. Milk levels normal. Suggesting a carrot or two.",
        "Cookie count passes {c}. Santa says it's for morale. I've logged it as fuel.",
        "{c} cookies and counting. Reindeer are asking where their share is.",
    ]

    def subscribe(self):
        self.listen("mission.preflight", self.preflight)
        self.listen("stop.arrived", self.on_stop)
        self.team = 0
        self.next_cookie_mark = 150e6
        self.cookie_note = 0

    def preflight(self, msg):
        self.say(msg.t + 12 * MIN, f"Reindeer fed, checked and rested. {self.TEAMS[0]} lead the first leg.", to="head")

    def on_stop(self, msg):
        s = self.state
        hub: Hub = msg.data["hub"]
        # stamina drains with the number of rooftops visited
        s.stamina -= hub.homes / s.total_homes * 520 * (0.85 + 0.3 * self.rng.random())
        if s.stamina < 30:
            s.swaps += 1
            self.team = (self.team + 1) % len(self.TEAMS)
            self.say(msg.t + 0.2 * MIN, f"Lead pair at {s.stamina:.0f}% stamina. Swapping in {self.TEAMS[self.team]}. "
                                        "Team back to 100%.")
            s.stamina = 100.0
        cookies = s.homes_done * COOKIE_HOMES
        if cookies >= self.next_cookie_mark and self.cookie_note < len(self.COOKIE_NOTES):
            self.say(msg.t + 0.5 * MIN, self.COOKIE_NOTES[self.cookie_note].format(c=fmt_big(self.next_cookie_mark)))
            self.cookie_note += 1
            self.next_cookie_mark *= 2.2


class NightWatchElf(Elf):
    id = "nightwatch"
    name = "Night Watch Elf"
    role = "Handles surprises at the doorstep: kids awake, no chimney, curious pets."
    concept = "Exception handling and fallback plans"
    color = "#7be08f"
    short = 'Night Watch'
    tools = []
    rules = [
        "At each stop there's a 45% chance something unexpected happens.",
        'Always has a Plan B: wait, approach another way, or switch delivery method.',
        'Waits 65 minutes between reports.',
    ]
    why = ('Real-world agents meet edge cases constantly. Good systems expect failure and have fallbacks instead of getting stuck.')
    cooldown = 65 * MIN

    LINES = [
        "Kid awake in {city}, reading under the covers with a torch. Plan B: circle back in {n} minutes.",
        "Two kids in {city} are 'just checking' the window. Parking behind a cloud for {n} minutes.",
        "Dog on night patrol in {city}. Deployed one gift-wrapped chew toy. Delivery complete.",
        "No chimney in {pct}% of homes in {city}. Switching to the balcony-and-window method.",
        "Cat asleep in the exact spot under the tree in {city}. Presents placed politely around the cat.",
        "A kid in {city} set up a camera to catch Santa. Approaching from the blind spot.",
        "Front door in {city} has a sign: 'Santa please use the cat flap'. Noted. Using the window.",
        "Kid in {city} left out a drawing of the reindeer. Taking it back to the North Pole for the wall.",
    ]

    def subscribe(self):
        self.listen("stop.arrived", self.on_stop)
        self.lines = Rotator(self.LINES, self.rng)

    def on_stop(self, msg):
        hub: Hub = msg.data["hub"]
        if not self.ready(msg.t) or self.rng.random() > 0.45:
            return
        self.state.surprises += 1
        line = self.lines.next().format(city=hub.name, n=self.rng.randint(4, 9), pct=self.rng.randint(55, 85))
        self.say(msg.t, line)


TOPICS = {
    "mission.preflight": "Pre-flight checks begin",
    "mission.preflight_done": "Every pre-flight check is in",
    "mission.launch": "The sleigh takes off",
    "mission.complete": "The last present is delivered",
    "window.opened": "Midnight reaches a new time zone",
    "stop.arrived": "The sleigh reaches a delivery hub",
    "weather.alert": "The Weather Elf warns about a storm",
    "weather.severe": "A storm is too big to handle alone",
    "letter.late": "A late letter needs a rush order",
    "escalation.santa": "A decision needs Santa",
}

ELF_CLASSES = [HeadElf, LetterReaderElf, WorkshopElf, RouteElf, LoaderElf, WeatherElf, WellnessElf, NightWatchElf]
