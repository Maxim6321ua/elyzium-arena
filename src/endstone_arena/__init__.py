from pathlib import Path

from endstone import Player
from endstone.actor import Mob
from endstone.command import Command, CommandSender
from endstone.event import (
    ActorDamageEvent,
    ActorDeathEvent,
    ActorExplodeEvent,
    BlockBreakEvent,
    BlockExplodeEvent,
    BlockPlaceEvent,
    PlayerDeathEvent,
    PlayerInteractEvent,
    PlayerJoinEvent,
    PlayerQuitEvent,
    PlayerRespawnEvent,
    event_handler,
)
from endstone.plugin import Plugin

from . import ui
from .db import Storage
from .restyle import Restyler
from .rules import clean_name, normalize_type
from .i18n import T
from .session import Session, pid
from .wand import Wand

__all__ = ["ArenaPlugin"]

USE = "arena.use"
ADMIN = "arena.admin"


def _int(raw, default: int, minimum: int = 0, maximum: int | None = None) -> int:
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = default
    value = max(minimum, value)
    if maximum is not None:
        value = min(maximum, value)
    return value


def _settings(config: dict) -> dict:
    payout = dict(config.get("payout") or {})
    rates = {}
    for currency in ("iron", "gold", "diamond"):
        step = _int(payout.get(currency), {"iron": 10, "gold": 50, "diamond": 150}[currency], minimum=1)
        rates[currency] = step
    points = {"default": 2}
    for key, value in dict(config.get("points") or {}).items():
        amount = _int(value, 0, minimum=0)
        if str(key) == "default":
            points["default"] = amount
        else:
            kind = normalize_type(str(key))
            if kind:
                points[kind] = amount
    shop = []
    for raw in list(config.get("shop") or []):
        item = dict(raw)
        name = str(item.get("name") or "").strip()
        kind = str(item.get("kind") or "").strip()
        if not name or kind not in {"heal", "effect", "timed", "reward"}:
            continue
        offer = {
            "id": str(item.get("id") or name),
            "name": name,
            "cost": _int(item.get("cost"), 10, minimum=1),
            "kind": kind,
            "icon": str(item.get("icon") or "textures/items/emerald"),
            "effect": str(item.get("effect") or "").strip(),
        }
        if kind == "effect":
            if not offer["effect"]:
                continue
            # levels = [cost of I, cost of II, ...]; one price = a single level.
            raw_levels = item.get("levels")
            costs = [_int(c, offer["cost"], minimum=1) for c in list(raw_levels or [])][:5]
            offer["levels"] = costs or [offer["cost"]]
            offer["cost"] = offer["levels"][0]
            offer["cleanse"] = bool(item.get("cleanse", False))
            # refresh = N: the effect is given for N seconds and again every N/2 seconds instead of
            # "infinite" (infinite regeneration heals every tick in Bedrock).
            offer["refresh"] = _int(item.get("refresh"), 0, minimum=0, maximum=600)
        elif kind == "reward":
            # «Щедра здобич»: each level makes every kill give bonus[level-1] % more reward (not points).
            raw_levels = item.get("levels")
            costs = [_int(c, offer["cost"], minimum=1) for c in list(raw_levels or [])][:5]
            offer["levels"] = costs or [offer["cost"]]
            offer["cost"] = offer["levels"][0]
            bonus = [_int(b, 0, minimum=0, maximum=500) for b in list(item.get("bonus") or [])]
            offer["bonus"] = (bonus + [bonus[-1] if bonus else 0] * 5)[: len(offer["levels"])]
        elif kind == "timed":
            # A short burst instead of a run-long effect: price grows with every purchase in the run.
            if not offer["effect"]:
                continue
            offer["seconds"] = _int(item.get("seconds"), 20, minimum=1, maximum=600)
            # Purchases stack: each adds `seconds`, the total never goes above `max_seconds`.
            offer["max_seconds"] = _int(item.get("max_seconds"), offer["seconds"] * 2, minimum=offer["seconds"], maximum=1200)
            offer["amplifier"] = _int(item.get("amplifier"), 0, minimum=0, maximum=4)
            offer["cost_step"] = _int(item.get("cost_step"), 0, minimum=0)
            offer["cleanse"] = bool(item.get("cleanse", False))
        shop.append(offer)
    waves = []
    for index, raw in enumerate(list(config.get("waves") or []), start=1):
        item = dict(raw)
        mobs = []
        for mob in list(item.get("mobs") or []):
            entry = dict(mob)
            kind = normalize_type(str(entry.get("type") or ""))
            if not kind:
                continue
            mobs.append(
                {
                    "type": kind,
                    "count": _int(entry.get("count"), 1, minimum=1, maximum=64),
                    "health": _int(entry.get("health"), 0, minimum=0, maximum=2000),
                }
            )
        if not mobs:
            continue
        waves.append(
            {
                "name": str(item.get("name") or f"Хвиля {index}"),
                "bonus": _int(item.get("bonus"), 0, minimum=0),
                "mobs": mobs,
            }
        )
    themes = {}
    for arena_name, raw in dict(config.get("themes") or {}).items():
        item = dict(raw or {})
        kind = normalize_type(str(item.get("mob") or ""))
        try:
            share = float(item.get("share", 0.6))
        except (TypeError, ValueError):
            share = 0.6
        try:
            scale = float(item.get("health_scale", 1.0))
        except (TypeError, ValueError):
            scale = 1.0
        if kind:
            themes[str(arena_name).strip().lower()] = {
                "mob": kind,
                "share": max(0.0, min(1.0, share)),
                "provoke": bool(item.get("provoke", False)),
                # The themed mob gets the wave's health times health_scale, never above max_health (0 = no cap).
                "health_scale": max(0.1, min(3.0, scale)),
                "max_health": _int(item.get("max_health"), 0, minimum=0, maximum=500),
                # At most max_alive themed mobs at once (0 = no limit); the rest of the wave spawns meanwhile.
                "max_alive": _int(item.get("max_alive"), 0, minimum=0, maximum=80),
            }
    return {
        "themes": themes,
        "max_players": _int(config.get("max_players"), 8, minimum=1, maximum=32),
        "countdown_seconds": _int(config.get("countdown_seconds"), 20, minimum=5, maximum=120),
        "shop_seconds": _int(config.get("shop_seconds"), 15, minimum=5, maximum=120),
        "max_alive": _int(config.get("max_alive"), 24, minimum=1, maximum=80),
        "spawn_per_tick": _int(config.get("spawn_per_tick"), 4, minimum=1, maximum=20),
        "spawn_budget": _int(config.get("spawn_budget"), 12, minimum=1, maximum=40),
        "death_percent": _int(payout.get("death_percent"), 50, minimum=0, maximum=100),
        "min_width": _int(config.get("min_width"), 8, minimum=4, maximum=64),
        "min_height": _int(config.get("min_height"), 4, minimum=3, maximum=64),
        "max_span": _int(config.get("max_span"), 96, minimum=16, maximum=256),
        "rates": rates,
        "points": points,
        "shop": shop,
        "waves": waves,
    }


