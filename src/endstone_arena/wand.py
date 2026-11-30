import time
from dataclasses import dataclass

from endstone import Player
from endstone.block import Block
from endstone.inventory import ItemStack

from .rules import Box


@dataclass
class Selection:
    pos1: tuple[str, int, int, int] | None = None
    pos2: tuple[str, int, int, int] | None = None


from .i18n import T

class Wand:
    def __init__(self, plugin, min_width: int, min_height: int, max_span: int) -> None:
        self.plugin = plugin
        self.item_type = "minecraft:blaze_rod"
        self.item_name = "§6Арена-ванд"
        self.min_width = min_width
        self.min_height = min_height
        self.max_span = max_span
        self._selections: dict[str, Selection] = {}
        self._last_click: dict[str, tuple[tuple, float]] = {}

    def create_item(self) -> ItemStack:
        item = ItemStack(self.item_type)
        meta = item.item_meta
        meta.display_name = self.item_name
        meta.lore = [
            "§7ЛКМ по блоку — точка 1",
            "§7ПКМ по блоку — точка 2",
            "§7Нижній кут і протилежний верхній",
        ]
        item.set_item_meta(meta)
        return item

    def is_wand(self, item: ItemStack | None) -> bool:
        if item is None:
            return False
        try:
            if item.type.id != self.item_type:
                return False
            meta = item.item_meta
            return meta.has_display_name and meta.display_name == self.item_name
        except Exception:
            return False

    def give(self, player: Player) -> None:
        player.inventory.add_item(self.create_item())
        player.send_message(T("ely.arena.wand.given"))

    def selection(self, player: Player) -> Selection:
        from .session import pid

        return self._selections.setdefault(pid(player), Selection())

    def forget(self, player: Player) -> None:
        from .session import pid

        key = pid(player)
        self._selections.pop(key, None)
        self._last_click.pop(key, None)

    def click(self, player: Player, block: Block, first: bool) -> None:
        from .session import pid

        key = pid(player)
        pos = (block.dimension.name, block.x, block.y, block.z)
        now = time.monotonic()
        last = self._last_click.get(key)
        mark = (pos, first)
        if last is not None and last[0] == mark and now - last[1] < 0.5:
            return
        self._last_click[key] = (mark, now)
        selection = self.selection(player)
        if first:
            selection.pos1 = pos
            player.send_message(T("ely.arena.wand.p1", block.x, block.y, block.z))
        else:
            selection.pos2 = pos
            player.send_message(T("ely.arena.wand.p2", block.x, block.y, block.z))
        if selection.pos1 and selection.pos2:
            _box, error = self.box(player)
            if error:
                player.send_message(error)
            else:
                player.send_message(T("ely.arena.wand.ok"))

    def box(self, player: Player):
        selection = self.selection(player)
        if not selection.pos1 or not selection.pos2:
            return None, T("ely.arena.wand.need_points")
        d1, x1, y1, z1 = selection.pos1
        d2, x2, y2, z2 = selection.pos2
        if d1 != d2:
            return None, T("ely.arena.wand.one_dim")
        min_x, max_x = sorted((x1, x2))
        min_y, max_y = sorted((y1, y2))
        min_z, max_z = sorted((z1, z2))
        width = max_x - min_x + 1
        height = max_y - min_y + 1
        depth = max_z - min_z + 1
        if width < self.min_width or depth < self.min_width or height < self.min_height:
            return None, T("ely.arena.wand.small", width, height, depth, self.min_width, self.min_height)
        if max(width, height, depth) > self.max_span:
            return None, T("ely.arena.wand.big", self.max_span)
        return Box(d1, min_x, min_y, min_z, max_x, max_y, max_z), None
