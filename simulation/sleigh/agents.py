"""
The elf team: eight AI agents, plus Santa as the human in the loop.

Each elf:
  * has one clear job (a "role"),
  * listens to the topics it cares about on the message bus,
  * has tools: the actions it can take,
  * talks on Elf Radio, with a cooldown so nobody hogs the channel.

The code decides WHEN an elf must act (a storm ahead, tired reindeer).
The elf's brain decides WHAT to do (see brain.py): either the fixed rules,
or a real language model. Safety rules in code can still overrule the model.

The Head Elf is the supervisor. It doesn't do the specialist work itself;
it watches the whole mission, announces milestones, and escalates the
hard calls to Santa.
"""

from __future__ import annotations

import inspect
import random
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .brain import Decision, RuleBrain, Tool
from .bus import Message, MessageBus
from .tools import LANGUAGES, Rotator, WeatherService
from .world import CONTINENT_NAMES, Hub, great_circle_km

MIN = 60.0  # one minute of simulation time, in seconds
NAMES = {"world": "Mission clock"}   # agent id -> display name, filled in as agents start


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
    oversight: str = "normal"    # "high": Santa approves surge, big storms, odd wishes, breaks and the finish
    santa_decisions: int = 0
    santa_overrules: int = 0     # times Santa picked something other than the AI's recommendation
    storm_gates: int = 0
    last_storm_gate_t: float = -1e9
    letter_gates: int = 0
    weather_minutes: int = 0     # minutes added by reroutes
    current: Hub | None = None
    previous: Hub | None = None
    launch_utc: datetime | None = None
    seen_continents: set = field(default_factory=set)


class Elf:
    id = "elf"
    name = "Elf"
    role = ""
    concept = ""
    color = "#ffffff"
    cooldown = 0.0         # minimum simulation seconds between radio messages
    short = "Elf"          # short label for the network diagram
    services: list[str] = []  # outside services this agent can call
    rules: list[str] = []  # how it decides, in plain words (also the AI's guidelines)
    why = ""               # what this pattern is for in real AI systems

    def __init__(self, bus: MessageBus, state: MissionState, brain=None) -> None:
        self.bus = bus
        self.state = state
        self.rng = state.rng
        self.brain = brain or RuleBrain()
        self.last_spoke = -1e12
        self.topics: list[str] = []
        self.actions: dict[str, Tool] = {}
        self.history: list[str] = []
        NAMES[self.id] = self.name
        self.subscribe()

    # ---- wiring --------------------------------------------------------
    def subscribe(self) -> None:  # overridden by each elf
        pass

    def listen(self, topic: str, handler) -> None:
        """Subscribe to a topic on the bus, and remember it for the website."""
        if topic not in self.topics:
            self.topics.append(topic)
        self.bus.subscribe(topic, handler)

    def tool(self, name: str, description: str, silent: bool = False, **params) -> Tool:
        tl = Tool(name, description, params, silent)
        self.actions[name] = tl
        return tl

    # ---- thinking ------------------------------------------------------
    def decide(self, t: float, situation: str, tools: list[Tool], fallback: Decision, check=None) -> Decision:
        d = self.brain.decide(self, t, situation, tools, fallback, check)
        where = self.state.current.name if self.state.current else "North Pole"
        self.history.append(f"{where}: {d.action}({', '.join(f'{k}={v}' for k, v in d.args.items())})")
        return d

    def override(self, d: Decision, action: str, args: dict, message: str, note: str) -> Decision:
        """A safety rule in code overrules the brain."""
        self.brain.stats["overrides"] += 1
        return Decision(action=action, args=args, message=message, thought=d.thought,
                        source="override", note=note, ms=d.ms, tokens=d.tokens)

    def clock(self, t: float) -> str:
        if not self.state.launch_utc:
            return f"t={t / 60:.0f} min"
        d = self.state.launch_utc + timedelta(seconds=t)
        return d.strftime("%a %d Dec, %H:%M UTC")

    def recent_messages(self, t: float, n: int = 5) -> list[str]:
        out = []
        for m in reversed(self.bus.log):
            if m.t > t or m.sender == self.id:
                continue
            if m.to in (self.id, "all"):
                to = "everyone" if m.to == "all" else NAMES.get(m.to, m.to)
                out.append(f"{NAMES.get(m.sender, m.sender)} to {to}: {m.text}")
            if len(out) >= n:
                break
        return list(reversed(out))

    # ---- talking -------------------------------------------------------
    def ready(self, t: float) -> bool:
        return t - self.last_spoke >= self.cooldown

    def say(self, t: float, text: str, to: str = "all", topic: str = "radio",
            decision: Decision | None = None, **data) -> None:
        if not text:
            return
        self.last_spoke = t
        self.bus.publish(Message(t=t, sender=self.id, topic=topic, text=text, to=to,
                                 data={**data, "decision": decision}))

    def act(self, t: float, d: Decision, to: str = "all", topic: str = "radio", **data) -> None:
        """Say what the decision says (if anything) and record the decision with it."""
        if d.message and not self.actions.get(d.action, Tool(d.action, "")).silent:
            self.say(t, d.message, to=to, topic=topic, decision=d, **data)

    def profile(self) -> dict:
        return {"id": self.id, "name": self.name, "short": self.short,
                "role": self.role, "concept": self.concept, "color": self.color,
                "listens": self.topics,
                "tools": [f"{tl.signature()}: {tl.description}" for tl in self.actions.values()] + self.services,
                "rules": self.rules, "why": self.why, "cooldown_min": round(self.cooldown / MIN),
                "code": type(self).__name__, "code_line": inspect.getsourcelines(type(self))[1]}


def say_rule(action: str, message: str, **args) -> Decision:
    return Decision(action=action, args=args, message=message)


