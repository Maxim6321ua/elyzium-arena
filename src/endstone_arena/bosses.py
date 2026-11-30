"""Custom arena bosses (waves 13-17): abilities and helper summons, run from Session.tick.

The bosses are entities from the «Elysium Leaderboards» pack (elyzium:boss_*). Their melee attack
and the colossus roar are vanilla behaviours; everything below is done by the plugin:
- the animation is started with the entity event elyzium:act_special / act_summon (an int property the
  client animation controller reads) and reset with elyzium:act_none when it ends;
- damage comes from /damage ... entity_attack entity <boss>, so it knocks back like a real hit;
- helpers are spawned by the arena itself (session.spawn_helper), so they carry the arena tag, count for
  the wave and are swept after the run.
"""

import math
import random
import time

TICK = 0.5  # Session.tick period, seconds

HELPER_CAP = 8  # never more than this many non-boss mobs alive when a boss summons

BOSS_KINDS = {
    "elyzium:boss_bone_knight": {
        "special": (12.0, 1.6, "whirl"),
        "summon": (22.0, 1.5, [("minecraft:wither_skeleton", 3, 30)]),
    },
    "elyzium:boss_archmage": {
        "special": (10.0, 1.0, "blink_fangs"),
        "summon": (20.0, 1.8, [("minecraft:vex", 3, 14)]),
    },
    "elyzium:boss_piglin_warlord": {
        "special": (11.0, 1.6, "slam"),
        "summon": (22.0, 1.6, [("minecraft:zombie_pigman", 3, 30)]),
    },
    "elyzium:boss_iron_colossus": {
        "special": (14.0, 1.6, "charge"),
        "summon": (24.0, 1.6, [("minecraft:vindicator", 2, 40)]),
    },
    "elyzium:boss_abyss_king": {
        "special": (10.0, 1.8, "barrage"),
        "summon": (18.0, 2.0, [("minecraft:wither_skeleton", 1, 40), ("minecraft:vex", 1, 14),
                               ("minecraft:zombie_pigman", 1, 35), ("minecraft:vindicator", 1, 45)]),
    },
}

NAMES = {
    "elyzium:boss_bone_knight": "Кістяний лицар", "elyzium:boss_archmage": "Верховний заклинач",
    "elyzium:boss_piglin_warlord": "Піглін-вождь", "elyzium:boss_iron_colossus": "Залізний колос",
    "elyzium:boss_abyss_king": "Король Безодні",
}


def kind_of(actor) -> str:
    try:
        kind = actor.type
        text = str(getattr(kind, "id", None) or kind).strip().lower()
    except Exception:
        return ""
    return text if ":" in text else "minecraft:" + text


def alive(actor) -> bool:
    try:
        return bool(actor.is_valid) and not bool(actor.is_dead)
    except Exception:
        return False


