"""
The message bus: how the elves talk to each other.

This is the same pattern real multi-agent systems use. Agents never call
each other directly. They publish messages on a shared bus, and any agent
that has subscribed to that topic gets a chance to react. Every message is
also written to a log, which becomes "Elf Radio" on the website.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable


@dataclass
class Message:
    t: float                 # simulation time in seconds (0 = launch)
    sender: str              # elf id, or "world" for things that just happen
    topic: str               # e.g. "weather.alert", "stop.arrived"
    text: str = ""           # what the elf says on Elf Radio ("" = silent)
    to: str = "all"          # who it is addressed to, for the radio display
    data: dict = field(default_factory=dict)


class MessageBus:
    def __init__(self) -> None:
        self.subscribers: dict[str, list[Callable[[Message], None]]] = {}
        self.log: list[Message] = []

    def subscribe(self, topic: str, handler: Callable[[Message], None]) -> None:
        self.subscribers.setdefault(topic, []).append(handler)

    def publish(self, msg: Message) -> None:
        if msg.text:
            self.log.append(msg)
        # exact topic subscribers, then wildcard ("weather.*") subscribers
        handlers = list(self.subscribers.get(msg.topic, []))
        prefix = msg.topic.split(".")[0] + ".*"
        handlers += self.subscribers.get(prefix, [])
        handlers += self.subscribers.get("*", [])
        for handler in handlers:
            handler(msg)
