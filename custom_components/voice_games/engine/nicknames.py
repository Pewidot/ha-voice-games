"""Nicknames handed out to the players.

Short, easy to pronounce and clearly different from each other, so speech
recognition and players can tell them apart.
"""

from __future__ import annotations

NICKNAMES: dict[str, list[str]] = {
    "de": [
        "Kiwi",
        "Rakete",
        "Pinguin",
        "Brezel",
        "Komet",
        "Waffel",
        "Otter",
        "Gurke",
        "Blitz",
        "Muffin",
        "Panda",
        "Kaktus",
        "Tornado",
        "Mango",
        "Igel",
        "Pudding",
        "Lama",
        "Zitrone",
        "Wolke",
        "Radieschen",
        "Dino",
        "Popcorn",
        "Qualle",
        "Biber",
        "Nudel",
        "Funke",
        "Kokosnuss",
        "Wombat",
    ],
    "en": [
        "Kiwi",
        "Rocket",
        "Penguin",
        "Pretzel",
        "Comet",
        "Waffle",
        "Otter",
        "Pickle",
        "Lightning",
        "Muffin",
        "Panda",
        "Cactus",
        "Tornado",
        "Mango",
        "Hedgehog",
        "Pudding",
        "Llama",
        "Lemon",
        "Cloud",
        "Radish",
        "Dino",
        "Popcorn",
        "Jellyfish",
        "Beaver",
        "Noodle",
        "Spark",
        "Coconut",
        "Wombat",
    ],
}


def nicknames_for(language: str | None) -> list[str]:
    """Nickname pool for a language code such as 'de' or 'de-DE'."""
    code = (language or "en").split("-")[0].split("_")[0].lower()
    return NICKNAMES.get(code, NICKNAMES["en"])
