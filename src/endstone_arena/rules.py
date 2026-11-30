"""Чисті правила арени: бокс, очки, виплата. Без Endstone, щоб їх можна було перевірити окремо."""

import re

NAME = re.compile(r"^[0-9A-Za-zА-Яа-яІіЇїЄєҐґ_\-]{2,24}$")
PASSABLE = {
    "air",
    "cave_air",
    "void_air",
    "water",
    "flowing_water",
    "lava",
    "flowing_lava",
    "short_grass",
    "tall_grass",
    "fern",
    "large_fern",
    "snow",
    "vine",
    "deadbush",
}


def clean_name(text: str) -> str | None:
    name = " ".join(text.strip().split())
    if not NAME.fullmatch(name):
        return None
    return name


def normalize_type(text: str) -> str:
    kind = text.strip().lower()
    if not kind:
        return ""
    if ":" not in kind:
        kind = "minecraft:" + kind
    return kind


def passable(block_id: str) -> bool:
    return normalize_type(block_id).split(":")[-1] in PASSABLE


def payout(points: int, percent: int, every: dict[str, int]) -> dict[str, int]:
    """Кожні N очок дають 1 одиницю валюти. Кроки складаються, а не замінюють один одного."""
    scored = max(0, int(points)) * max(0, int(percent)) // 100
    result: dict[str, int] = {}
    for currency, step in every.items():
        try:
            size = int(step)
        except (TypeError, ValueError):
            continue
        if size <= 0:
            continue
        amount = scored // size
        if amount > 0:
            result[str(currency)] = amount
    return result


class Box:
    def __init__(self, dimension: str, min_x: int, min_y: int, min_z: int, max_x: int, max_y: int, max_z: int) -> None:
        self.dimension = dimension
        self.min_x = min_x
        self.min_y = min_y
        self.min_z = min_z
        self.max_x = max_x
        self.max_y = max_y
        self.max_z = max_z

    def contains(self, x: float, y: float, z: float) -> bool:
        return (
            self.min_x <= x < self.max_x + 1
            and self.min_y <= y < self.max_y + 1
            and self.min_z <= z < self.max_z + 1
        )

    def overlaps(self, other: "Box") -> bool:
        if self.dimension != other.dimension:
            return False
        return not (
            self.max_x < other.min_x
            or other.max_x < self.min_x
            or self.max_y < other.min_y
            or other.max_y < self.min_y
            or self.max_z < other.min_z
            or other.max_z < self.min_z
        )

    def outside_exit(self, y: float) -> tuple[float, float, float]:
        """Точка одразу за західною стіною, на висоті спавну."""
        z = (self.min_z + self.max_z) / 2 + 0.5
        return self.min_x - 1.5, y, z
