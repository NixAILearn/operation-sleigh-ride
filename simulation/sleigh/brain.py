"""
Brains: what the elves think with.

The simulation decides WHEN an elf has to make a call (a storm ahead,
tired reindeer, a late letter). The brain decides WHAT to do about it:
which tool to use, with which arguments, and what to say on Elf Radio.

    RuleBrain      the original fixed rules, no AI (fast, free, default)
    LMStudioBrain  a real language model running locally in LM Studio
    MockBrain      a pretend model, for testing the AI path without one

Every AI answer is checked before it's used. If the model picks a tool that
doesn't exist, or gives bad arguments, the elf falls back to its rule and
the trace records the fallback.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path


# --------------------------------------------------------------------------
# Tools and decisions
# --------------------------------------------------------------------------
@dataclass
class Tool:
    """One action an elf can take. params: name -> spec dict."""
    name: str
    description: str
    params: dict = field(default_factory=dict)
    silent: bool = False   # True if using this tool means saying nothing

    def __post_init__(self):
        # allow the short form  name="text"  for a free-text argument
        self.params = {k: ({"type": v} if isinstance(v, str) else v) for k, v in self.params.items()}

    def signature(self) -> str:
        parts = []
        for p, spec in self.params.items():
            if "enum" in spec:
                parts.append(f"{p}: one of {', '.join(map(str, spec['enum']))}")
            elif spec.get("type") == "integer":
                parts.append(f"{p}: whole number {spec.get('min', 0)}-{spec.get('max', 100)}")
            else:
                parts.append(f"{p}: short text")
        return f"{self.name}({'; '.join(parts)})"

    def validate(self, args: dict) -> dict:
        """Return cleaned args, or raise ValueError."""
        if not isinstance(args, dict):
            raise ValueError("args must be an object")
        clean = {}
        for p, spec in self.params.items():
            if p not in args:
                raise ValueError(f"missing argument {p}")
            v = args[p]
            if "enum" in spec:
                v = str(v).strip().lower()
                if v not in [str(e).lower() for e in spec["enum"]]:
                    raise ValueError(f"{p}={v!r} is not allowed")
            elif spec.get("type") == "integer":
                v = int(round(float(v)))
                if not spec.get("min", -1e9) <= v <= spec.get("max", 1e9):
                    raise ValueError(f"{p}={v} is out of range")
            else:
                v = str(v).strip()[:80]
                if not v:
                    raise ValueError(f"{p} is empty")
            clean[p] = v
        return clean


@dataclass
class Decision:
    action: str
    args: dict = field(default_factory=dict)
    message: str = ""
    thought: str = ""
    source: str = "rule"   # rule | ai | fallback | override
    note: str = ""         # why a fallback or override happened
    ms: int = 0
    tokens: int = 0


# --------------------------------------------------------------------------
# Brains
# --------------------------------------------------------------------------
class RuleBrain:
    kind = "rules"
    model = None

    def __init__(self):
        self.stats = {"calls": 0, "tokens": 0, "seconds": 0.0, "fallbacks": 0, "overrides": 0}

    def decide(self, elf, t: float, situation: str, tools: list[Tool], fallback: Decision, check=None) -> Decision:
        return fallback

    def summary(self) -> dict:
        return {"kind": self.kind}


STYLE = (
    "You talk on Elf Radio, the team's shared channel. Messages are short (under 35 words), warm, "
    "a little playful, and concrete: mention the city or numbers when useful. No emojis, no hashtags, "
    "no quotation marks around the whole message. Speak in first person as yourself. "
    "Use only the facts in the situation: never invent places, times or numbers. "
    "Pick the action that best fits this exact situation; don't just repeat your last plan."
)


class LLMBrain(RuleBrain):
    """Shared logic for brains that ask a language model."""
    kind = "llm"

    def __init__(self, trace_path: Path | None = None, verbose: bool = True):
        super().__init__()
        self.trace = open(trace_path, "w") if trace_path else None
        self.verbose = verbose

    def prompt(self, elf, t: float, situation: str, tools: list[Tool]):
        rules = "\n".join(f"- {r}" for r in elf.rules if not r.startswith("Waits"))
        tool_lines = "\n".join(f"- {tl.signature()}: {tl.description}" for tl in tools)
        system = (
            f"You are the {elf.name}, an AI agent on Santa's Christmas Eve mission control team.\n"
            f"Your job: {elf.role}\n"
            f"Your guidelines:\n{rules}\n\n{STYLE}\n\n"
            "Each time you are called you must choose exactly ONE action from your tools, "
            "give its arguments, and write the message you send. "
            'Reply with JSON only, like: {"thought": "...", "action": "...", "args": {...}, "message": "..."}. '
            '"thought" is one or two short sentences of private reasoning. '
            'For a silent action, "message" can be empty.\n\n'
            f"Your tools:\n{tool_lines}"
        )
        memory = elf.recent_messages(t)
        mem = "\n".join(f"- {m}" for m in memory) or "- (nothing yet)"
        mine = "\n".join(f"- {h}" for h in elf.history[-4:]) or "- (none yet)"
        user = (f"Mission time: {elf.clock(t)}\n\nSituation:\n{situation}\n\nRecent Elf Radio messages:\n{mem}\n\n"
                f"Your own last decisions:\n{mine}\n\nDecide now.")
        return system, user

    def schema(self, tools: list[Tool]) -> dict:
        props = {}
        for tl in tools:
            for p, spec in tl.params.items():
                if "enum" in spec:
                    props[p] = {"type": "string", "enum": spec["enum"]}
                elif spec.get("type") == "integer":
                    props[p] = {"type": "integer", "minimum": spec.get("min", 0), "maximum": spec.get("max", 100)}
                else:
                    props[p] = {"type": "string"}
        return {
            "type": "object",
            "properties": {
                "thought": {"type": "string"},
                "action": {"type": "string", "enum": [tl.name for tl in tools]},
                "args": {"type": "object", "properties": props, "additionalProperties": False},
                "message": {"type": "string"},
            },
            "required": ["thought", "action", "args", "message"],
        }

    def ask(self, system: str, user: str, tools: list[Tool]) -> tuple[str, int]:
        raise NotImplementedError

    def decide(self, elf, t, situation, tools, fallback, check=None):
        system, user = self.prompt(elf, t, situation, tools)
        t0 = time.time()
        raw, tokens, error, retried = "", 0, "", False
        try:
            raw, tokens = self.ask(system, user, tools)
            try:
                d = self.parse(raw, tools)
                problem = check(d) if check else None
                if problem:
                    raise ValueError(problem)
            except Exception as first:
                # self-check: tell the model what was wrong and let it try once more
                retried = True
                raw2, tok2 = self.ask(system, user + f"\n\nYour previous answer was rejected: {first}. Answer again, correctly.", tools)
                raw, tokens = raw2, tokens + tok2
                d = self.parse(raw, tools)
                problem = check(d) if check else None
                if problem:
                    raise ValueError(problem)
            d.source = "ai"
            if retried:
                d.note = "fixed after one retry"
        except Exception as e:  # anything wrong -> use the rule
            error = f"{type(e).__name__}: {e}"[:160]
            d = Decision(**{**fallback.__dict__})
            d.source, d.note = "fallback", error
            self.stats["fallbacks"] += 1
        dt = time.time() - t0
        d.ms, d.tokens = int(dt * 1000), tokens
        self.stats["calls"] += 1
        self.stats["tokens"] += tokens
        self.stats["seconds"] += dt
        if self.trace:
            self.trace.write(json.dumps({
                "t": round(t), "elf": elf.id, "situation": situation, "system": system, "user": user,
                "raw": raw, "decision": d.__dict__, "error": error}, ensure_ascii=False) + "\n")
            self.trace.flush()
        if self.verbose:
            tag = {"ai": "AI", "fallback": "FALLBACK"}.get(d.source, d.source.upper())
            print(f"  [{elf.clock(t)}] {elf.name:<22} {tag:<8} {d.action}({', '.join(f'{k}={v}' for k, v in d.args.items())}) "
                  f"{dt:4.1f}s  {d.message[:70]}", flush=True)
        return d

    @staticmethod
    def parse(raw: str, tools: list[Tool]) -> Decision:
        text = re.sub(r"<think>.*?</think>", "", raw, flags=re.S).strip()
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            raise ValueError("no JSON in reply")
        obj = json.loads(m.group(0))
        by_name = {tl.name: tl for tl in tools}
        action = str(obj.get("action", "")).strip()
        if action not in by_name:
            raise ValueError(f"unknown action {action!r}")
        tool = by_name[action]
        args = tool.validate(obj.get("args") or {})
        message = re.sub(r"\s+", " ", str(obj.get("message", ""))).strip().strip('"')
        message = re.sub(r"\b(\w+)( \1\b)+", r"\1", message, flags=re.I)
        args = {k: (re.sub(r"\b(\w+)( \1\b)+", r"\1", v, flags=re.I) if isinstance(v, str) else v) for k, v in args.items()}
        if not tool.silent and not message:
            raise ValueError("empty message")
        words = message.split()
        if len(words) > 55:
            message = " ".join(words[:55]).rstrip(",;") + "..."
        return Decision(action=action, args=args, message=message, thought=str(obj.get("thought", ""))[:300])

    def summary(self) -> dict:
        s = self.stats
        return {"kind": self.kind, "model": getattr(self, "served", None) or self.model, "calls": s["calls"], "tokens": s["tokens"],
                "seconds": round(s["seconds"]), "fallbacks": s["fallbacks"], "overrides": s["overrides"]}


class LMStudioBrain(LLMBrain):
    """Talks to LM Studio's local server (OpenAI-compatible)."""
    kind = "lmstudio"

    def __init__(self, model: str | None = None, url: str = "http://localhost:1234/v1",
                 temperature: float = 0.5, think: bool = False, **kw):
        super().__init__(**kw)
        self.url = url.rstrip("/")
        self.temperature = temperature
        self.think = think
        self.structured = True
        self.served = None
        self.model = model or self.first_model()

    def _post(self, path: str, body: dict | None = None, timeout: int = 180):
        req = urllib.request.Request(self.url + path, data=json.dumps(body).encode() if body else None,
                                     headers={"Content-Type": "application/json"},
                                     method="POST" if body else "GET")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())

    def first_model(self) -> str:
        try:
            models = [m["id"] for m in self._post("/models")["data"]]
        except urllib.error.URLError as e:
            raise SystemExit(f"Can't reach LM Studio at {self.url}. Is the local server running? ({e})")
        # prefer a chat model that is already loaded (LM Studio's own model list says which)
        try:
            base = self.url.rsplit("/v1", 1)[0]
            with urllib.request.urlopen(base + "/api/v0/models", timeout=10) as r:
                info = json.loads(r.read())["data"]
            skip = ("embed", "voxtral", "whisper", "phonon", "tts")
            loaded = [m["id"] for m in info if m.get("state") == "loaded" and m.get("type") in ("llm", "vlm")
                      and not any(x in m["id"].lower() for x in skip)]
            if loaded:
                print(f"Using model: {loaded[0]}  (already loaded in LM Studio; pick another with --model)")
                return loaded[0]
        except Exception:
            pass
        skip = ("embed", "voxtral", "whisper", "phonon", "tts")
        chat = [m for m in models if not any(x in m.lower() for x in skip)]
        if not chat:
            raise SystemExit("LM Studio is running but has no chat model available.")
        preferred = [m for m in chat if any(x in m.lower() for x in ("gemma", "qwen", "llama", "mistral"))]
        pick = (preferred or chat)[0]
        print(f"Using model: {pick}  (pick another with --model; available: {', '.join(chat)})")
        return pick

    def ask(self, system, user, tools):
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": self.temperature,
            "max_tokens": 1200 if self.think else 350,
        }
        if not self.think:
            body["reasoning_effort"] = "none"
        if self.structured:
            body["response_format"] = {"type": "json_schema",
                                       "json_schema": {"name": "decision", "strict": True, "schema": self.schema(tools)}}
        try:
            r = self._post("/chat/completions", body)
        except urllib.error.HTTPError as e:
            if self.structured and e.code == 400:   # model/server without structured output
                self.structured = False
                body.pop("response_format")
                r = self._post("/chat/completions", body)
            else:
                raise
        self.served = r.get("model") or self.served
        msg = r["choices"][0]["message"]
        # some thinking models put the whole answer in the reasoning field
        text = msg.get("content") or msg.get("reasoning_content") or msg.get("reasoning") or ""
        return text, int(r.get("usage", {}).get("total_tokens", 0))


class MockBrain(LLMBrain):
    """Pretends to be a model, so the whole AI path can be tested anywhere."""
    kind = "mock"
    model = "mock-model"

    def __init__(self, rng, **kw):
        super().__init__(**kw)
        self.rng = rng

    def ask(self, system, user, tools):
        # Usually agrees with the rule, sometimes picks another tool, now and then answers badly
        r = self.rng.random()
        if r < 0.05:
            return "Sorry, I'm not sure!", 40
        tool = self.rng.choice(tools)
        args = {}
        for p, spec in tool.params.items():
            if "enum" in spec:
                args[p] = self.rng.choice(spec["enum"])
            elif spec.get("type") == "integer":
                args[p] = self.rng.randint(spec.get("min", 0), spec.get("max", 10))
            else:
                args[p] = "something sensible"
        msg = "" if tool.silent else f"(mock) {tool.name.replace('_', ' ')} it is. The team has this."
        return json.dumps({"thought": f"(mock) Picking {tool.name}.", "action": tool.name, "args": args, "message": msg}), 120
