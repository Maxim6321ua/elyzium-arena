"""Themed look for the arena buildings: apply a prepared design and undo it.

Designs are JSON files in <plugin data>/restyle/arena_<id>.json:
  {"id": 1, "cells": [[x, y, z, "minecraft:block", {states}], ...],
   "ground": [[x, z, "minecraft:block", {states}], ...]}
"ground" entries replace the top grass/dirt of that column (plants on it are removed).

/arenastyle check <id|all>   - every block name in the design exists in this game version
/arenastyle apply <id|all>   - build it (only while nobody plays that arena); what was there is saved
/arenastyle undo <id>        - put the saved blocks back
/arenastyle status
"""

import json
import math
from pathlib import Path

PLANTS = {
    "minecraft:short_grass", "minecraft:tall_grass", "minecraft:fern", "minecraft:large_fern",
    "minecraft:dandelion", "minecraft:poppy", "minecraft:sweet_berry_bush",
}
SOFT_GROUND = {
    "minecraft:grass_block", "minecraft:dirt", "minecraft:coarse_dirt", "minecraft:sand", "minecraft:podzol",
    "minecraft:gravel", "minecraft:red_sand", "minecraft:moss_block",
}
CONNECTING = ("fence", "_wall", "iron_bars", "pane")
TICKING = "elyzium_arena_style"
BATCH = 1500


def _connects(name: str) -> bool:
    short = name.split(":")[-1]
    return any(part in short for part in CONNECTING)