# --------------------------------------------------------------------------
# Santa: the human in the loop
# --------------------------------------------------------------------------
class Santa(Elf):
    id = "santa"
    name = "Santa"
    role = "Human in the loop. Approves the launch and makes the tough calls."
    concept = "Human-in-the-loop approval"
    color = "#e2484f"
    short = "Santa"
    rules = [
        "Only steps in when the Head Elf asks for a decision.",
        "Must approve the launch before the sleigh can leave.",
        "Chooses between the options the Head Elf lays out, such as safety versus speed.",
    ]
    why = ("Real agent systems keep a person in charge of risky or irreversible actions. "
           "The agents prepare the decision and a human makes it.")
    interactive = False   # True: a real person answers in the Terminal

    def subscribe(self):
        self.listen("escalation.santa", self.decide_now)

    def decide_now(self, msg: Message):
        q = msg.data
        s = self.state
        options = q.get("options", [])
        rec = q.get("recommended", q.get("default", 0))
        choice = rec
        replies = q.get("replies") or ["Approved."] * max(1, len(options))
        live = self.interactive and sys.stdin.isatty()
        s.santa_decisions += 1
        if live:
            print("\n" + "=" * 74)
            print(f"  SANTA, YOUR CALL  (#{s.santa_decisions})      {self.clock(msg.t)}")
            print(f"\n  Head Elf: {q.get('question', '')}\n")
            for i, o in enumerate(options, 1):
                print(f"    {i}. {o}{'   <- Head Elf recommends' if i - 1 == rec else ''}")
            if q.get("why"):
                print(f"\n  Why: {q['why']}")
            raw = input(f"\n  Your choice [1-{len(options)}, Enter = {rec + 1}]: ").strip()
            if raw.isdigit() and 1 <= int(raw) <= len(options):
                choice = int(raw) - 1
            typed = input("  Say something to the team (Enter for a ready-made line): ").strip()
            reply = typed or replies[choice]
            print("=" * 74 + "\n  ...the sleigh flies on\n", flush=True)
        else:
            reply = replies[choice]
        note = ""
        if choice != rec and len(options) > 1:
            s.santa_overrules += 1
            note = "Santa went against the Head Elf's recommendation"
        d = Decision(action="choose", args={"option": options[choice] if options else "go"}, message=reply,
                     source="human" if live else "rule", note=note)
        self.say(msg.t + 1.5 * MIN, reply, to="head", decision=d)
        if q.get("on_choice"):
            q["on_choice"](choice)


