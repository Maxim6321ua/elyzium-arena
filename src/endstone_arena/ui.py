import time

from endstone.form import ActionForm

from .i18n import T, ref, lang_of
from .session import pid, roman


def open_list(plugin, player) -> None:
    session = plugin.session
    arenas = session.storage.all()
    if not arenas:
        player.send_message(T("ely.arena.none"))
        return
    form = ActionForm(title=T("ely.arena.list.title"), content=T("ely.arena.list.content"))
    for arena in arenas:
        form.add_button(
            session.status_button(arena),
            icon="textures/items/iron_sword",
            on_click=lambda p, arena_id=arena.id: session.join(p, arena_id),
        )
    if pid(player) in session.members:
        form.add_button(T("ely.arena.list.leave"), icon="textures/ui/cancel", on_click=lambda p: session.leave(p))
    player.send_form(form)


def open_shop(plugin, player) -> None:
    session = plugin.session
    run, fighter = session.fighter_of(player)
    if run is None or fighter is None or not fighter.alive or run.state != "shop":
        return
    left = max(0, int(run.deadline - time.monotonic()))
    form = ActionForm(
        title=T("ely.arena.shop.title"),
        content=T("ely.arena.shop.content", fighter.points, fighter.reward, session.reward_text(fighter.reward, lang=lang_of(player)), left),
    )
    for offer in session.shop:
        name = ref("ely.arena.offer." + offer["id"])
        if offer["kind"] == "heal":
            text = T("ely.arena.shop.btn.heal", name, offer["cost"])
        elif offer["kind"] == "timed":
            text = T("ely.arena.shop.btn.timed", name, session.timed_cost(offer, fighter), offer["seconds"], offer["max_seconds"])
        else:
            level = fighter.levels.get(offer["id"], 0)
            top = len(offer.get("levels") or [offer["cost"]])
            cost = session.next_cost(offer, level)
            if offer["kind"] == "reward":
                now = f"+{offer['bonus'][level - 1]}%" if level else "0%"
                if cost is not None:
                    text = T("ely.arena.shop.btn.loot", name, roman(level + 1), cost, now, f"+{offer['bonus'][level]}%")
                else:
                    text = T("ely.arena.shop.btn.loot_max", name, roman(level), now)
            elif cost is None:
                text = T("ely.arena.shop.btn.max", name, roman(level))
            elif level == 0:
                text = T("ely.arena.shop.btn.first", name, roman(1), cost, top)
            else:
                text = T("ely.arena.shop.btn.next", name, roman(level), roman(level + 1), cost)
        form.add_button(
            text,
            icon=offer["icon"],
            on_click=lambda p, offer_id=offer["id"]: session.buy(p, offer_id),
        )
    form.add_button(T("ely.arena.shop.wait"), icon="textures/ui/cancel")
    player.send_form(form)