class Restyler:
    def __init__(self, plugin) -> None:
        self.plugin = plugin
        self.folder = Path(plugin.data_folder) / "restyle"
        self.folder.mkdir(parents=True, exist_ok=True)
        self.queue: list[tuple[str, int, object]] = []
        self.job: dict | None = None

    # ---- commands ----

    def command(self, sender, args: list[str]) -> None:
        action = args[0].lower() if args else "status"
        target = args[1] if len(args) > 1 else ""
        if action == "status":
            designs = sorted(p.stem for p in self.folder.glob("arena_*.json"))
            undos = sorted(p.stem for p in self.folder.glob("undo_*.json"))
            busy = f"зараз: {self.job['kind']} арени {self.job['id']}" if self.job else "вільно"
            sender.send_message(f"§7Дизайни: §f{', '.join(designs) or '-'}§7; відкат: §f{', '.join(undos) or '-'}§7; {busy}")
            return
        if action not in {"check", "apply", "undo"}:
            sender.send_message("§7/arenastyle status | check <id|all> | apply <id|all> | undo <id>")
            return
        ids = self._ids(target, allow_all=action != "undo")
        if not ids:
            sender.send_message("§cВкажіть номер арени (або all).")
            return
        for arena_id in ids:
            if action == "check":
                self._check(sender, arena_id)
            else:
                self.queue.append((action, arena_id, sender))
        if action != "check":
            sender.send_message(f"§aУ черзі: {action} для арен {', '.join(map(str, ids))}.")

    def _ids(self, target: str, allow_all: bool) -> list[int]:
        if target == "all" and allow_all:
            return [arena.id for arena in self.plugin.storage.all()]
        try:
            return [int(target)]
        except ValueError:
            return []

    def _design(self, arena_id: int) -> dict | None:
        path = self.folder / f"arena_{arena_id}.json"
        if not path.is_file():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def _check(self, sender, arena_id: int) -> bool:
        design = self._design(arena_id)
        if design is None:
            sender.send_message(f"§cДизайну для арени {arena_id} немає.")
            return False
        kinds = {}
        for cell in design.get("cells", []):
            kinds.setdefault((cell[3], json.dumps(cell[4] or {}, sort_keys=True)), cell[4] or {})
        for cell in design.get("ground", []):
            kinds.setdefault((cell[2], json.dumps(cell[3] or {}, sort_keys=True)), cell[3] or {})
        bad = []
        for (name, _key), states in kinds.items():
            try:
                self.plugin.server.create_block_data(name, states or None)
            except Exception as error:
                bad.append(f"{name} {states or ''} ({error})")
        if bad:
            sender.send_message(f"§cАрена {arena_id}: невідомі блоки:\n§f" + "\n".join(bad[:20]))
            self.plugin.logger.warning(f"arenastyle {arena_id}: unknown blocks: {bad}")
            return False
        sender.send_message(f"§aАрена {arena_id}: усі {len(kinds)} видів блоків відомі грі.")
        return True

    # ---- running ----

    def tick(self) -> None:
        if self.job is None:
            if not self.queue:
                return
            action, arena_id, sender = self.queue.pop(0)
            self._start(action, arena_id, sender)
            return
        self._step()

    def _say(self, sender, text: str) -> None:
        self.plugin.logger.info(text.replace("§a", "").replace("§c", "").replace("§e", "").replace("§f", "").replace("§7", ""))
        try:
            if sender is not None and getattr(sender, "is_valid", True):
                sender.send_message(text)
        except Exception:
            pass

    def _console(self, command: str) -> None:
        try:
            self.plugin.server.dispatch_command(self.plugin.server.command_sender, command)
        except Exception:
            self.plugin.logger.exception(f"command failed: {command}")

    def _start(self, action: str, arena_id: int, sender) -> None:
        arena = self.plugin.storage.by_id(arena_id)
        if arena is None:
            self._say(sender, f"§cАрени {arena_id} немає.")
            return
        if arena_id in self.plugin.session.runs:
            self._say(sender, f"§eНа арені {arena.name} зараз забіг — пропускаю. Повторіть пізніше.")
            return
        undo_path = self.folder / f"undo_{arena_id}.json"
        if action == "apply":
            design = self._design(arena_id)
            if design is None:
                self._say(sender, f"§cДизайну для арени {arena_id} немає.")
                return
            if undo_path.is_file():
                self._say(sender, f"§eАрена {arena.name} вже перероблена (є відкат). Спершу undo {arena_id}.")
                return
            cells = [(c[0], c[1], c[2], c[3], c[4] or {}) for c in design.get("cells", [])]
            ground = [(g[0], g[1], g[2], g[3] or {}) for g in design.get("ground", [])]
            # blocks that connect to neighbours (fences, walls, bars) go last, with physics on
            cells.sort(key=lambda c: _connects(c[3]))
            items = {"cells": cells, "ground": ground}
        else:
            if not undo_path.is_file():
                self._say(sender, f"§cДля арени {arena_id} відкату немає.")
                return
            saved = json.loads(undo_path.read_text(encoding="utf-8"))
            cells = [(c[0], c[1], c[2], c[3], c[4] or {}) for c in reversed(saved)]
            cells.sort(key=lambda c: _connects(c[3]))
            items = {"cells": cells, "ground": []}
        cx = (arena.min_x + arena.max_x) // 2
        cz = (arena.min_z + arena.max_z) // 2
        self._console(f"tickingarea add circle {cx} {arena.min_y} {cz} 2 {TICKING} true")
        self.job = {
            "kind": action, "id": arena_id, "name": arena.name, "dimension": arena.dimension,
            "cells": items["cells"], "ground": items["ground"], "index": 0, "gindex": 0,
            "undo": [], "seen": set(), "errors": 0, "sender": sender, "waits": 0,
            "probe": [(arena.min_x - 6, arena.min_z - 6), (arena.max_x + 6, arena.max_z + 6),
                      (arena.min_x - 6, arena.max_z + 6), (arena.max_x + 6, arena.min_z - 6)],
        }
        self._say(sender, f"§a{'Будую' if action == 'apply' else 'Відкочую'} арену {arena.name}: {len(items['cells']) + len(items['ground'])} блоків…")

    def _loaded(self, dimension) -> bool:
        try:
            chunks = {(c.x, c.z) for c in dimension.loaded_chunks}
        except Exception:
            return True
        return all(((x >> 4), (z >> 4)) in chunks for x, z in self.job["probe"])

    def _record(self, block) -> None:
        key = (block.x, block.y, block.z)
        if key in self.job["seen"]:
            return
        self.job["seen"].add(key)
        try:
            data = block.data
            self.job["undo"].append([block.x, block.y, block.z, data.type, dict(data.block_states)])
        except Exception:
            self.job["undo"].append([block.x, block.y, block.z, block.type, {}])

    def _set(self, block, name: str, states: dict) -> None:
        physics = _connects(name)
        if states:
            block.set_data(self.plugin.server.create_block_data(name, states), physics)
        else:
            block.set_type(name, physics)

    def _step(self) -> None:
        job = self.job
        try:
            dimension = self.plugin.server.level.get_dimension(job["dimension"])
        except Exception:
            return
        if not self._loaded(dimension):
            job["waits"] += 1
            if job["waits"] > 600:
                self._finish("§cМісцевість арени не завантажилась, зупинено.")
            return
        recording = job["kind"] == "apply"
        budget = BATCH
        while budget > 0 and job["index"] < len(job["cells"]):
            x, y, z, name, states = job["cells"][job["index"]]
            job["index"] += 1
            budget -= 1
            try:
                block = dimension.get_block_at(x, y, z)
                if recording:
                    self._record(block)
                self._set(block, name, states)
            except Exception:
                job["errors"] += 1
        while budget > 0 and job["index"] >= len(job["cells"]) and job["gindex"] < len(job["ground"]):
            x, z, name, states = job["ground"][job["gindex"]]
            job["gindex"] += 1
            budget -= 1
            try:
                self._ground(dimension, x, z, name, states, recording)
            except Exception:
                job["errors"] += 1
        if job["index"] >= len(job["cells"]) and job["gindex"] >= len(job["ground"]):
            self._finish()

    def _ground(self, dimension, x: int, z: int, name: str, states: dict, recording: bool) -> None:
        arena = self.plugin.storage.by_id(self.job["id"])
        for y in range(arena.min_y + 4, arena.min_y - 7, -1):
            block = dimension.get_block_at(x, y, z)
            kind = block.type
            if kind in ("minecraft:air", "minecraft:cave_air"):
                continue
            if kind in PLANTS:
                if recording:
                    self._record(block)
                block.set_type("minecraft:air", False)
                continue
            if kind in SOFT_GROUND:
                if recording:
                    self._record(block)
                self._set(block, name, states)
            return

    def _finish(self, text: str | None = None) -> None:
        job = self.job
        self.job = None
        self._console(f"tickingarea remove {TICKING}")
        undo_path = self.folder / f"undo_{job['id']}.json"
        if job["kind"] == "apply":
            undo_path.write_text(json.dumps(job["undo"], ensure_ascii=False), encoding="utf-8")
        elif text is None:
            undo_path.rename(undo_path.with_name(f"undone_{job['id']}.json"))
        tail = f" Помилок: {job['errors']}." if job["errors"] else ""
        self._say(job["sender"], text or f"§aАрена {job['name']}: {'готово' if job['kind'] == 'apply' else 'повернуто як було'}.{tail}")