# --------------------------------------------------------------------------
# Head Elf: the supervisor / orchestrator
# --------------------------------------------------------------------------
class HeadElf(Elf):
    id = "head"
    name = "Head Elf"
    role = "Runs mission control. Coordinates the team and escalates big decisions to Santa."
    concept = "Supervisor agent (orchestration)"
    color = "#ffc768"
    short = "Head Elf"
    rules = [
        "Asks Santa for a go once every elf has reported in.",
        "Announces milestones: new continents and 25, 50, 75 and 90% delivered.",
        "Turns on surge mode when a time zone has more than 6 million kids per minute.",
        "Escalates the worst storms to Santa, at most twice a night.",
    ]
    why = ("A supervisor agent doesn't do the specialist work. It watches the big picture, sends problems "
           "to the right agent and decides when a human must be involved.")

    def subscribe(self):
        self.listen("mission.preflight_done", self.ask_for_launch)
        self.listen("mission.launch", self.launch)
        self.listen("window.opened", self.on_window)
        self.listen("stop.arrived", self.on_stop)
        self.listen("weather.severe", self.on_severe)
        self.listen("mission.complete", self.complete)
        self.milestones = [0.25, 0.5, 0.75, 0.9]
        self.announce = self.tool("announce", "Send a short announcement to the whole team")
        self.ask_santa = self.tool("escalate_to_santa", "Ask Santa to make a decision", question="text")
        self.recommend = self.tool("ask_santa_to_choose", "Lay out the options for Santa and recommend one",
                                   recommend="text", reason="text")
        self.listen("approval.request", self.on_approval_request)
        self.asked_surge = False
        self.handle = self.tool("decide_myself", "Make the call without bothering Santa",
                                choice={"type": "string", "enum": ["around", "through"]})

    def ask_for_launch(self, msg):
        d = self.decide(msg.t, "Every elf has finished its pre-flight report. The sleigh can't leave without Santa's approval. "
                               "Ask Santa for a go.", [self.ask_santa],
                        say_rule("escalate_to_santa", "Every elf reports green. Santa, we're ready for launch. Do we have a go?",
                                 question="Ready for launch?"))
        self.act(msg.t, d, to="santa")
        self.bus.publish(Message(msg.t, self.id, "escalation.santa", data={
            "question": "Every elf reports green. Approve the launch?",
            "options": ["Go!", "Wait five minutes"], "default": 0,
            "replies": ["Go! Ho ho ho, let's fly.", "Five more minutes for a last cocoa. Then we fly."]}))

    def launch(self, msg):
        first: Hub = msg.data["first"]
        d = self.decide(msg.t, f"Take-off. First stop: {first.name}, {first.country}, where it has just turned midnight. "
                               "From here the sleigh follows midnight westward around the planet. Announce the launch.",
                        [self.announce],
                        say_rule("announce", f"Wheels up! First stop is {first.name}, {first.country}, where it has just turned midnight. "
                                             "From here we chase midnight westward around the planet."))
        self.act(msg.t, d)

    def on_window(self, msg):
        w = msg.data
        rate = w["kids"] / max(w["minutes"], 1)
        if rate > 6e6 and self.state.oversight == "high" and not self.asked_surge:
            self.asked_surge = True
            s = self.state

            def surge(choice):
                if choice == 0:
                    s.stamina = max(20, s.stamina - 12)      # everyone pulls: faster, more tiring
                else:
                    s.weather_minutes += 4                    # normal pace: window runs a little late
            self.request_approval(
                msg.t + 0.5 * MIN,
                f"Midnight reaches {fmt_offset(w['offset'])}: {fmt_big(w['kids'])} kids in {w['minutes']:.0f} minutes "
                f"({fmt_big(rate)} per minute), the biggest rush of the night. Lead reindeer stamina is {s.stamina:.0f}%.",
                [("surge", "Surge mode: all four reindeer pairs pull together (faster, everyone gets more tired)"),
                 ("normal", "Keep normal pace (the window may run about 4 minutes late)")], 0,
                ["Surge mode it is. All paws on deck!", "Steady pace. A few minutes late beats tired reindeer."],
                surge, "Santa, the biggest rush of the night is here. Surge mode, or keep normal pace?")
            return
        if rate > 6e6:
            d = self.decide(msg.t, f"Midnight reaches {fmt_offset(w['offset'])}. This time zone has {fmt_big(w['kids'])} kids "
                                   f"to reach in {w['minutes']:.0f} minutes ({fmt_big(rate)} per minute), the biggest rush of the night. "
                                   "Turn on surge mode and tell the team.", [self.announce],
                            say_rule("announce", f"Surge mode for {fmt_offset(w['offset'])}: {fmt_big(w['kids'])} kids in "
                                                 f"{w['minutes']:.0f} minutes. All elves, this window gets priority."))
            self.act(msg.t + 0.5 * MIN, d)

    def on_stop(self, msg):
        s = self.state
        hub: Hub = msg.data["hub"]
        if hub.continent not in s.seen_continents and hub.continent in CONTINENT_NAMES:
            s.seen_continents.add(hub.continent)
            if len(s.seen_continents) > 1:
                cont = CONTINENT_NAMES[hub.continent]
                d = self.decide(msg.t, f"The sleigh just crossed into {cont}. First stop there: {hub.name}, {hub.country}. Tell the team.",
                                [self.announce],
                                say_rule("announce", f"Crossing into {cont}. First stop there: {hub.name}, {hub.country}."))
                self.act(msg.t, d)
        done = s.kids_done / s.total_kids
        if self.milestones and done >= self.milestones[0]:
            m = self.milestones.pop(0)
            if m == 0.5 and s.oversight == "high":
                def brk(choice):
                    if choice == 0:
                        s.stamina = min(100, s.stamina + 20)
                        s.weather_minutes += 5
                self.request_approval(
                    msg.t + 0.3 * MIN,
                    f"Halfway: 50% of the world's kids have their presents. Lead reindeer stamina is {s.stamina:.0f}%. "
                    f"Reroutes have added {s.weather_minutes} minutes so far.",
                    [("break", "Give all the reindeer a 5-minute cocoa break (+20% stamina, +5 minutes)"),
                     ("keep_going", "Keep flying, we're on schedule")], 0 if s.stamina < 60 else 1,
                    ["Cocoa break! Five minutes, then back to it.", "Halfway already? Keep flying, team!"],
                    brk, "Santa, we're halfway. Cocoa break for the reindeer, or keep flying?")
                return
            d = self.decide(msg.t, f"{int(m * 100)}% of the world's kids now have their presents. Reroutes so far added "
                                   f"{s.weather_minutes} minutes. The sleigh is on schedule. Announce the milestone.",
                            [self.announce],
                            say_rule("announce", f"{int(m * 100)}% of the world's kids have their presents. Sleigh is on schedule."))
            self.act(msg.t + 0.3 * MIN, d)

    def on_severe(self, msg):
        if self.state.escalations >= 2:
            return
        if abs(msg.t - self.state.last_storm_gate_t) < 10 * MIN:
            return   # Santa is already deciding this storm through the Route Elf's plan
        hub: Hub = msg.data["hub"]
        cond = msg.data["condition"]
        fallback = say_rule("escalate_to_santa",
                            f"Santa, I need a call on {cond} near {hub.name}. Fly around it (+6 min) or straight through "
                            "(reindeer lose 10% stamina)?", question=f"{cond} near {hub.name}: around or through?")
        d = self.decide(msg.t + MIN,
                        f"The Weather Elf flagged {cond} near {hub.name}, {hub.country} as severe. Options: fly around it "
                        f"(adds 6 minutes) or straight through (reindeer lose 10% stamina; stamina is now {self.state.stamina:.0f}%). "
                        "You can ask Santa, or decide yourself if it's clear-cut. Santa has been asked "
                        f"{self.state.escalations} time(s) tonight.", [self.ask_santa, self.handle], fallback)
        if d.action == "decide_myself":
            self.act(msg.t + MIN, d)
            self.apply_weather_choice(0 if d.args.get("choice") == "around" else 1)
            return
        self.state.escalations += 1
        self.act(msg.t + MIN, d, to="santa")
        self.bus.publish(Message(msg.t + MIN, self.id, "escalation.santa", data={
            "question": f"{cond} near {hub.name}. Fly around it (+6 min) or straight through (-10% stamina)?",
            "options": ["Fly around it", "Straight through"],
            "default": 0 if self.state.escalations == 1 else 1,
            "replies": ["Fly around it. Nobody gets hurt on my watch, and we've got time in the schedule.",
                        "Straight through, carefully. The kids there are waiting and the team is strong tonight."],
            "on_choice": self.apply_weather_choice}))

    def request_approval(self, t: float, situation: str, options: list[tuple[str, str]], rec_default: int,
                         replies: list[str], on_choice, fallback_question: str):
        """
        Human-in-the-loop gate: the Head Elf (AI) recommends one option and asks Santa.
        options: (short key, full label). The run pauses here when Santa is a real person.
        """
        keys = [k for k, _ in options]
        tool = Tool("ask_santa_to_choose", "Lay out the options for Santa and recommend one",
                    {"recommend": {"type": "string", "enum": keys}, "reason": {"type": "string"}})
        listing = "\n".join(f"- {k}: {label}" for k, label in options)
        d = self.decide(t, f"{situation}\nOptions for Santa:\n{listing}\n"
                           "Ask Santa to decide (your message is the question), recommend the option you think is best, "
                           "and give a one-line reason.", [tool],
                        say_rule("ask_santa_to_choose", fallback_question, recommend=keys[rec_default], reason="standard procedure"))
        rec = keys.index(d.args["recommend"]) if d.args.get("recommend") in keys else rec_default
        self.act(t, d, to="santa")
        self.bus.publish(Message(t, self.id, "escalation.santa", data={
            "question": d.message or fallback_question, "options": [label for _, label in options],
            "recommended": rec, "why": d.args.get("reason", "") if d.source == "ai" else "",
            "replies": replies, "on_choice": on_choice}))

    def on_approval_request(self, msg):
        r = msg.data
        self.request_approval(msg.t, r["situation"], r["options"], r.get("rec", 0), r["replies"], r["on_choice"], r["question"])

    def apply_weather_choice(self, choice: int):
        if choice == 0:
            self.state.weather_minutes += 6
        else:
            self.state.stamina = max(5, self.state.stamina - 10)

    def complete(self, msg):
        s = self.state
        if s.oversight == "high":
            def sweep(choice):
                if choice == 1:
                    s.weather_minutes += 10
            self.request_approval(
                msg.t - 4 * MIN,
                f"The last hub is done. {fmt_big(s.kids_done)} kids reached. Every planned stop got its presents.",
                [("home", "Head home to the North Pole"),
                 ("sweep", "One last sweep for any missed homes (+10 minutes)")], 0,
                ["Home we go. Ho ho ho!", "One last sweep. Nobody gets left out on my watch."],
                sweep, "Santa, every stop is done. Head home, or one last sweep?")
        d = self.decide(msg.t, f"The last present is delivered. Totals: {fmt_big(s.kids_done)} kids, {fmt_big(s.homes_done)} homes, "
                               f"{len(s.hubs)} hubs in {len({h.country for h in s.hubs})} countries and territories, "
                               f"{s.reloads} sack refills, {s.swaps} reindeer swaps, {s.weather_minutes} minutes added by reroutes. "
                               "Nobody was missed. Close the mission and thank the team.", [self.announce],
                        say_rule("announce", f"Mission complete. {fmt_big(s.kids_done)} kids, {fmt_big(s.homes_done)} homes, "
                                             f"{len(s.hubs)} hubs in {len({h.country for h in s.hubs})} countries and territories. "
                                             "Nobody missed. Great work, team."))
        self.act(msg.t, d)


