import json
import math
import random
import time
from dataclasses import dataclass, field
from pathlib import Path

from endstone import Player
from endstone.level import Location

from .bosses import BOSS_KINDS, BossBrain
from .db import Arena, Storage
from .i18n import T, ref, tip, lang_of
from .rules import normalize_type, passable, payout


def pid(player: Player) -> str:
    return player.xuid or str(player.unique_id)


def block_name(block) -> str:
    kind = block.type
    raw = getattr(kind, "id", None)
    return normalize_type(str(raw or kind))


@dataclass
class Fighter:
    xuid: str
    name: str
    points: int = 0      # spent on upgrades during the run
    reward: int = 0      # paid out as currency at the end; upgrades never take from it
    alive: bool = True
    settled: bool = False
    effects: set[str] = field(default_factory=set)
    levels: dict[str, int] = field(default_factory=dict)
    timed_buys: dict[str, int] = field(default_factory=dict)
    timed_until: dict[str, float] = field(default_factory=dict)
    refresh_at: dict[str, float] = field(default_factory=dict)


ROMAN = ["", "I", "II", "III", "IV", "V", "VI"]


def roman(level: int) -> str:
    return ROMAN[level] if 0 <= level < len(ROMAN) else str(level)


@dataclass
class Run:
    arena_id: int
    state: str
    deadline: float
    wave: int = 0
    fighters: dict[str, Fighter] = field(default_factory=dict)
    queue: list[tuple[str, int]] = field(default_factory=list)
    stall: int = 0
    closing: bool = False


