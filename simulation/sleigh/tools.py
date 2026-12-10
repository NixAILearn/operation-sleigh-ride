"""
Tools the elves can call.

In a real AI agent system, "tools" are functions an agent can use to look
things up or take actions (a weather API, a database, a calculator).
Here they are small, seeded, pretend services so every run is repeatable.
"""

from __future__ import annotations

import random


class WeatherService:
    """Pretend weather API. December means winter up north, summer down south."""

    def __init__(self, rng: random.Random) -> None:
        self.rng = rng

    def forecast(self, lat: float, lon: float) -> dict:
        r = self.rng.random()
        if lat > 45:
            options = [("a blizzard", 0.9), ("heavy snow", 0.7), ("freezing fog", 0.6), ("strong headwinds", 0.5)]
        elif lat > 23:
            options = [("dense fog", 0.6), ("a winter storm", 0.8), ("gusty crosswinds", 0.5)]
        elif lat > -23:
            options = [("a tropical thunderstorm", 0.8), ("monsoon rain", 0.6), ("a towering storm cloud", 0.7)]
        else:
            options = [("a summer thunderstorm", 0.7), ("sea fog", 0.5), ("bushfire smoke haze", 0.6)]
        condition, base = self.rng.choice(options)
        severity = round(base * (0.4 + 0.9 * r), 2)
        return {"condition": condition, "severity": severity}


class Rotator:
    """Hands out lines from a list in a shuffled order, without repeats."""

    def __init__(self, items: list, rng: random.Random) -> None:
        self.items = list(items)
        self.rng = rng
        self.queue: list = []

    def next(self):
        if not self.queue:
            self.queue = list(self.items)
            self.rng.shuffle(self.queue)
        return self.queue.pop()


LANGUAGES = {
    "en": "English", "es": "Spanish", "pt": "Portuguese", "fr": "French",
    "de": "German", "it": "Italian", "nl": "Dutch", "sv": "Swedish",
    "no": "Norwegian", "nb": "Norwegian", "da": "Danish", "fi": "Finnish",
    "pl": "Polish", "ru": "Russian", "uk": "Ukrainian", "tr": "Turkish",
    "ar": "Arabic", "fa": "Persian", "hi": "Hindi", "bn": "Bengali",
    "ur": "Urdu", "ta": "Tamil", "zh": "Chinese", "ja": "Japanese",
    "ko": "Korean", "vi": "Vietnamese", "th": "Thai", "id": "Indonesian",
    "ms": "Malay", "tl": "Filipino", "sw": "Swahili", "am": "Amharic",
    "yo": "Yoruba", "ha": "Hausa", "el": "Greek", "he": "Hebrew",
    "cs": "Czech", "ro": "Romanian", "hu": "Hungarian", "mi": "Māori",
    "is": "Icelandic", "ga": "Irish", "af": "Afrikaans", "zu": "Zulu",
}
