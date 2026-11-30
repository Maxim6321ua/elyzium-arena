import sqlite3
from dataclasses import dataclass
from pathlib import Path

from .rules import Box

SCHEMA = """
CREATE TABLE IF NOT EXISTS arenas (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    name_lower  TEXT NOT NULL UNIQUE,
    dimension   TEXT NOT NULL,
    min_x       INTEGER NOT NULL,
    min_y       INTEGER NOT NULL,
    min_z       INTEGER NOT NULL,
    max_x       INTEGER NOT NULL,
    max_y       INTEGER NOT NULL,
    max_z       INTEGER NOT NULL,
    spawn_x     REAL NOT NULL,
    spawn_y     REAL NOT NULL,
    spawn_z     REAL NOT NULL,
    exit_x      REAL NOT NULL,
    exit_y      REAL NOT NULL,
    exit_z      REAL NOT NULL
);
-- Per-player progress for the spawn leaderboard (16.11.2026): best wave cleared and full wins.
CREATE TABLE IF NOT EXISTS player_stats (
    xuid        TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    best_wave   INTEGER NOT NULL DEFAULT 0,
    wins        INTEGER NOT NULL DEFAULT 0,
    updated_at  INTEGER NOT NULL DEFAULT 0
);
"""


@dataclass
class Arena:
    id: int
    name: str
    dimension: str
    min_x: int
    min_y: int
    min_z: int
    max_x: int
    max_y: int
    max_z: int
    spawn_x: float
    spawn_y: float
    spawn_z: float
    exit_x: float
    exit_y: float
    exit_z: float

    def box(self) -> Box:
        return Box(self.dimension, self.min_x, self.min_y, self.min_z, self.max_x, self.max_y, self.max_z)

    def contains(self, x: float, y: float, z: float) -> bool:
        return self.box().contains(x, y, z)


class Storage:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(SCHEMA)
        self._db.commit()

    def close(self) -> None:
        self._db.close()

    def all(self) -> list[Arena]:
        rows = self._db.execute("SELECT * FROM arenas ORDER BY name_lower").fetchall()
        return [self._row(row) for row in rows]

    def by_name(self, name: str) -> Arena | None:
        row = self._db.execute(
            "SELECT * FROM arenas WHERE name_lower = ?",
            (name.casefold(),),
        ).fetchone()
        return self._row(row) if row is not None else None

    def by_id(self, arena_id: int) -> Arena | None:
        row = self._db.execute("SELECT * FROM arenas WHERE id = ?", (arena_id,)).fetchone()
        return self._row(row) if row is not None else None

    def overlaps(self, box: Box, ignore_id: int | None = None) -> Arena | None:
        for arena in self.all():
            if ignore_id is not None and arena.id == ignore_id:
                continue
            if arena.box().overlaps(box):
                return arena
        return None

    def create(self, name: str, box: Box, spawn: tuple[float, float, float], exit_: tuple[float, float, float]) -> Arena:
        cursor = self._db.execute(
            "INSERT INTO arenas(name, name_lower, dimension, min_x, min_y, min_z, max_x, max_y, max_z, "
            "spawn_x, spawn_y, spawn_z, exit_x, exit_y, exit_z) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                name,
                name.casefold(),
                box.dimension,
                box.min_x,
                box.min_y,
                box.min_z,
                box.max_x,
                box.max_y,
                box.max_z,
                spawn[0],
                spawn[1],
                spawn[2],
                exit_[0],
                exit_[1],
                exit_[2],
            ),
        )
        self._db.commit()
        arena = self.by_id(int(cursor.lastrowid))
        if arena is None:
            raise RuntimeError("арену не записано")
        return arena

    def set_exit(self, arena_id: int, exit_: tuple[float, float, float]) -> None:
        self._db.execute(
            "UPDATE arenas SET exit_x = ?, exit_y = ?, exit_z = ? WHERE id = ?",
            (exit_[0], exit_[1], exit_[2], arena_id),
        )
        self._db.commit()

    def delete(self, arena_id: int) -> None:
        self._db.execute("DELETE FROM arenas WHERE id = ?", (arena_id,))
        self._db.commit()

    # ---- player stats (leaderboard) ----

    def record_wave(self, xuid: str, name: str, wave: int) -> None:
        """`wave` = how many waves this player has cleared in the run; only a new best is kept."""
        self._db.execute(
            "INSERT INTO player_stats(xuid, name, best_wave, wins, updated_at) VALUES (?, ?, ?, 0, strftime('%s','now'))"
            " ON CONFLICT(xuid) DO UPDATE SET name = excluded.name,"
            " best_wave = MAX(best_wave, excluded.best_wave),"
            " updated_at = CASE WHEN excluded.best_wave > best_wave THEN excluded.updated_at ELSE updated_at END",
            (xuid, name, int(wave)),
        )
        self._db.commit()

    def record_win(self, xuid: str, name: str) -> None:
        self._db.execute(
            "INSERT INTO player_stats(xuid, name, best_wave, wins, updated_at) VALUES (?, ?, 0, 1, strftime('%s','now'))"
            " ON CONFLICT(xuid) DO UPDATE SET name = excluded.name, wins = wins + 1",
            (xuid, name),
        )
        self._db.commit()

    def top_players(self, limit: int = 10) -> list[tuple[str, int, int]]:
        """[(name, best_wave, wins)], best wave first, then more wins, then who got there first."""
        rows = self._db.execute(
            "SELECT name, best_wave, wins FROM player_stats WHERE best_wave > 0"
            " ORDER BY best_wave DESC, wins DESC, updated_at ASC LIMIT ?",
            (int(limit),),
        ).fetchall()
        return [(str(r["name"]), int(r["best_wave"]), int(r["wins"])) for r in rows]

    def _row(self, row: sqlite3.Row) -> Arena:
        return Arena(
            int(row["id"]),
            str(row["name"]),
            str(row["dimension"]),
            int(row["min_x"]),
            int(row["min_y"]),
            int(row["min_z"]),
            int(row["max_x"]),
            int(row["max_y"]),
            int(row["max_z"]),
            float(row["spawn_x"]),
            float(row["spawn_y"]),
            float(row["spawn_z"]),
            float(row["exit_x"]),
            float(row["exit_y"]),
            float(row["exit_z"]),
        )