class ArenaPlugin(Plugin):
    prefix = "Arena"
    api_version = "0.11"
    soft_depend = ["economy", "combat_cooldown"]

    commands = {
        "arena": {
            "description": "ely.cmd.arena",
            "usages": [
                "/arena",
                "/arena leave",
                "/arena wand",
                "/arena create <name: str>",
                "/arena exit <name: str>",
                "/arena delete <name: str>",
            ],
            "permissions": [USE],
        },
        "arenastyle": {
            "description": "ely.cmd.arenastyle",
            "usages": ["/arenastyle [action: str] [arena: message]"],
            "permissions": [USE],
        },
    }

    permissions = {
        USE: {"description": "Грати на моб-арені", "default": True},
        ADMIN: {"description": "Ставити і зносити моб-арени", "default": False},
    }

    def on_enable(self) -> None:
        self.save_default_config()
        settings = _settings(self.config)
        self.storage = Storage(Path(self.data_folder) / "arena.db")
        self.wand = Wand(self, settings["min_width"], settings["min_height"], settings["max_span"])
        self.session = Session(self, self.storage, settings)
        self.register_events(self)
        self.get_command("arena").executor = self
        self.restyler = Restyler(self)
        self.get_command("arenastyle").executor = self
        self.server.scheduler.run_task(self, self.session.tick, delay=20, period=10)
        self.server.scheduler.run_task(self, self.restyler.tick, delay=40, period=5)
        self.server.scheduler.run_task(self, self._sweep_leftovers, delay=40)
        self.logger.info(f"Арен: {len(self.storage.all())}. Хвиль: {len(self.session.waves)}")

    def on_disable(self) -> None:
        self.server.scheduler.cancel_tasks(self)
        session = getattr(self, "session", None)
        if session is not None:
            session.shutdown()
        storage = getattr(self, "storage", None)
        if storage is not None:
            storage.close()

    def _sweep_leftovers(self) -> None:
        for arena in self.storage.all():
            if arena.id not in self.session.runs:
                self.session.sweep(arena)

    def on_command(self, sender: CommandSender, command: Command, args: list[str]) -> bool:
        if command.name == "arenastyle":
            # the console may always; players need arena.admin
            if isinstance(sender, Player) and not sender.has_permission(ADMIN):
                sender.send_message(T("ely.arena.no_permission"))
                return True
            self.restyler.command(sender, args)
            return True
        action = args[0].lower() if args else ""
        if action in {"wand", "create", "exit", "delete"} and not sender.has_permission(ADMIN):
            sender.send_message(T("ely.arena.no_permission"))
            return True
        if action == "wand":
            if not isinstance(sender, Player):
                sender.send_message(T("ely.arena.only_players"))
                return True
            self.wand.give(sender)
            return True
        if action == "create":
            if not isinstance(sender, Player):
                sender.send_message(T("ely.arena.only_players"))
                return True
            self._create(sender, args[1] if len(args) > 1 else "")
            return True
        if action == "exit":
            if not isinstance(sender, Player):
                sender.send_message(T("ely.arena.only_players"))
                return True
            self._exit(sender, args[1] if len(args) > 1 else "")
            return True
        if action == "delete":
            self._delete(sender, args[1] if len(args) > 1 else "")
            return True
        if action == "leave":
            if not isinstance(sender, Player):
                sender.send_message(T("ely.arena.only_players"))
                return True
            if not self.session.leave(sender):
                sender.send_message(T("ely.arena.not_in"))
            return True
        if action:
            sender.send_message(T("ely.arena.help"))
            return True
        if not isinstance(sender, Player):
            sender.send_message(T("ely.arena.only_players"))
            return True
        if self.session.in_shop(sender):
            ui.open_shop(self, sender)
            return True
        ui.open_list(self, sender)
        return True

    def _create(self, player: Player, name: str) -> None:
        clean = clean_name(name)
        if clean is None:
            player.send_message(T("ely.arena.bad_name"))
            return
        if self.storage.by_name(clean) is not None:
            player.send_message(T("ely.arena.name_taken"))
            return
        box, error = self.wand.box(player)
        if error or box is None:
            player.send_message(error or T("ely.arena.no_selection"))
            return
        try:
            loc = player.location
        except Exception:
            player.send_message(T("ely.arena.where"))
            return
        if loc.dimension.name != box.dimension or not box.contains(loc.x, loc.y, loc.z):
            player.send_message(T("ely.arena.stand_inside"))
            return
        other = self.storage.overlaps(box)
        if other is not None:
            player.send_message(T("ely.arena.overlap", other.name))
            return
        arena = self.storage.create(clean, box, (loc.x, loc.y, loc.z), box.outside_exit(loc.y))
        self.wand.forget(player)
        player.send_message(T("ely.arena.created", arena.name))

    def _exit(self, player: Player, name: str) -> None:
        arena = self.storage.by_name(name) if name else None
        if arena is None:
            player.send_message(T("ely.arena.exit_usage"))
            return
        if arena.id in self.session.runs:
            player.send_message(T("ely.arena.exit_busy"))
            return
        try:
            loc = player.location
        except Exception:
            player.send_message(T("ely.arena.where"))
            return
        if loc.dimension.name != arena.dimension:
            player.send_message(T("ely.arena.exit_dim"))
            return
        self.storage.set_exit(arena.id, (loc.x, loc.y, loc.z))
        player.send_message(T("ely.arena.exit_set", arena.name))

    def _delete(self, sender: CommandSender, name: str) -> None:
        arena = self.storage.by_name(name) if name else None
        if arena is None:
            sender.send_message(T("ely.arena.delete_usage"))
            return
        if arena.id in self.session.runs:
            sender.send_message(T("ely.arena.delete_wait"))
            return
        self.session.sweep(arena)
        self.storage.delete(arena.id)
        sender.send_message(T("ely.arena.deleted", arena.name))

    def _holding_wand(self, player: Player):
        try:
            item = player.inventory.item_in_main_hand
        except Exception:
            return False
        return player.has_permission(ADMIN) and self.wand.is_wand(item)

    @event_handler
    def on_break(self, event: BlockBreakEvent) -> None:
        player = event.player
        if self._holding_wand(player):
            event.cancel()
            self.wand.click(player, event.block, first=True)
            return
        block = event.block
        if self.session.run_protects(block.dimension.name, block.x, block.y, block.z):
            event.cancel()

    @event_handler
    def on_place(self, event: BlockPlaceEvent) -> None:
        spots = [(event.block.dimension.name, event.block.x, event.block.y, event.block.z)]
        for extra in (getattr(event, "block_replaced", None), getattr(event, "block_placed_state", None)):
            try:
                if extra is not None:
                    spots.append((extra.dimension.name, extra.x, extra.y, extra.z))
            except Exception:
                continue
        if any(self.session.run_protects(dimension, x, y, z) for dimension, x, y, z in spots):
            event.cancel()

    @event_handler
    def on_interact(self, event: PlayerInteractEvent) -> None:
        player = event.player
        item = event.item if event.has_item else None
        if not (player.has_permission(ADMIN) and self.wand.is_wand(item)):
            return
        event.cancel()
        action = event.action
        left = action == PlayerInteractEvent.Action.LEFT_CLICK_BLOCK
        right = action == PlayerInteractEvent.Action.RIGHT_CLICK_BLOCK
        if event.has_block and (left or right):
            self.wand.click(player, event.block, first=left)

    @event_handler
    def on_mob_death(self, event: ActorDeathEvent) -> None:
        self.session.on_mob_death(event)

    @event_handler
    def on_player_death(self, event: PlayerDeathEvent) -> None:
        self.session.on_player_death(event.player)

    @event_handler
    def on_respawn(self, event: PlayerRespawnEvent) -> None:
        self.session.on_respawn(event.player)

    @event_handler
    def on_damage(self, event: ActorDamageEvent) -> None:
        # No PvP on arenas: blocked when either player is in a run or stands inside an arena hall.
        victim = event.actor
        if not isinstance(victim, Player):
            self._stop_infighting(event)
            return
        for attr in ("actor", "damaging_actor"):
            try:
                attacker = getattr(event.damage_source, attr)
            except Exception:
                continue
            if not isinstance(attacker, Player) or pid(attacker) == pid(victim):
                continue
            if self._arena_player(victim) or self._arena_player(attacker):
                event.cancel()
                return

    def _stop_infighting(self, event: ActorDamageEvent) -> None:
        """Arena mobs never hurt each other. Cancelling the hit alone is not enough: the victim still
        remembers who hit it and goes after that mob (skeletons and zombies kept fighting with no
        damage). So both are turned back at a player right away (one 1-point poke, given back)."""
        victim = event.actor
        if not self.session.is_arena_mob(victim):
            return
        sources = []
        for attr in ("actor", "damaging_actor"):
            try:
                source = getattr(event.damage_source, attr)
            except Exception:
                source = None
            if source is not None:
                sources.append(source)
        if not sources or any(isinstance(source, Player) for source in sources):
            return
        mobs = [source for source in sources if self.session.is_arena_mob(source)]
        # A projectile whose shooter is gone (arrow, potion) is not a Mob; a player's tamed wolf is a
        # Mob without the arena tag and may still help its owner.
        stray = any(not isinstance(source, Mob) for source in sources)
        if mobs or stray:
            event.cancel()
            self.session.poke_now(victim, *mobs)

    def _arena_player(self, player: Player) -> bool:
        if pid(player) in self.session.members:
            return True
        try:
            loc = player.location
            return self.session.protects_blocks(loc.dimension.name, loc.x, loc.y, loc.z)
        except Exception:
            return False

    @event_handler
    def on_join(self, event: PlayerJoinEvent) -> None:
        self.session.on_join(event.player)

    @event_handler
    def on_quit(self, event: PlayerQuitEvent) -> None:
        self.wand.forget(event.player)
        self.session.pending_exit.pop(pid(event.player), None)
        self.session.leave(event.player, teleport=False)

    @event_handler
    def on_actor_explode(self, event: ActorExplodeEvent) -> None:
        self._strip_explosion(event)

    @event_handler
    def on_block_explode(self, event: BlockExplodeEvent) -> None:
        self._strip_explosion(event)

    def _strip_explosion(self, event) -> None:
        inside = False
        for name in ("location", "block"):
            try:
                source = getattr(event, name)
                inside = self.session.protects_blocks(source.dimension.name, source.x, source.y, source.z)
            except Exception:
                inside = False
            if inside:
                break
        if not inside:
            try:
                blocks = list(event.block_list)
            except Exception:
                blocks = []
            for block in blocks:
                try:
                    if self.session.protects_blocks(block.dimension.name, block.x, block.y, block.z):
                        inside = True
                        break
                except Exception:
                    continue
        if inside:
            try:
                event.block_list = []
            except Exception:
                self.logger.exception("Не вдалося захистити блоки арени від вибуху")