# --------------------------------------------------------------------------
# Specialist elves
# --------------------------------------------------------------------------
LETTERS = [
    {"name": "Amara", "key": "telescope", "age": 8, "text": "Dear Santa, I would like a telescope so I can spot your sleigh next year. I will share it with my brother, mostly.",
     "wants": "a telescope", "order": {"item": "telescope", "for_whom": "Amara"},
     "reply": ("make_it", {"item": "telescope", "minutes": 4}, "Telescope built, wrapped and loaded. Slightly smaller sleigh-spotting range than requested.")},
    {"name": "Leo", "key": "robot", "age": 9, "text": "Santa, can you bring me a robot that does my homework? Maths especially. Thank you, Leo.",
     "wants": "a robot that does their homework", "order": {"item": "homework robot", "for_whom": "Leo"},
     "reply": ("suggest_alternative", {"alternative": "robot that helps with homework", "reason": "doing it for him is against Workshop policy"},
               "We made a robot that helps with homework. Doing it for them is against Workshop policy.")},
    {"name": "Sofia", "key": "puppy", "age": 6, "text": "Dear Santa. I want a puppy that never grows up so it can always sleep in my bed. Love Sofia",
     "wants": "a puppy that never grows up", "order": {"item": "puppy that never grows up", "for_whom": "Sofia"},
     "reply": ("suggest_alternative", {"alternative": "extra-soft plush puppy", "reason": "real puppies grow up"},
               "One extra-soft plush puppy, guaranteed to stay small forever.")},
    {"name": "Kofi", "key": "snow", "age": 7, "text": "Santa, it never snows here. Please can you bring snow? Just a little bit is fine.",
     "wants": "snow, where it never snows", "order": {"item": "snow", "for_whom": "Kofi"},
     "reply": ("suggest_alternative", {"alternative": "snow globe and paper snowflake kit", "reason": "snow melts in the sleigh"},
               "Packed a snow globe and a recipe for paper snowflakes.")},
    {"name": "Mia", "key": "bike", "age": 10, "text": "Hi Santa, I'd like a bike. With rocket boosters if possible. If not, a bike. Thanks!",
     "wants": "a bike with rocket boosters", "order": {"item": "bike with rocket boosters", "for_whom": "Mia"},
     "reply": ("suggest_alternative", {"alternative": "bike with a very loud bell", "reason": "rocket boosters aren't safe"},
               "Bike: yes. Rocket boosters: no. Added a very loud bell instead.")},
    {"name": "Ravi", "key": "dinosaur", "age": 5, "text": "Dear Santa I want a real dinosaur. A nice one. It can live in the garden.",
     "wants": "a real dinosaur", "order": {"item": "real dinosaur", "for_whom": "Ravi"},
     "reply": ("suggest_alternative", {"alternative": "dinosaur model kit", "reason": "real dinosaurs are 66 million years out of stock"},
               "Real dinosaurs are on backorder for 66 million years. Sent a dinosaur model kit.")},
    {"name": "Noor", "key": "book", "age": 8, "text": "Santa, I want a book where I am the hero and I beat a dragon. My name is Noor, so the hero is called Noor.",
     "wants": "a book where they are the hero", "order": {"item": "storybook starring Noor", "for_whom": "Noor"},
     "reply": ("make_it", {"item": "personalised storybook", "minutes": 1}, "Printed a personalised storybook with them as the hero. Took 38 seconds.")},
    {"name": "Elias", "key": "brother", "age": 9, "text": "Dear Santa, please give my present to my little brother instead. He was sick this year. From Elias.",
     "wants": "a present for their little brother instead", "order": {"item": "present for little brother", "for_whom": "Elias's little brother"},
     "reply": ("make_it", {"item": "present for Elias and one for his brother", "minutes": 3}, "Done, and we added one for them too. Kindness counts double.")},
]


class LetterReaderElf(Elf):
    id = "letters"
    name = "Letter Reader Elf"
    role = "Reads every wish letter, in any language, and turns it into a gift order."
    concept = "Language understanding"
    color = "#8fd3ff"
    cooldown = 200 * MIN
    short = "Letters"
    services = ["Letter archive (pretend)"]
    rules = [
        "Reads and sorts every letter before take-off.",
        "About one stop in twelve brings a late letter, which becomes a rush order for the Workshop Elf.",
        "Waits at least 200 minutes between late-letter calls.",
    ]
    why = ("Language models are good at turning messy human writing, in any language, into clean structured "
           "data that other systems can act on.")

    def subscribe(self):
        self.listen("mission.preflight", self.preflight)
        self.listen("stop.arrived", self.late_letter)
        self.letters = Rotator(LETTERS, self.rng)
        self.report = self.tool("report", "Report your status to the team")
        self.order = self.tool("create_gift_order", "Turn the letter into a gift order for the Workshop",
                               item="text", for_whom="text")

    def preflight(self, msg):
        s = self.state
        d = self.decide(msg.t, f"Pre-flight check. You have read and sorted all {fmt_big(s.total_kids)} wish letters, written in "
                               "140+ languages. Top wishes: building bricks, bikes, books, art kits and anything that glows. "
                               "Report to the Workshop Elf.", [self.report],
                        say_rule("report", f"All {fmt_big(s.total_kids)} wish letters read and sorted, in 140+ languages. "
                                           "Top wishes this year: building bricks, bikes, books, art kits and anything that glows."))
        self.act(msg.t, d, to="workshop")

    def late_letter(self, msg):
        hub: Hub = msg.data["hub"]
        if not self.ready(msg.t) or self.rng.random() > 0.08:
            return
        langs = hub.extra.get("languages", "")
        code = langs.split(",")[0].split("-")[0] if langs else ""
        lang = LANGUAGES.get(code, "the local language")
        letter = self.letters.next()
        d = self.decide(msg.t, f"A late letter just arrived from {hub.name}, {hub.country}, written in {lang} "
                               f"(translated): \"{letter['text']}\" ({letter['name']}, age {letter['age']}). "
                               "Turn it into a gift order and ask the Workshop Elf to make it in time.", [self.order],
                        say_rule("create_gift_order", f"Late letter from {hub.name}, written in {lang}: they want "
                                                      f"{letter['wants']}. Workshop, can you make it in time?", **letter["order"]))
        self.act(msg.t, d, to="workshop")
        self.bus.publish(Message(msg.t + 0.8 * MIN, self.id, "letter.late",
                                 data={"letter": letter, "order": d.args or letter["order"], "city": hub.name}))