class BossBrain:
    def __init__(self, session) -> None:
        self.session = session
        self.plugin = session.plugin
        self.state: dict[int, dict] = {}

    # ---- helpers ----

    def _cmd(self, command: str) -> None:
        try:
            self.plugin.server.dispatch_command(self.session._silent(), command)
        except Exception:
            pass

    def _later(self, seconds: float, fn) -> None:
        def run():
            try:
                fn()
            except Exception:
                self.plugin.logger.exception("Вміння боса не вдалося")
        self.plugin.server.scheduler.run_task(self.plugin, run, delay=max(1, int(seconds * 20)))

    def _fighters(self, run, actor, radius: float):
        try:
            here = actor.location
        except Exception:
            return []
        out = []
        for fighter in run.fighters.values():
            if not fighter.alive:
                continue
            player = self.session._online(fighter.xuid)
            if player is None:
                continue
            try:
                loc = player.location
                if loc.dimension.name != here.dimension.name:
                    continue
                d = math.dist((loc.x, loc.y, loc.z), (here.x, here.y, here.z))
            except Exception:
                continue
            if d <= radius:
                out.append((d, player))
        out.sort(key=lambda item: item[0])
        return [p for _d, p in out]

    def _hit(self, player, amount: int, tag: str, cause: str = "entity_attack") -> None:
        name = player.name.replace('"', "")
        self._cmd(f'damage "{name}" {int(amount)} {cause} entity @e[tag={tag},c=1]')

    def _particle(self, name: str, x: float, y: float, z: float) -> None:
        self._cmd(f"particle {name} {x:.2f} {y:.2f} {z:.2f}")

    def _act(self, tag: str, act: str, length: float) -> None:
        self._cmd(f"event entity @e[tag={tag}] elyzium:act_{act}")
        self._later(length, lambda: self._cmd(f"event entity @e[tag={tag}] elyzium:act_none"))

    # ---- main loop ----

    def tick(self, run, arena) -> None:
        now = time.monotonic()
        seen = set()
        mobs = self.session._arena_mobs(arena)
        helpers = 0
        bosses = []
        for actor in mobs:
            if not alive(actor):
                continue
            kind = kind_of(actor)
            if kind in BOSS_KINDS:
                bosses.append((actor, kind))
            else:
                helpers += 1
        for actor, kind in bosses:
            try:
                rid = int(actor.runtime_id)
            except Exception:
                continue
            seen.add(rid)
            st = self.state.get(rid)
            if st is None:
                tag = f"arenaboss{rid}"
                try:
                    actor.add_scoreboard_tag(tag)
                except Exception:
                    continue
                spec = BOSS_KINDS[kind]
                st = {"tag": tag, "busy": now + 2.0,
                      "special": now + spec["special"][0] * random.uniform(0.4, 0.7),
                      "summon": now + spec["summon"][0] * random.uniform(0.5, 0.8)}
                self.state[rid] = st
            if now < st["busy"]:
                continue
            spec = BOSS_KINDS[kind]
            if now >= st["summon"] and helpers < HELPER_CAP:
                every, length, choices = spec["summon"]
                st["summon"] = now + every
                st["busy"] = now + length + 0.5
                self._summon(run, arena, actor, st["tag"], length, choices)
                helpers += sum(c for _k, c, _h in choices)
                continue
            if now >= st["special"] and self._fighters(run, actor, 28):
                every, length, name = spec["special"]
                st["special"] = now + every
                st["busy"] = now + length + 0.5
                self._act(st["tag"], "special", length)
                getattr(self, "_" + name)(run, arena, actor, st["tag"])
        for rid in list(self.state):
            if rid not in seen:
                self.state.pop(rid, None)

    def reset(self) -> None:
        self.state.clear()

    # ---- summon ----

    def _summon(self, run, arena, actor, tag, length, choices) -> None:
        self._act(tag, "summon", length)

        def spawn():
            if not alive(actor):
                return
            loc = actor.location
            for kind, count, health in choices:
                for _ in range(count):
                    self.session.spawn_helper(arena, kind, health, (loc.x, loc.y, loc.z))
            self._particle("minecraft:huge_explosion_emitter", loc.x, loc.y + 1, loc.z)
        self._later(length * 0.6, spawn)

    # ---- specials ----

    def _whirl(self, run, arena, actor, tag) -> None:          # knight: spin with the blade out
        for t in (0.5, 0.9, 1.3):
            def hit():
                if not alive(actor):
                    return
                loc = actor.location
                self._particle("minecraft:critical_hit_emitter", loc.x, loc.y + 1.5, loc.z)
                for player in self._fighters(run, actor, 4.5):
                    self._hit(player, 6, tag)
            self._later(t, hit)

    def _slam(self, run, arena, actor, tag) -> None:           # piglin: jump and ground slam
        def hit():
            if not alive(actor):
                return
            loc = actor.location
            self._particle("minecraft:huge_explosion_emitter", loc.x, loc.y + 0.2, loc.z)
            for player in self._fighters(run, actor, 6.0):
                self._hit(player, 10, tag)
        self._later(0.85, hit)

    def _charge(self, run, arena, actor, tag) -> None:         # colossus: speed burst and trample
        self._later(0.5, lambda: self._cmd(f"effect @e[tag={tag}] speed 2 3 true"))
        for t in (0.7, 1.0, 1.3):
            def hit():
                if not alive(actor):
                    return
                for player in self._fighters(run, actor, 3.2):
                    self._hit(player, 8, tag)
            self._later(t, hit)

    def _barrage(self, run, arena, actor, tag) -> None:        # king: crystal volley on everyone in reach
        for t in (0.6, 0.95, 1.3):
            def hit():
                if not alive(actor):
                    return
                for player in self._fighters(run, actor, 28):
                    loc = player.location
                    self._particle("minecraft:critical_hit_emitter", loc.x, loc.y + 1, loc.z)
                    self._hit(player, 4, tag, "magic")
            self._later(t, hit)

        def lift():
            for player in self._fighters(run, actor, 28):
                name = player.name.replace('"', "")
                self._cmd(f'effect "{name}" levitation 1 1 true')
        self._later(1.3, lift)

    def _blink_fangs(self, run, arena, actor, tag) -> None:    # archmage: vanish, reappear, line of fangs
        def blink():
            if not alive(actor):
                return
            spot = self.session._spot(arena, run)
            if spot is None:
                return
            loc = actor.location
            self._particle("minecraft:knockback_roar_particle", loc.x, loc.y + 1, loc.z)
            from endstone.level import Location
            try:
                actor.teleport(Location(loc.dimension, spot[0], spot[1], spot[2]))
            except Exception:
                pass

        def fangs():
            if not alive(actor):
                return
            targets = self._fighters(run, actor, 24)
            if not targets:
                return
            here = actor.location
            there = targets[0].location
            dx, dz = there.x - here.x, there.z - here.z
            dist = max(0.1, math.hypot(dx, dz))
            ux, uz = dx / dist, dz / dist
            for n in range(1, 10):
                x, z = here.x + ux * n * 1.3, here.z + uz * n * 1.3
                self._cmd(f"summon minecraft:evocation_fang {x:.2f} {here.y:.2f} {z:.2f}")
        self._later(0.5, blink)
        self._later(1.0, fangs)