class Session:
    def __init__(self, plugin, storage: Storage, settings: dict) -> None:
        self.plugin = plugin
        self.storage = storage
        self.max_players = settings["max_players"]
        self.countdown_seconds = settings["countdown_seconds"]
        self.shop_seconds = settings["shop_seconds"]
        self.max_alive = settings["max_alive"]
        self.spawn_per_tick = settings["spawn_per_tick"]
        self.spawn_budget = settings["spawn_budget"]
        self.death_percent = settings["death_percent"]
        self.rates = settings["rates"]
        self.points = settings["points"]
        self.shop = settings["shop"]
        self.waves = settings["waves"]
        self.themes: dict[str, dict] = settings.get("themes", {})
        self._provoke_tick = 0
        self._poke_queue: dict[int, object] = {}
        self._poked_at: dict[int, float] = {}
        self.runs: dict[int, Run] = {}
        self.members: dict[str, int] = {}
        self.pending_exit: dict[str, Arena] = {}
        self._pulled: dict[str, float] = {}
        # Effects are infinite while the run lasts. If a player quits or the server
        # stops before they are cleared, the next join clears them (see on_join).
        self._marks_path = Path(plugin.data_folder) / "active_effects.json"
        self._marks: dict[str, list[str]] = self._load_marks()
        self.brain = BossBrain(self)

    def status(self, arena: Arena) -> str:
        return self.status_button(arena)

    def status_button(self, arena: Arena):
        """Arena list button: name, state, players (out of max) and how many waves the arena has."""
        waves = len(self.waves)
        run = self.runs.get(arena.id)
        if run is None:
            return T("ely.arena.btn.free", arena.name, 0, self.max_players, waves)
        alive = sum(1 for fighter in run.fighters.values() if fighter.alive)
        if run.state == "countdown":
            left = max(0, int(run.deadline - time.monotonic()))
            return T("ely.arena.btn.countdown", arena.name, alive, self.max_players, waves, left)
        if run.state == "shop":
            return T("ely.arena.btn.shop", arena.name, alive, self.max_players, waves)
        return T("ely.arena.btn.wave", arena.name, alive, self.max_players, waves, run.wave + 1)

    def fighter_of(self, player: Player) -> tuple[Run | None, Fighter | None]:
        arena_id = self.members.get(pid(player))
        if arena_id is None:
            return None, None
        run = self.runs.get(arena_id)
        if run is None:
            return None, None
        return run, run.fighters.get(pid(player))

    def in_shop(self, player: Player) -> bool:
        run, fighter = self.fighter_of(player)
        return run is not None and fighter is not None and fighter.alive and run.state == "shop"

    def join(self, player: Player, arena_id: int) -> None:
        if not self.waves:
            self.say(player, T("ely.arena.no_waves"))
            return
        if pid(player) in self.members:
            self.say(player, T("ely.arena.already"))
            return
        arena = self.storage.by_id(arena_id)
        if arena is None:
            self.say(player, T("ely.arena.unknown"))
            return
        run = self.runs.get(arena.id)
        if run is not None and run.state != "countdown":
            free = [item.name for item in self.storage.all() if self._joinable(item)]
            self.say(player, T("ely.arena.busy_free", "§7, §f".join(free)) if free else T("ely.arena.busy_none"))
            return
        alive = 0 if run is None else sum(1 for fighter in run.fighters.values() if fighter.alive)
        if alive >= self.max_players:
            self.say(player, T("ely.arena.full"))
            return
        if run is None:
            run = Run(
                arena_id=arena.id,
                state="countdown",
                deadline=time.monotonic() + self.countdown_seconds,
            )
            self.runs[arena.id] = run
        fighter = Fighter(pid(player), player.name)
        run.fighters[fighter.xuid] = fighter
        self.members[fighter.xuid] = arena.id
        self._teleport(player, arena.dimension, arena.spawn_x, arena.spawn_y, arena.spawn_z)
        left = max(0, int(run.deadline - time.monotonic()))
        self.say(player, T("ely.arena.joined", arena.name, left))
        self._announce(run, T("ely.arena.players", alive + 1, self.max_players), skip=fighter.xuid)

    def leave(self, player: Player, teleport: bool = True) -> bool:
        run, fighter = self.fighter_of(player)
        if run is None or fighter is None or run.closing:
            return False
        arena = self.storage.by_id(run.arena_id)
        self._pay(player, fighter, self.death_percent)
        self._clear_effects(player, fighter)
        self.members.pop(fighter.xuid, None)
        run.fighters.pop(fighter.xuid, None)
        self.pending_exit.pop(fighter.xuid, None)
        if teleport and arena is not None:
            self._send_out(player, arena, combat=True)
        if not any(item.alive for item in run.fighters.values()):
            self._finish(run, victory=False)
        return True

    def buy(self, player: Player, offer_id: str) -> None:
        from . import ui

        run, fighter = self.fighter_of(player)
        if run is None or fighter is None or not fighter.alive or run.state != "shop":
            self.say(player, T("ely.arena.shop.closed"))
            return
        offer = next((item for item in self.shop if item["id"] == offer_id), None)
        if offer is None:
            return
        if offer["kind"] == "heal":
            if fighter.points < offer["cost"]:
                self.say(player, T("ely.arena.shop.no_points"))
                ui.open_shop(self.plugin, player)
                return
            fighter.points -= offer["cost"]
            try:
                player.health = player.max_health
            except Exception:
                self.plugin.logger.exception("Не вдалося вилікувати гравця на арені")
            self.say(player, T("ely.arena.shop.healed", ref("ely.arena.offer." + offer["id"]), fighter.points))
            ui.open_shop(self.plugin, player)
            return
        if offer["kind"] == "timed":
            now = time.monotonic()
            left = max(0.0, fighter.timed_until.get(offer["id"], 0.0) - now)
            cap = int(offer["max_seconds"])
            if left >= cap - 1:
                self.say(player, T("ely.arena.shop.timed_max", ref("ely.arena.offer." + offer["id"]), int(left)))
                ui.open_shop(self.plugin, player)
                return
            cost = self.timed_cost(offer, fighter)
            if fighter.points < cost:
                self.say(player, T("ely.arena.shop.no_points"))
                ui.open_shop(self.plugin, player)
                return
            fighter.points -= cost
            fighter.timed_buys[offer["id"]] = fighter.timed_buys.get(offer["id"], 0) + 1
            if offer.get("cleanse"):
                self._cleanse(player)
            # Each purchase adds `seconds` to what is left, never above `max_seconds`.
            total = int(min(left + offer["seconds"], cap) + 0.5)
            fighter.timed_until[offer["id"]] = now + total
            for other in self.shop:
                if other["kind"] == "effect" and int(other.get("refresh", 0)) > 0 and str(other["effect"]) == str(offer["effect"]):
                    fighter.refresh_at[other["id"]] = now + total
            effect = str(offer["effect"])
            name = player.name.replace('"', "")
            console = self.plugin.server.command_sender
            try:
                self.plugin.server.dispatch_command(console, f'effect "{name}" clear {effect}')
                self.plugin.server.dispatch_command(
                    console, f'effect "{name}" {effect} {total} {offer["amplifier"]} true'
                )
            except Exception:
                self.plugin.logger.exception("Не вдалося дати ефект арени")
            fighter.effects.add(effect)
            self._mark(fighter.xuid, fighter.effects)
            self.say(player, T("ely.arena.shop.timed_bought", ref("ely.arena.offer." + offer["id"]), total, cap,
                                 fighter.points, self.timed_cost(offer, fighter)))
            ui.open_shop(self.plugin, player)
            return
        level = fighter.levels.get(offer["id"], 0)
        cost = self.next_cost(offer, level)
        if cost is None:
            self.say(player, T("ely.arena.shop.level_max", ref("ely.arena.offer." + offer["id"])))
            ui.open_shop(self.plugin, player)
            return
        if fighter.points < cost:
            self.say(player, T("ely.arena.shop.no_points"))
            ui.open_shop(self.plugin, player)
            return
        fighter.points -= cost
        level += 1
        fighter.levels[offer["id"]] = level
        if offer["kind"] == "reward":
            self.say(player, T("ely.arena.shop.loot_bought", ref("ely.arena.offer." + offer["id"]), roman(level),
                                 f"{self.reward_bonus(fighter)}%", fighter.points))
            ui.open_shop(self.plugin, player)
            return
        if offer.get("cleanse"):
            self._cleanse(player)
        self._apply_effect(player, fighter, offer, level)
        self.say(player, T("ely.arena.shop.level_bought", ref("ely.arena.offer." + offer["id"]), roman(level), fighter.points))
        ui.open_shop(self.plugin, player)

    def reward_bonus(self, fighter: Fighter) -> int:
        """Extra reward per kill, %, from the bought «Щедра здобич» level."""
        best = 0
        for offer in self.shop:
            if offer["kind"] == "reward":
                level = fighter.levels.get(offer["id"], 0)
                if level > 0:
                    best = max(best, int(offer["bonus"][min(level, len(offer["bonus"])) - 1]))
        return best

    def convert(self, player: Player) -> None:
        """Moves every unspent upgrade point into the reward, 1:1."""
        from . import ui

        run, fighter = self.fighter_of(player)
        if run is None or fighter is None or not fighter.alive or run.state != "shop":
            self.say(player, T("ely.arena.convert.closed"))
            return
        if fighter.points <= 0:
            self.say(player, T("ely.arena.convert.empty"))
            ui.open_shop(self.plugin, player)
            return
        moved = fighter.points
        fighter.points = 0
        fighter.reward += moved
        self.say(player, T("ely.arena.convert.done", moved, fighter.reward))
        ui.open_shop(self.plugin, player)

    def reward_text(self, reward: int, percent: int = 100, lang: str = "uk") -> str:
        """What the reward would pay right now, e.g. '12 заліза, 2 золота'."""
        amounts = payout(reward, percent, self.rates)
        if not amounts:
            return ref("ely.arena.nothing_yet")
        eco = self._economy()
        names = {"iron": "заліза", "gold": "золота", "diamond": "алмазів"} if lang == "uk" else {"iron": "iron", "gold": "gold", "diamond": "diamonds"}
        parts = []
        for currency, amount in amounts.items():
            try:
                parts.append(eco.fmt(currency, amount, lang) if eco is not None else f"§f{amount} {names.get(currency, currency)}")
            except Exception:
                parts.append(f"§f{amount} {names.get(currency, currency)}")
        return "§7, ".join(parts)

    def timed_cost(self, offer: dict, fighter: Fighter) -> int:
        return int(offer["cost"]) + int(offer.get("cost_step", 0)) * fighter.timed_buys.get(offer["id"], 0)

    def next_cost(self, offer: dict, level: int) -> int | None:
        costs = offer.get("levels") or [offer["cost"]]
        if level >= len(costs):
            return None
        return int(costs[level])

    def on_join(self, player: Player) -> None:
        key = pid(player)
        effects = self._marks.get(key)
        if not effects or key in self.members:
            return

        def clear() -> None:
            name = player.name.replace('"', "")
            console = self.plugin.server.command_sender
            for effect in effects:
                try:
                    self.plugin.server.dispatch_command(console, f'effect "{name}" clear {effect}')
                except Exception:
                    self.plugin.logger.exception("Не вдалося зняти залишковий ефект арени")
            self._unmark(key)

        self.plugin.server.scheduler.run_task(self.plugin, clear, delay=40)

    def _apply_effect(self, player: Player, fighter: Fighter, offer: dict, level: int) -> None:
        effect = str(offer["effect"])
        name = player.name.replace('"', "")
        console = self.plugin.server.command_sender
        duration = "infinite"
        refresh = int(offer.get("refresh", 0))
        if refresh > 0:
            # Infinite regeneration heals EVERY TICK in Bedrock (tested 09.11.2026 on a pig: 2 -> 10 HP in
            # 0.5 s; that was the arena immortality). Such effects get `refresh` seconds and are given
            # again every refresh/2 seconds by _refresh_effects, so they last the run but heal normally.
            now = time.monotonic()
            burst = self._burst_end(fighter, effect)
            if burst > now:
                # A bought burst of the same effect (Регенерація II) is running: come back when it ends.
                fighter.refresh_at[offer["id"]] = burst
                fighter.effects.add(effect)
                self._mark(fighter.xuid, fighter.effects)
                return
            duration = str(refresh)
            fighter.refresh_at[offer["id"]] = now + refresh / 2
        try:
            # Clear first: /effect does not lower or refresh a stronger running effect.
            self.plugin.server.dispatch_command(console, f'effect "{name}" clear {effect}')
            self.plugin.server.dispatch_command(console, f'effect "{name}" {effect} {duration} {level - 1} true')
        except Exception:
            self.plugin.logger.exception("Не вдалося дати ефект арени")
            return
        fighter.effects.add(effect)
        self._mark(fighter.xuid, fighter.effects)

    def _burst_end(self, fighter: Fighter, effect: str) -> float:
        end = 0.0
        for offer in self.shop:
            if offer["kind"] == "timed" and str(offer["effect"]) == effect:
                end = max(end, fighter.timed_until.get(offer["id"], 0.0))
        return end

    def _refresh_effects(self, run: Run) -> None:
        """Gives finite run-long effects (offers with `refresh`) again before they run out."""
        offers = {o["id"]: o for o in self.shop if o["kind"] == "effect" and int(o.get("refresh", 0)) > 0}
        if not offers:
            return
        now = time.monotonic()
        for fighter in run.fighters.values():
            if not fighter.alive:
                continue
            due = [
                (offers[offer_id], level)
                for offer_id, level in fighter.levels.items()
                if offer_id in offers and level > 0 and now >= fighter.refresh_at.get(offer_id, 0.0)
            ]
            if not due:
                continue
            player = self._online(fighter.xuid)
            if player is None:
                continue
            for offer, level in due:
                self._apply_effect(player, fighter, offer, level)

    def _reapply_levels(self, run: Run) -> None:
        """Re-give bought levels at each wave: restores effects lost to milk and refills absorption."""
        offers = {offer["id"]: offer for offer in self.shop if offer["kind"] == "effect"}
        for fighter in run.fighters.values():
            if not fighter.alive or not fighter.levels:
                continue
            player = self._online(fighter.xuid)
            if player is None:
                continue
            for offer_id, level in fighter.levels.items():
                offer = offers.get(offer_id)
                if offer is not None and level > 0:
                    self._apply_effect(player, fighter, offer, level)

    def _load_marks(self) -> dict[str, list[str]]:
        try:
            data = json.loads(self._marks_path.read_text(encoding="utf-8"))
            return {str(k): [str(e) for e in v] for k, v in dict(data).items()}
        except FileNotFoundError:
            return {}
        except Exception:
            self.plugin.logger.exception("Не вдалося прочитати active_effects.json")
            return {}

    def _save_marks(self) -> None:
        try:
            self._marks_path.parent.mkdir(parents=True, exist_ok=True)
            self._marks_path.write_text(json.dumps(self._marks, ensure_ascii=False), encoding="utf-8")
        except Exception:
            self.plugin.logger.exception("Не вдалося записати active_effects.json")

    def _mark(self, key: str, effects) -> None:
        self._marks[key] = sorted(set(self._marks.get(key, [])) | set(effects))
        self._save_marks()

    def _unmark(self, key: str) -> None:
        if self._marks.pop(key, None) is not None:
            self._save_marks()

    def tick(self) -> None:
        self._provoke_tick += 1
        self._flush_pokes()
        budget = self.spawn_budget
        for run in list(self.runs.values()):
            if run.closing:
                continue
            arena = self.storage.by_id(run.arena_id)
            if arena is None:
                self._finish(run, victory=False)
                continue
            now = time.monotonic()
            if run.state == "countdown" and now >= run.deadline:
                self._start_wave(run, arena)
            elif run.state == "shop" and now >= run.deadline:
                self._start_wave(run, arena)
            if run.closing:
                continue
            self._refresh_effects(run)
            if run.state != "wave":
                self._keep_inside(run, arena)
                self._tips(run)
                continue
            theme = self.themes.get(arena.name.strip().lower())
            themed_mob = theme["mob"] if theme else None
            themed_cap = int(theme["max_alive"]) if theme else 0
            living, themed = self._living(arena, themed_mob)
            spawned = 0
            while (
                run.queue
                and living < self.max_alive
                and spawned < self.spawn_per_tick
                and budget > 0
            ):
                skip = themed_mob if themed_cap and themed >= themed_cap else None
                kind = self._spawn_next(run, arena, skip)
                if kind is None:
                    break
                if kind == themed_mob:
                    themed += 1
                living += 1
                spawned += 1
                budget -= 1
            if not run.queue and self._living(arena)[0] == 0:
                self._wave_cleared(run, arena)
                continue
            try:
                self.brain.tick(run, arena)
            except Exception:
                self.plugin.logger.exception("Боси арени: помилка")
            self._provoke(run, arena)
            self._contain(arena)
            self._keep_inside(run, arena)
            self._tips(run)

    def on_mob_death(self, event) -> None:
        actor = event.actor
        if isinstance(actor, Player):
            return
        arena = next((item for item in self.storage.all() if self._has_tag(actor, self._tag(item.id))), None)
        if arena is None:
            return
        run = self.runs.get(arena.id)
        if run is None or run.closing or run.state != "wave":
            return
        killer = self._killer(event)
        if killer is None:
            return
        fighter = run.fighters.get(pid(killer))
        if fighter is None or not fighter.alive:
            return
        gained = self._points_for(actor)
        bonus = self.reward_bonus(fighter)
        reward = gained + gained * bonus // 100
        fighter.points += gained
        fighter.reward += reward
        if reward != gained:
            self.say(killer, T("ely.arena.kill_bonus", gained, reward, fighter.points, fighter.reward))
        else:
            self.say(killer, T("ely.arena.kill", gained, fighter.points, fighter.reward))

    def on_player_death(self, player: Player) -> None:
        run, fighter = self.fighter_of(player)
        if run is None or fighter is None or not fighter.alive or run.closing:
            return
        fighter.alive = False
        arena = self.storage.by_id(run.arena_id)
        self._pay(player, fighter, self.death_percent)
        self._clear_effects(player, fighter)
        self.members.pop(fighter.xuid, None)
        if arena is not None:
            self.pending_exit[fighter.xuid] = arena
        if not any(item.alive for item in run.fighters.values()):
            self._finish(run, victory=False)

    def on_respawn(self, player: Player) -> None:
        arena = self.pending_exit.pop(pid(player), None)
        if arena is None:
            return

        def go() -> None:
            self._send_out(player, arena, combat=False)

        self.plugin.server.scheduler.run_task(self.plugin, go, delay=5)

    def run_protects(self, dimension: str, x: int, y: int, z: int) -> bool:
        for run in self.runs.values():
            if run.closing:
                continue
            arena = self.storage.by_id(run.arena_id)
            if arena is not None and arena.dimension == dimension and arena.contains(x, y, z):
                return True
        return False

    def protects_blocks(self, dimension: str, x: float, y: float, z: float) -> bool:
        for arena in self.storage.all():
            if arena.dimension == dimension and arena.contains(x, y, z):
                return True
        return False

    def sweep(self, arena: Arena) -> None:
        self._sweep(arena)

    def shutdown(self) -> None:
        for run in list(self.runs.values()):
            self._finish(run, victory=False)

    def _joinable(self, arena: Arena) -> bool:
        run = self.runs.get(arena.id)
        if run is None:
            return True
        if run.state != "countdown":
            return False
        alive = sum(1 for fighter in run.fighters.values() if fighter.alive)
        return alive < self.max_players

    def _start_wave(self, run: Run, arena: Arena) -> None:
        if run.wave >= len(self.waves):
            self._finish(run, victory=True)
            return
        spec = self.waves[run.wave]
        run.state = "wave"
        run.stall = 0
        run.queue = []
        for mob in spec["mobs"]:
            run.queue.extend([(mob["type"], mob["health"])] * mob["count"])
        self._apply_theme(run, arena)
        random.shuffle(run.queue)
        self._reapply_levels(run)
        self._announce(run, T("ely.arena.wave_start", ref(f"ely.arena.wave.{run.wave + 1}"), len(run.queue)))

    def _apply_theme(self, run: Run, arena: Arena) -> None:
        """The hall's own mob takes `share` of every wave; health stays the wave's."""
        theme = self.themes.get(arena.name.strip().lower())
        if not theme or not run.queue:
            return
        kind, share = theme["mob"], theme["share"]
        # The boss stays itself: a phantom or wolf with the boss's 200 health would be silly.
        candidates = [i for i, (mob, _hp) in enumerate(run.queue) if mob not in self.BOSSES]
        count = min(round(len(run.queue) * share), len(candidates))
        for index in random.sample(candidates, count):
            run.queue[index] = (kind, self.theme_health(theme, run.queue[index][1]))

    @staticmethod
    def theme_health(theme: dict, health: int) -> int:
        if health <= 0:
            return health
        value = max(1, round(health * float(theme.get("health_scale", 1.0))))
        cap = int(theme.get("max_health", 0))
        return min(value, cap) if cap > 0 else value

    BOSSES = frozenset({"minecraft:ravager", *BOSS_KINDS})
    # Neutral mobs that would otherwise ignore the fighters: angered as soon as they spawn.
    NEUTRAL = frozenset({"minecraft:zombie_pigman", "minecraft:wolf"})

    def spawn_helper(self, arena: Arena, kind: str, health: int, near: tuple[float, float, float]):
        """A mob called in by a boss: placed on the floor near it, inside the hall, with the arena tag."""
        dimension = self._dimension(arena.dimension)
        if dimension is None:
            return None
        spot = None
        for _ in range(10):
            ang = random.uniform(0, 6.283)
            r = random.uniform(2.0, 4.5)
            x, z = near[0] + math.cos(ang) * r, near[2] + math.sin(ang) * r
            if not arena.contains(x, near[1], z):
                continue
            floor = self._floor(dimension, arena, x, z)
            if floor is not None:
                spot = (x, floor, z)
                break
        spot = spot or near
        try:
            actor = dimension.spawn_actor(Location(dimension, spot[0], spot[1], spot[2]), kind)
        except Exception:
            self.plugin.logger.exception("Не вдалося викликати помічника боса")
            return None
        try:
            actor.add_scoreboard_tag(self._tag(arena.id))
            if health > 0:
                actor.max_health = int(health)
                actor.health = int(health)
        except Exception:
            pass
        if kind in self.NEUTRAL:
            self.poke_now(actor)
        return actor

    # tick() runs every 0.5 s.
    IDLE_EVERY = 20      # 10 s: mobs with no player nearby get pointed at one
    ANGER_EVERY = 40     # 20 s: themed neutral mobs (wolves) are angered again; vanilla anger lasts ~25 s
    IDLE_RANGE = 14

    def _provoke(self, run: Run, arena: Arena) -> None:
        """Bedrock has no command and Endstone no API to set a mob's target; the only lever is a hit
        "from" a player (mobs go for whoever hurt them last). So the hit is kept rare:
        - hostile mobs find players by themselves; only those with no player within IDLE_RANGE
          (stuck in a corner, out of sight) get a poke every 10 s, far from anyone's eyes;
        - the hall's themed neutral mob (wolves) is angered at spawn and every 20 s;
        - a mob that hit another mob is turned back at once (see poke_now, called from on_damage).
        The 1 point is given back right after, so waves do not melt by themselves."""
        if not any(f.alive for f in run.fighters.values()):
            return
        tag = self._tag(arena.id)
        if self._provoke_tick % self.IDLE_EVERY == 0:
            self._poke(arena, f"execute as @e[tag={tag}] at @s unless entity @p[r={self.IDLE_RANGE}] "
                              f"run damage @s 1 magic entity @p[r=96]")
        theme = self.themes.get(arena.name.strip().lower())
        if theme and theme["provoke"] and self._provoke_tick % self.ANGER_EVERY == 0:
            self._poke(arena, f"execute as @e[tag={tag},type={theme['mob']}] at @s "
                              f"run damage @s 1 magic entity @p[r=96]")

    def _silent(self):
        from endstone.command import CommandSenderWrapper

        console = self.plugin.server.command_sender
        try:
            return CommandSenderWrapper(console, on_message=lambda _m: None, on_error=lambda _m: None)
        except Exception:
            return console

    def _poke(self, arena: Arena | None, command: str, mobs: list | None = None) -> None:
        if mobs is None:
            mobs = self._arena_mobs(arena) if arena is not None else []
        before = []
        for actor in mobs:
            try:
                before.append((actor, actor.health))
            except Exception:
                continue
        try:
            self.plugin.server.dispatch_command(self._silent(), command)
        except Exception:
            return
        for actor, health in before:
            try:
                if actor.is_valid and not actor.is_dead and actor.health < health:
                    actor.health = health
            except Exception:
                continue

    POKE_TAG = "arena_poke"

    def poke_now(self, *actors) -> None:
        """Queued from the damage event (commands are not run inside it); sent on the next tick."""
        now = time.monotonic()
        added = False
        for actor in actors:
            try:
                key = int(actor.runtime_id)
            except Exception:
                continue
            if now - self._poked_at.get(key, 0.0) < 1.0:
                continue
            self._poked_at[key] = now
            self._poke_queue[key] = actor
            added = True
        if added:
            self.plugin.server.scheduler.run_task(self.plugin, self._flush_pokes, delay=1)

    def _flush_pokes(self) -> None:
        if not self._poke_queue:
            if len(self._poked_at) > 512:
                self._poked_at.clear()
            return
        queued, self._poke_queue = list(self._poke_queue.values()), {}
        marked = []
        for actor in queued:
            try:
                if actor.is_valid and not actor.is_dead and actor.health > 2:
                    actor.add_scoreboard_tag(self.POKE_TAG)
                    marked.append(actor)
            except Exception:
                continue
        if not marked:
            return
        self._poke(None, f"execute as @e[tag={self.POKE_TAG}] at @s run damage @s 1 magic entity @p[r=96]", marked)
        for actor in marked:
            try:
                actor.remove_scoreboard_tag(self.POKE_TAG)
            except Exception:
                continue

    def _arena_mobs(self, arena: Arena) -> list:
        dimension = self._dimension(arena.dimension)
        if dimension is None:
            return []
        tag = self._tag(arena.id)
        found = []
        try:
            actors = list(dimension.actors)
        except Exception:
            return []
        for actor in actors:
            if self._has_tag(actor, tag):
                found.append(actor)
        return found

    def is_arena_mob(self, actor) -> bool:
        try:
            return any(str(tag).startswith("arena") and str(tag)[5:].isdigit() for tag in actor.scoreboard_tags)
        except Exception:
            return False

    def _wave_cleared(self, run: Run, arena: Arena) -> None:
        from . import ui

        spec = self.waves[run.wave]
        bonus = int(spec["bonus"])
        for fighter in run.fighters.values():
            if fighter.alive:
                fighter.points += bonus
                fighter.reward += bonus
                try:
                    self.storage.record_wave(fighter.xuid, fighter.name, run.wave + 1)
                    if run.wave + 1 >= len(self.waves):
                        self.storage.record_win(fighter.xuid, fighter.name)
                except Exception:
                    self.plugin.logger.exception("Не вдалося записати статистику арени")
        self._announce(run, T("ely.arena.wave_cleared", ref(f"ely.arena.wave.{run.wave + 1}"), bonus))
        run.wave += 1
        if run.wave >= len(self.waves):
            self._announce(run, T("ely.arena.all_cleared"))
            self._finish(run, victory=True)
            return
        run.state = "shop"
        run.deadline = time.monotonic() + self.shop_seconds
        self._announce(run, T("ely.arena.shop_open", self.shop_seconds))
        for fighter in list(run.fighters.values()):
            if not fighter.alive:
                continue
            player = self._online(fighter.xuid)
            if player is not None:
                ui.open_shop(self.plugin, player)

    def _finish(self, run: Run, victory: bool) -> None:
        if run.closing:
            return
        run.closing = True
        arena = self.storage.by_id(run.arena_id)
        percent = 100 if victory else self.death_percent
        for fighter in list(run.fighters.values()):
            player = self._online(fighter.xuid)
            if fighter.alive and not fighter.settled and player is not None:
                self._pay(player, fighter, percent)
                self._clear_effects(player, fighter)
            self.members.pop(fighter.xuid, None)
            if player is None or arena is None:
                continue
            if fighter.alive:
                self._send_out(player, arena, combat=True)
            else:
                self.pending_exit[fighter.xuid] = arena
        self.runs.pop(run.arena_id, None)
        if not self.runs:
            self.brain.reset()
        if arena is not None:
            self._sweep(arena)
            if victory:
                self.plugin.logger.info(f"Арену {arena.name} пройдено.")

    def _spawn_next(self, run: Run, arena: Arena, skip: str | None = None) -> str | None:
        """Spawns the first queued mob that is not `skip` (a themed mob already at its limit).
        Returns the type taken off the queue, or None when nothing could be spawned now."""
        index = next((i for i, (mob, _hp) in enumerate(run.queue) if mob != skip), None)
        if index is None:
            return None
        kind, health = run.queue[index]
        spot = self._spot(arena, run)
        if spot is None:
            run.stall += 1
            if run.stall < 6:
                return None
            spot = (arena.spawn_x, arena.spawn_y, arena.spawn_z)
        dimension = self._dimension(arena.dimension)
        if dimension is None:
            return None
        try:
            actor = dimension.spawn_actor(Location(dimension, spot[0], spot[1], spot[2]), kind)
        except Exception:
            self.plugin.logger.exception("Не вдалося створити моба арени")
            run.queue.pop(index)
            return "-"
        run.queue.pop(index)
        run.stall = 0
        try:
            actor.add_scoreboard_tag(self._tag(arena.id))
        except Exception:
            self.plugin.logger.exception("Не вдалося позначити моба арени")
        theme = self.themes.get(arena.name.strip().lower())
        if (theme and theme["provoke"] and kind == theme["mob"]) or kind in self.NEUTRAL:
            self.poke_now(actor)
        if health > 0:
            try:
                actor.max_health = int(health)
                actor.health = int(health)
            except Exception:
                pass
        return True

    def _spot(self, arena: Arena, run: Run) -> tuple[float, float, float] | None:
        dimension = self._dimension(arena.dimension)
        if dimension is None:
            return None
        players: list[tuple[float, float, float]] = []
        for fighter in run.fighters.values():
            if not fighter.alive:
                continue
            player = self._online(fighter.xuid)
            if player is None:
                continue
            try:
                loc = player.location
            except Exception:
                continue
            players.append((loc.x, loc.y, loc.z))
        x0 = min(arena.max_x, arena.min_x + 2)
        x1 = max(x0, arena.max_x - 2)
        z0 = min(arena.max_z, arena.min_z + 2)
        z1 = max(z0, arena.max_z - 2)
        for _ in range(12):
            x = random.uniform(x0, x1 + 0.999)
            z = random.uniform(z0, z1 + 0.999)
            if any((px - x) ** 2 + (pz - z) ** 2 < 12 for px, _py, pz in players):
                continue
            floor = self._floor(dimension, arena, x, z)
            if floor is None:
                continue
            return x, floor, z
        return None

    def _floor(self, dimension, arena: Arena, x: float, z: float) -> float | None:
        ix, iz = int(x), int(z)
        for y in range(arena.max_y, arena.min_y - 1, -1):
            try:
                ground = dimension.get_block_at(ix, y, iz)
                above = dimension.get_block_at(ix, y + 1, iz)
            except Exception:
                return None
            if passable(block_name(ground)) or not passable(block_name(above)):
                continue
            feet = y + 1
            if feet > arena.max_y:
                continue
            return feet + 0.05
        return None

    def _living(self, arena: Arena, kind: str | None = None) -> tuple[int, int]:
        """(living arena mobs, how many of them are `kind`)."""
        dimension = self._dimension(arena.dimension)
        if dimension is None:
            return 0, 0
        tag = self._tag(arena.id)
        count = matching = 0
        try:
            actors = list(dimension.actors)
        except Exception:
            return 0, 0
        for actor in actors:
            if not self._has_tag(actor, tag):
                continue
            try:
                if not actor.is_valid or actor.is_dead:
                    continue
                if kind is not None and normalize_type(str(getattr(actor.type, "id", None) or actor.type)) == kind:
                    matching += 1
            except Exception:
                continue
            count += 1
        return count, matching

    def _contain(self, arena: Arena) -> None:
        dimension = self._dimension(arena.dimension)
        if dimension is None:
            return
        tag = self._tag(arena.id)
        try:
            actors = list(dimension.actors)
        except Exception:
            return
        home = Location(dimension, arena.spawn_x, arena.spawn_y, arena.spawn_z)
        for actor in actors:
            if not self._has_tag(actor, tag):
                continue
            try:
                if not actor.is_valid or actor.is_dead:
                    continue
                loc = actor.location
                if arena.contains(loc.x, loc.y, loc.z):
                    continue
                actor.teleport(home)
            except Exception:
                continue

    def _keep_inside(self, run: Run, arena: Arena) -> None:
        for fighter in run.fighters.values():
            if not fighter.alive:
                continue
            player = self._online(fighter.xuid)
            if player is None:
                continue
            try:
                loc = player.location
                outside = loc.dimension.name != arena.dimension or not arena.contains(loc.x, loc.y, loc.z)
            except Exception:
                continue
            if not outside:
                continue
            self._teleport(player, arena.dimension, arena.spawn_x, arena.spawn_y, arena.spawn_z)
            now = time.monotonic()
            if now - self._pulled.get(fighter.xuid, 0.0) >= 5:
                self._pulled[fighter.xuid] = now
                self.say(player, T("ely.arena.pulled"))

    def _tips(self, run: Run) -> None:
        total = max(1, len(self.waves))
        for fighter in run.fighters.values():
            if not fighter.alive:
                continue
            player = self._online(fighter.xuid)
            if player is None:
                continue
            if run.state == "countdown":
                left = max(0, int(run.deadline - time.monotonic()))
                tip(self.plugin, player, "ely.arena.tip.countdown", left, fighter.points, fighter.reward)
            elif run.state == "shop":
                left = max(0, int(run.deadline - time.monotonic()))
                tip(self.plugin, player, "ely.arena.tip.shop", left, fighter.points, fighter.reward)
            else:
                tip(self.plugin, player, "ely.arena.tip.wave", run.wave + 1, total, fighter.points, fighter.reward)

    def _pay(self, player: Player, fighter: Fighter, percent: int) -> None:
        if fighter.settled:
            return
        # The reward is paid; unspent upgrade points join it 1:1 at the end (17.11.2026, co-founder's request).
        leftover = fighter.points
        scored = fighter.reward + leftover
        fighter.settled = True
        amounts = payout(scored, percent, self.rates)
        fighter.points = 0
        fighter.reward = 0
        if leftover > 0:
            self.say(player, T("ely.arena.pay.leftover", leftover))
        if percent < 100 and scored > 0:
            self.say(player, T("ely.arena.pay.partial", f"{percent}%"))
        if not amounts:
            if scored > 0:
                self.say(player, T("ely.arena.pay.too_small"))
            return
        eco = self._economy()
        if eco is None:
            self.say(player, T("ely.arena.pay.no_economy"))
            return
        parts = []
        for currency, amount in amounts.items():
            try:
                added = eco.credit(player, currency, amount)
            except Exception:
                self.plugin.logger.exception("Не вдалося нарахувати валюту арени")
                added = False
            if added:
                parts.append(eco.fmt(currency, amount, lang_of(player)))
        if parts:
            self.say(player, T("ely.arena.pay.done", "§7, ".join(parts)))

    def _clear_effects(self, player: Player, fighter: Fighter) -> None:
        # Leaving the arena wipes every effect, also the mobs' ones (witch poison, slowness...).
        # The mark in active_effects.json stays until the next join (on_join), because a
        # clear sent while the player quits or the server stops may never reach them.
        fighter.levels.clear()
        fighter.timed_buys.clear()
        fighter.timed_until.clear()
        fighter.refresh_at.clear()
        fighter.effects.clear()
        name = player.name.replace('"', "")
        try:
            self.plugin.server.dispatch_command(self.plugin.server.command_sender, f'effect "{name}" clear')
        except Exception:
            self.plugin.logger.exception("Не вдалося зняти ефекти арени")

    NEGATIVE = (
        "poison", "wither", "slowness", "weakness", "mining_fatigue", "nausea",
        "blindness", "hunger", "darkness", "levitation", "fatal_poison",
    )

    def _cleanse(self, player: Player) -> None:
        name = player.name.replace('"', "")
        console = self.plugin.server.command_sender
        for effect in self.NEGATIVE:
            try:
                self.plugin.server.dispatch_command(console, f'effect "{name}" clear {effect}')
            except Exception:
                pass
        # Fire is not an effect: the elysium_waypoints script puts it out (Entity.extinguishFire),
        # and a few seconds of fire resistance stop the burning damage even if the script is missing.
        try:
            self.plugin.server.dispatch_command(self._silent(), f"scriptevent elyzium:extinguish {player.name}")
            self.plugin.server.dispatch_command(console, f'effect "{name}" fire_resistance 3 0 true')
        except Exception:
            pass

    def _send_out(self, player: Player, arena: Arena, combat: bool) -> None:
        dimension = self._dimension(arena.dimension)
        if dimension is None:
            return
        location = Location(dimension, arena.exit_x, arena.exit_y, arena.exit_z)
        if combat:
            try:
                cooldown = self.plugin.server.plugin_manager.get_plugin("combat_cooldown")
            except Exception:
                cooldown = None
            if cooldown is not None and getattr(cooldown, "is_enabled", False) and hasattr(cooldown, "request_teleport"):
                try:
                    cooldown.request_teleport(player, location)
                    return
                except Exception:
                    self.plugin.logger.exception("Не вдалося поставити вихід з арени в чергу бою")
        try:
            player.teleport(location)
        except Exception:
            self.plugin.logger.exception("Не вдалося вивести гравця з арени")

    def _sweep(self, arena: Arena) -> None:
        dimension = self._dimension(arena.dimension)
        if dimension is None:
            return
        tag = self._tag(arena.id)
        try:
            actors = list(dimension.actors)
        except Exception:
            return
        for actor in actors:
            if not self._has_tag(actor, tag):
                continue
            try:
                actor.remove()
            except Exception:
                continue

    def _points_for(self, actor) -> int:
        try:
            kind = actor.type
            raw = getattr(kind, "id", None)
            text = normalize_type(str(raw or kind))
        except Exception:
            text = ""
        if text in self.points:
            return int(self.points[text])
        short = text.split(":")[-1]
        for key, value in self.points.items():
            if key != "default" and str(key).split(":")[-1] == short:
                return int(value)
        return int(self.points.get("default", 2))

    def _killer(self, event) -> Player | None:
        try:
            source = event.damage_source
        except Exception:
            return None
        for attr in ("actor", "damaging_actor"):
            try:
                found = getattr(source, attr)
            except Exception:
                continue
            if isinstance(found, Player):
                return found
        return None

    def _announce(self, run: Run, text: str, skip: str | None = None) -> None:
        for fighter in run.fighters.values():
            if not fighter.alive or fighter.xuid == skip:
                continue
            player = self._online(fighter.xuid)
            if player is not None:
                self.say(player, text)

    def _online(self, xuid: str) -> Player | None:
        for player in self.plugin.server.online_players:
            if pid(player) == xuid:
                return player
        return None

    def _dimension(self, name: str):
        try:
            return self.plugin.server.level.get_dimension(name)
        except Exception:
            return None

    def _teleport(self, player: Player, dimension_name: str, x: float, y: float, z: float) -> None:
        dimension = self._dimension(dimension_name)
        if dimension is None:
            return
        try:
            player.teleport(Location(dimension, x, y, z))
        except Exception:
            self.plugin.logger.exception("Не вдалося телепортувати гравця арени")

    def say(self, player: Player, text: str) -> None:
        try:
            player.send_message(text)
        except Exception:
            pass

    def _has_tag(self, actor, tag: str) -> bool:
        try:
            return tag in list(actor.scoreboard_tags)
        except Exception:
            return False

    def _tag(self, arena_id: int) -> str:
        return f"arena{arena_id}"

    def _economy(self):
        try:
            plugin = self.plugin.server.plugin_manager.get_plugin("economy")
        except Exception:
            return None
        if plugin is None or not plugin.is_enabled:
            return None
        return plugin