class WorkshopElf(Elf):
    id = "workshop"
    name = "Workshop Elf"
    role = "Plans gift production and inventory so every order is ready on time."
    concept = "Planning and scheduling"
    color = "#ff9b6b"
    short = "Workshop"
    services = ["Production scheduler (pretend)"]
    rules = [
        "Confirms all production is finished before take-off.",
        "Answers every rush order from the Letter Reader Elf.",
        "If a wish is impossible or unsafe, suggests the closest kind alternative.",
    ]
    why = "Planning agents break a goal into tasks, schedule them, and fit in new requests as they arrive."

    def subscribe(self):
        self.listen("mission.preflight", self.preflight)
        self.listen("letter.late", self.rush_order)
        self.report = self.tool("report", "Report your status to the team")
        self.make = self.tool("make_it", "Build and wrap the gift now", item="text",
                              minutes={"type": "integer", "min": 1, "max": 30})
        self.alt = self.tool("suggest_alternative", "Make the closest safe, possible gift instead",
                             alternative="text", reason="text")

    def preflight(self, msg):
        d = self.decide(msg.t + 4 * MIN, "Pre-flight check. Production finished 3 hours early: every gift is made, wrapped, "
                                         "labelled and matched to its letter. Report to the Sleigh Loader Elf.", [self.report],
                        say_rule("report", "Production finished 3 hours early. Every gift is made, wrapped, labelled and matched to its letter."))
        self.act(msg.t + 4 * MIN, d, to="loader")

    def rush_order(self, msg):
        letter, order = msg.data["letter"], msg.data["order"]
        action, args, text = letter["reply"]
        key = letter["key"]

        def stays_on_topic(d: Decision):
            said = (d.message + " " + " ".join(map(str, d.args.values()))).lower()
            if key not in said:
                return f"the answer must be about the kid's wish ({key}), mention it"
            return None

        d = self.decide(msg.t, f"Rush order from the Letter Reader Elf for a kid in {msg.data['city']}. "
                               f"The wish: {letter['wants']} (for {order.get('for_whom')}). The letter said: \"{letter['text']}\" "
                               "The sleigh passes in about 20 minutes. Make it, or offer the closest kind alternative "
                               "if it's impossible or unsafe.", [self.make, self.alt], say_rule(action, text, **args),
                        check=stays_on_topic)
        self.act(msg.t, d, to="letters")
        st = self.state
        if st.oversight == "high" and d.action == "suggest_alternative" and st.letter_gates < 2:
            st.letter_gates += 1
            alt = d.args.get("alternative", "the alternative")
            who = order.get("for_whom", "the kid")

            def wish(choice):
                if choice == 1:
                    self.say(msg.t + 3 * MIN, f"Adding Santa's handwritten note for {who}, explaining why we sent the {alt}.",
                             to="letters", decision=Decision("add_note", {"from": "Santa"}, source="human"))
            self.bus.publish(Message(msg.t + 0.6 * MIN, self.id, "approval.request", data={
                "situation": f"A kid asked for {letter['wants']}. The Workshop Elf proposes: {alt}. Its message: {d.message}",
                "options": [("approve", f"Approve the {alt}"),
                            ("approve_with_note", "Approve it, and add a handwritten note from Santa explaining why")],
                "rec": 0,
                "replies": ["Approved. Good thinking, Workshop.", "Approved, and I'll write the note myself."],
                "on_choice": wish,
                "question": f"Santa, {who} wished for {letter['wants']}. Workshop suggests {alt}. Approve?"}))


