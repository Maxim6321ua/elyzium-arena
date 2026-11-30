"""Elyzium texts in two languages (Ukrainian for a Ukrainian game client, English for everyone else).

T(key, *params)       -> Translatable: the client translates it (forms, chat). Needs the Elyzium resource pack.
tr(player, key, ...)  -> str translated on the server by player.locale: for texts glued from several parts,
                         action-bar tips, item names, scoreboards. Works without the resource pack.
ref(key)              -> a key passed as a parameter of another text ("%ely...."); both T and tr resolve it.
All texts: /opt/endstone/i18n/strings/*.toml; build.sh there makes the pack lang files and lang.json.
"""
import json
import os
import re

from endstone.lang import Translatable

_SERVER_LANG = "/opt/endstone/i18n/lang.json"
# Elyzium keeps all texts in one shared file; a plugin installed elsewhere uses the copy bundled next to this file.
LANG_JSON = os.environ.get("ELY_LANG_JSON") or (
    _SERVER_LANG if os.path.exists(_SERVER_LANG) else os.path.join(os.path.dirname(os.path.abspath(__file__)), "lang.json"))
_cache = {"mtime": -1.0, "data": {}}
_PARAM = re.compile(r"%(\d+)\$s")


def _table() -> dict:
    try:
        mtime = os.path.getmtime(LANG_JSON)
    except OSError:
        return _cache["data"]
    if mtime != _cache["mtime"]:
        try:
            with open(LANG_JSON, encoding="utf-8") as fh:
                _cache["data"] = json.load(fh)
            _cache["mtime"] = mtime
        except Exception:
            pass
    return _cache["data"]


def lang_of(player) -> str:
    if player is None:
        return "uk"
    try:
        return "uk" if str(player.locale).lower().startswith("uk") else "en"
    except Exception:
        return "en"


def T(key: str, *params) -> Translatable:
    return Translatable(key, [str(p) for p in params])


def ref(key: str) -> str:
    return "%" + key


def text(lang: str, key: str, *params) -> str:
    entry = _table().get(key)
    if entry is None:
        return key
    raw = entry.get(lang) or entry.get("en") or key
    values = []
    for p in params:
        p = str(p)
        if p.startswith("%ely.") or p.startswith("%entity."):
            p = text(lang, p[1:])
        values.append(p)

    def sub(m):
        i = int(m.group(1)) - 1
        return values[i] if 0 <= i < len(values) else ""

    return _PARAM.sub(sub, raw)


def tr(player, key: str, *params) -> str:
    return text(lang_of(player), key, *params)


def tip(plugin, player, key: str, *params) -> None:
    try:
        player.send_tip(tr(player, key, *params))
    except Exception:
        pass