class RouteElf(Elf):
    id = "route"
    name = "Route Elf"
    role = "Plans the flight path around the globe, following midnight from time zone to time zone."
    concept = "Route optimisation"
    color = "#5fe3c0"
    cooldown = 75 * MIN
    short = "Route"
    services = ["Time zone table", "Great-circle distance"]
    rules = [
        "Groups all hubs by time zone, earliest midnight first.",
        "Gives each time zone a window from its local midnight until the next zone's midnight.",
        "Inside a window, visits the nearest hub next and gives big cities more time.",
        "Replans around storms the Weather Elf reports, keeping the detour as short as possible.",
    ]
    why = ("Optimisation is classic AI: searching a huge space of possible routes for a good plan quickly, "
           "then replanning when the world changes.")

    def subscribe(self):
        self.listen("mission.preflight", self.preflight)
        self.listen("weather.alert", self.on_alert)
        self.listen("window.opened", self.on_window)
        self.report = self.tool("report", "Report your status to the team")
        self.announce = self.tool("announce", "Tell the team what's coming next")
        self.reroute = self.tool("reroute", "Fly around the weather",
                                 direction={"type": "string", "enum": ["north", "south", "east", "west"]},
                                 extra_minutes={"type": "integer", "min": 1, "max": 12})
        self.hold = self.tool("hold_course", "Keep the planned path and fly through carefully", reason="text")
        self.alts = Rotator([
            "Rerouting {dir} of it. Adds {n} minutes, still on schedule.",
            "New path plotted {dir} of the cell. {n} minutes slower, zero bumps.",
            "Climbing above it and dropping back in {dir} of town. Costs {n} minutes.",
        ], self.rng)

    def plan(self, hubs: list[Hub], window_end_minutes: float = 60) -> list[Hub]:
        """
        The core planning step (pure code: this is maths, not judgment).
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
            route = self._nearest_neighbour(groups[off], pos)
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
        d = self.decide(msg.t + 6 * MIN, f"Pre-flight check. Your flight plan covers {len(self.state.hubs)} delivery hubs across "
                                         f"{n} time zones, starting where midnight arrives first and following it west. "
                                         "Report to the Head Elf.", [self.report],
                        say_rule("report", f"Flight plan ready: {len(self.state.hubs)} hubs across {n} time zones. "
                                           "We start where midnight arrives first and follow it west."))
        self.act(msg.t + 6 * MIN, d, to="head")
        self.last_spoke = -1e12

    def on_window(self, msg):
        w = msg.data
        if (w["kids"] > 40e6 or w["hubs"] >= 10) and self.ready(msg.t):
            d = self.decide(msg.t, f"Midnight reaches {fmt_offset(w['offset'])}. In the next {w['minutes']:.0f} minutes the sleigh "
                                   f"visits {w['hubs']} hubs around {w['label']}, with {fmt_big(w['kids'])} kids. Tell the team.",
                            [self.announce],
                            say_rule("announce", f"Midnight reaches {fmt_offset(w['offset'])}. Next {w['minutes']:.0f} minutes: "
                                                 f"{w['hubs']} hubs around {w['label']} and {fmt_big(w['kids'])} kids."))
            self.act(msg.t, d)

    def on_alert(self, msg):
        n = self.rng.randint(2, 5)
        direction = self.rng.choice(["north", "south", "east", "west"])
        sev = msg.data.get("severity", 0.8)
        d = self.decide(msg.t + 0.7 * MIN,
                        f"The Weather Elf warns: {msg.text} "
                        f"Storm size: {'large' if sev >= 0.88 else 'medium' if sev >= 0.78 else 'small'}. Detours usually cost "
                        f"{'7-12' if sev >= 0.88 else '4-7' if sev >= 0.78 else '2-4'} minutes; you can go north, south, east or west of it. "
                        f"The schedule has a few minutes of slack in this time zone. Reroutes so far tonight added "
                        f"{self.state.weather_minutes} minutes. Decide how to handle it.",
                        [self.reroute, self.hold],
                        say_rule("reroute", self.alts.next().format(dir=direction, n=n), direction=direction, extra_minutes=n))
        if d.action == "hold_course" and sev >= 0.9:
            # safety rule: never fly straight into a storm the Weather Elf rates 90% or worse
            d = self.override(d, "reroute", {"direction": direction, "extra_minutes": n},
                              f"Safety rule: storms at {sev:.0%} get a detour. Rerouting {direction}, {n} extra minutes.",
                              "hold_course refused: severity 90% or more")
        st = self.state
        if st.oversight == "high" and sev >= 0.8 and st.storm_gates < 2:
            st.storm_gates += 1
            st.last_storm_gate_t = msg.t
            self.act(msg.t + 0.7 * MIN, d, to="weather")
            if d.action == "reroute":
                plan = f"Approve the Route Elf's plan: detour {d.args['direction']}, +{d.args['extra_minutes']} minutes"
                alt_dir = {"north": "south", "south": "north", "east": "west", "west": "east"}[d.args["direction"]]
                alt = "Fly straight through instead (no delay, a bumpy ride)"
            else:
                plan = "Approve the Route Elf's plan: fly straight through carefully"
                alt_dir = direction
                alt = f"Detour {alt_dir} instead (+{n + 3} minutes, smooth ride)"

            def storm(choice):
                if choice == 0:
                    if d.action == "reroute":
                        st.weather_minutes += int(d.args.get("extra_minutes", n))
                    return
                if d.action == "reroute":
                    self.say(msg.t + 3 * MIN, "Santa's call: straight through. Holding course, everyone hold on to your hats.",
                             to="all", decision=Decision("hold_course", {"reason": "Santa's call"}, source="human"))
                else:
                    st.weather_minutes += n + 3
                    self.say(msg.t + 3 * MIN, f"Santa's call: detouring {alt_dir} around it, {n + 3} extra minutes.",
                             to="all", decision=Decision("reroute", {"direction": alt_dir, "extra_minutes": n + 3}, source="human"))
            self.bus.publish(Message(msg.t + 1.2 * MIN, self.id, "approval.request", data={
                "situation": f"Weather: {msg.text} The Route Elf's plan: {d.message}",
                "options": [("approve", plan), ("other", alt)], "rec": 0,
                "replies": ["Approved. Good plan, Route Elf.", "Let's do it the other way this time."],
                "on_choice": storm,
                "question": f"Santa, big storm ahead. The Route Elf's plan: {d.message} Approve?"}))
            return
        if d.action == "reroute":
            self.state.weather_minutes += int(d.args.get("extra_minutes", n))
        self.act(msg.t + 0.7 * MIN, d, to="weather")


class LoaderElf(Elf):
    id = "loader"
    name = "Sleigh Loader Elf"
    role = "Packs the magic sack in delivery order and plans mid-air refills."
    concept = "Packing optimisation"
    color = "#c9a0ff"
    short = "Loader"
    services = ["Sack inventory"]
    rules = [
        "Packs presents in the order they will be delivered.",
        "Calls a refill pod when the sack drops below 12%.",
        "A full refill takes 90 seconds; a half refill takes 50.",
    ]
    why = "Agents that watch resources and act before they run out keep a system from failing halfway through a job."

    def subscribe(self):
        self.listen("mission.preflight", self.preflight)
        self.listen("stop.arrived", self.on_stop)
        self.report = self.tool("report", "Report your status to the team")
        self.refill = self.tool("call_refill_pod", "Dock a refill pod in mid-air",
                                size={"type": "string", "enum": ["full", "half"]})

    def preflight(self, msg):
        d = self.decide(msg.t + 8 * MIN, f"Pre-flight check. The sack is packed in delivery order: the first "
                                         f"{fmt_big(self.state.sack_capacity)} presents are on board, and refill pods are waiting "
                                         "along the route. Report to the Head Elf.", [self.report],
                        say_rule("report", f"Sack packed in delivery order: first {fmt_big(self.state.sack_capacity)} presents on board. "
                                           "Refill pods are waiting along the route."))
        self.act(msg.t + 8 * MIN, d, to="head")

    def on_stop(self, msg):
        s = self.state
        hub: Hub = msg.data["hub"]
        s.sack -= hub.kids / s.sack_capacity
        if s.sack < 0.12 and s.kids_done < s.total_kids * 0.97:
            left = s.total_kids - s.kids_done
            d = self.decide(msg.t + 0.4 * MIN,
                            f"The sack is {'nearly empty' if s.sack < 0.02 else f'down to {s.sack:.0%}'} over {hub.name}. "
                            f"{fmt_big(left)} presents still to deliver tonight. "
                            f"A full pod carries {fmt_big(s.sack_capacity)} presents (90 seconds to dock); a half pod is quicker (50 seconds).",
                            [self.refill],
                            say_rule("call_refill_pod", f"Sack below 12%. Refill pod #{s.reloads + 1} docked over {hub.name}: "
                                                        f"{fmt_big(s.sack_capacity)} presents loaded in 90 seconds.", size="full"))
            s.reloads += 1
            s.sack = min(1.0, s.sack + (1.0 if d.args.get("size") == "full" else 0.5))
            self.act(msg.t + 0.4 * MIN, d)


class WeatherElf(Elf):
    id = "weather"
    name = "Weather Elf"
    role = "Watches the forecast ahead of the sleigh and warns the Route Elf about storms."
    concept = "Tool use (weather API)"
    color = "#9fb8ff"
    cooldown = 85 * MIN
    short = "Weather"
    services = ["Weather service: forecast(lat, lon)"]
    rules = [
        "Checks the forecast at every stop.",
        "Warns the Route Elf about storms that could slow or shake the sleigh; ignores harmless weather.",
        "Flags only truly dangerous storms (above 90%) as severe, so the Head Elf can involve Santa.",
        "Waits 85 minutes between alerts so the channel stays calm.",
    ]
    why = ("Tool use lets an agent fetch facts it can't know on its own, like calling a weather service, "
           "instead of guessing.")

    def subscribe(self):
        self.forecaster = WeatherService(self.rng)
        self.listen("mission.preflight", self.preflight)
        self.listen("stop.arrived", self.check)
        self.report = self.tool("report", "Report your status to the team")
        self.warn = self.tool("warn_route", "Warn the Route Elf about the weather ahead")
        self.severe = self.tool("flag_severe", "Warn the Route Elf and flag the storm as severe for the Head Elf")
        self.quiet = self.tool("stay_quiet", "Weather is harmless; say nothing", silent=True)

    def preflight(self, msg):
        d = self.decide(msg.t + 10 * MIN, "Pre-flight check. Global outlook: snow across the northern half of the world, summer storms "
                                          "down south, a calm night over most oceans. Report to the Route Elf.", [self.report],
                        say_rule("report", "Global outlook: snow across the northern half, summer storms down south, "
                                           "a calm night over most oceans. I'll call out anything nasty ahead."))
        self.act(msg.t + 10 * MIN, d, to="route")

    def check(self, msg):
        hub: Hub = msg.data["hub"]
        if not self.ready(msg.t):
            return
        f = self.forecaster.forecast(hub.lat, hub.lon)
        sev = f["severity"]
        if sev < 0.6:
            return
        text = f"Heads up: {f['condition']} ahead near {hub.name}, {hub.country}. Severity {sev:.0%}."
        if sev < 0.75:
            fallback = say_rule("stay_quiet", "")
        elif sev > 0.95:
            fallback = say_rule("flag_severe", text)
        else:
            fallback = say_rule("warn_route", text)
        d = self.decide(msg.t, f"Forecast tool result for {hub.name}, {hub.country}: {f['condition']}, severity {sev:.0%} "
                               "(0% = calm, 100% = worst possible).", [self.warn, self.severe, self.quiet], fallback)
        if d.action == "stay_quiet" and sev > 0.9:
            d = self.override(d, "warn_route", {}, text, "stay_quiet refused: severity above 90%")
        elif d.action == "flag_severe" and sev < 0.85:
            # safety rule the other way: don't pull Santa in for ordinary weather
            d = Decision(**{**d.__dict__, "action": "warn_route", "source": "override",
                            "note": f"flag_severe downgraded: severity {sev:.0%} is below 85%"})
            self.brain.stats["overrides"] += 1
        if d.action == "stay_quiet":
            return
        self.act(msg.t, d, to="route", topic="weather.alert", severity=sev)
        if d.action == "flag_severe":
            self.bus.publish(Message(msg.t, self.id, "weather.severe",
                                     data={"hub": hub, "condition": f["condition"]}))


class WellnessElf(Elf):
    id = "wellness"
    name = "Reindeer Wellness Elf"
    role = "Tracks reindeer stamina, rotates the team, and keeps count of Santa's cookies."
    concept = "Monitoring and alerts"
    color = "#ff7f9e"
    short = "Wellness"
    services = ["Stamina monitor", "Cookie counter"]
    rules = [
        "Lowers reindeer stamina with every rooftop visited.",
        "Swaps in a fresh pair when the lead pair gets tired, around 30% stamina.",
        "Never lets stamina fall below 20%.",
        "Reports cookie milestones.",
    ]
    why = ("Monitoring agents watch health signals and fix things automatically, before a small problem "
           "becomes a big one.")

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
        self.off_lead = {i: -1e9 for i in range(len(self.TEAMS))}   # when each pair last left the front
        self.next_cookie_mark = 150e6
        self.cookie_note = 0
        self.asked_at = 101.0
        self.report = self.tool("report", "Report to the team")
        self.swap = self.tool("swap_reindeer", "Put a fresh pair at the front of the team",
                              pair={"type": "string", "enum": [p.lower() for p in self.TEAMS]})
        self.keep = self.tool("keep_flying", "Let the current lead pair keep going a bit longer", reason="text")

    def preflight(self, msg):
        d = self.decide(msg.t + 12 * MIN, f"Pre-flight check. All reindeer fed, checked and rested. {self.TEAMS[0]} lead the first leg. "
                                          "Report to the Head Elf.", [self.report],
                        say_rule("report", f"Reindeer fed, checked and rested. {self.TEAMS[0]} lead the first leg."))
        self.act(msg.t + 12 * MIN, d, to="head")

    def on_stop(self, msg):
        s = self.state
        hub: Hub = msg.data["hub"]
        s.stamina -= hub.homes / s.total_homes * 520 * (0.85 + 0.3 * self.rng.random())
        if s.stamina < 35 and s.stamina <= self.asked_at - 4:
            self.asked_at = s.stamina
            rest_h = {i: (msg.t - self.off_lead[i]) / 3600 for i in range(len(self.TEAMS)) if i != self.team}
            best = max(rest_h, key=rest_h.get)
            nxt = self.TEAMS[best]
            resting = [f"{self.TEAMS[i]} ({'fully rested' if h >= 3 else f'rested {h:.1f} h, still tired' if h < 1.5 else f'rested {h:.1f} h'})"
                       for i, h in sorted(rest_h.items(), key=lambda x: -x[1])]
            fallback = (say_rule("swap_reindeer", f"Lead pair at {s.stamina:.0f}% stamina. Swapping in {nxt}. Team back to 100%.",
                                 pair=nxt.lower())
                        if s.stamina < 30 else say_rule("keep_flying", "", reason="still above 30%"))
            d = self.decide(msg.t + 0.2 * MIN,
                            f"The lead pair, {self.TEAMS[self.team]}, is at {s.stamina:.0f}% stamina over {hub.name}. "
                            f"Rested pairs available: {', '.join(resting)}. Swapping brings the team back to 100%.",
                            [self.swap, self.keep], fallback)
            if d.action == "keep_flying" and s.stamina < 20:
                d = self.override(d, "swap_reindeer", {"pair": nxt.lower()},
                                  f"Stamina at {s.stamina:.0f}%: the safety rule says swap now. {nxt} take the lead.",
                                  "keep_flying refused: stamina below 20%")
            if d.action == "swap_reindeer":
                chosen = next((i for i, p in enumerate(self.TEAMS) if p.lower() == d.args.get("pair")), None)
                if chosen is None or chosen == self.team or rest_h.get(chosen, 0) < 1.0:
                    # safety rule: a pair that rested less than an hour can't take the lead
                    d = self.override(d, "swap_reindeer", {"pair": nxt.lower()},
                                      f"Lead pair at {s.stamina:.0f}%. Safety rule: only rested reindeer lead. {nxt} take the front.",
                                      "chosen pair hadn't rested an hour")
                    chosen = best
                self.off_lead[self.team] = msg.t
                self.team = chosen
                s.swaps += 1
                s.stamina = 100.0
                self.asked_at = 101.0
                self.act(msg.t + 0.2 * MIN, d)
        cookies = s.homes_done * 0.35
        if cookies >= self.next_cookie_mark and self.cookie_note < len(self.COOKIE_NOTES):
            c = fmt_big(self.next_cookie_mark)
            d = self.decide(msg.t + 0.5 * MIN, f"Cookie counter: Santa has now had {c} cookie bites tonight. Share the number with "
                                               "the team, with a light joke.", [self.report],
                            say_rule("report", self.COOKIE_NOTES[self.cookie_note].format(c=c)))
            self.act(msg.t + 0.5 * MIN, d)
            self.cookie_note += 1
            self.next_cookie_mark *= 2.2


SURPRISES = [
    ("kid_awake", "A kid in {city} is awake, reading under the covers with a torch.",
     ("wait_and_return", {"minutes": 6}, "Kid awake in {city}, reading under the covers with a torch. Plan B: circle back in {n} minutes.")),
    ("window", "Two kids in {city} keep peeking out of the window, 'just checking'.",
     ("wait_and_return", {"minutes": 7}, "Two kids in {city} are 'just checking' the window. Parking behind a cloud for {n} minutes.")),
    ("dog", "A dog on night patrol is guarding the front of a house in {city}.",
     ("leave_a_surprise", {"item": "gift-wrapped chew toy"}, "Dog on night patrol in {city}. Deployed one gift-wrapped chew toy. Delivery complete.")),
    ("chimney", "Most homes in {city} ({pct}%) have no chimney.",
     ("switch_method", {"method": "balcony"}, "No chimney in {pct}% of homes in {city}. Switching to the balcony-and-window method.")),
    ("cat", "A cat is asleep in the exact spot under the tree in a home in {city}.",
     ("quiet_approach", {}, "Cat asleep in the exact spot under the tree in {city}. Presents placed politely around the cat.")),
    ("camera", "A kid in {city} has set up a camera to catch Santa.",
     ("quiet_approach", {}, "A kid in {city} set up a camera to catch Santa. Approaching from the blind spot.")),
    ("sign", "A front door in {city} has a sign: 'Santa please use the cat flap'.",
     ("switch_method", {"method": "window"}, "Front door in {city} has a sign: 'Santa please use the cat flap'. Noted. Using the window.")),
    ("drawing", "A kid in {city} left out a drawing of the reindeer next to the cookies.",
     ("leave_a_surprise", {"item": "thank-you note"}, "Kid in {city} left out a drawing of the reindeer. Taking it back to the North Pole for the wall.")),
]


class NightWatchElf(Elf):
    id = "nightwatch"
    name = "Night Watch Elf"
    role = "Handles surprises at the doorstep: kids awake, no chimney, curious pets."
    concept = "Exception handling and fallback plans"
    color = "#7be08f"
    cooldown = 65 * MIN
    short = "Night Watch"
    rules = [
        "At each stop there's a 45% chance something unexpected happens.",
        "Always has a Plan B that fits the surprise: wait and come back, a very quiet approach, a different way in, or a small kind extra (a chew toy for a dog, a note for a kid).",
        "Never wakes anyone, never scares a pet.",
        "Waits 65 minutes between reports.",
    ]
    why = ("Real-world agents meet edge cases constantly. Good systems expect failure and have fallbacks "
           "instead of getting stuck.")

    def subscribe(self):
        self.listen("stop.arrived", self.on_stop)
        self.surprises = Rotator(SURPRISES, self.rng)
        self.wait = self.tool("wait_and_return", "Wait nearby and come back later",
                              minutes={"type": "integer", "min": 2, "max": 15})
        self.switch = self.tool("switch_method", "Deliver a different way",
                                method={"type": "string", "enum": ["chimney", "balcony", "window", "front_door", "skylight"]})
        self.quiet = self.tool("quiet_approach", "Go ahead very quietly, avoiding the problem")
        self.gift = self.tool("leave_a_surprise", "Leave a small extra to solve the problem kindly", item="text")

    def on_stop(self, msg):
        hub: Hub = msg.data["hub"]
        if not self.ready(msg.t) or self.rng.random() > 0.45:
            return
        self.state.surprises += 1
        kind, situation, (action, args, text) = self.surprises.next()
        n, pct = self.rng.randint(4, 9), self.rng.randint(55, 85)
        if "minutes" in args:
            args = {**args, "minutes": n}
        fill = dict(city=hub.name, n=n, pct=pct)
        d = self.decide(msg.t, situation.format(**fill) + f" Local time is just after midnight. Pick a Plan B.",
                        [self.wait, self.switch, self.quiet, self.gift], say_rule(action, text.format(**fill), **args))
        self.act(msg.t, d)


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
