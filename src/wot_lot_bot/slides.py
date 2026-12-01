"""Slides of a World of Tanks lot, styled after the game's own hangar screens.

Sheet 1 is the hangar: currencies in the top bar, account stats, the tank
tally and a carousel of showcase tanks. The next sheets list the tier X–XI
tanks, the premium tanks and the whole hangar as carousel cards over the
nation's flag. Every sheet carries the shop's tag. A lot gets at most
`budget.MAX_PICTURES` sheets (PayGame's limit): the sections share them in
turn, each showing its best tanks first.

Tanks Blitz lots get screenshot-like pictures instead, see `blitz_screens`;
their files are named `blitz-*.png` so both sets of a two-game lot can sit
side by side. The theme-blitz styles below are no longer used by the bot.

Each slide is a self-contained HTML page (fonts and pictures inlined) sized
for `render.render`. The Lolz item ID is never printed: the slides go to
another marketplace.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

from jinja2 import Environment, FileSystemLoader

from wot_lot_bot.account import BLITZ, NATIONS, Tank, WotAccount
from wot_lot_bot.budget import MAX_PICTURES, allocate
from wot_lot_bot.render import CSP, HEIGHT, WIDTH

PACKAGE_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = PACKAGE_DIR / "templates"
ASSETS_DIR = PACKAGE_DIR / "assets"

# (columns, rows) per sheet
BIG_GRID = (4, 3)
PREMIUM_GRID = (6, 5)
HANGAR_GRID = (7, 5)
HERO_TANKS = 6
# Fewest rows of a dense sheet: fewer would stretch its cards tall.
DENSE_MIN_ROWS = 4
# Stats on the cover → columns of their tiles.
STAT_COLUMNS = {1: 1, 2: 2, 3: 3, 4: 4, 5: 3, 6: 3, 7: 4}

# fontsource subsets → unicode-range; "latinext" is fontsource's latin-ext
# (Škoda, Châtillon), renamed so the file name splits on dashes.
_UNICODE_RANGES = {
    "cyrillic": "U+0301,U+0400-045F,U+0490-0491,U+04B0-04B1,U+2116",
    "latin": ("U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,"
              "U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD"),
    "latinext": ("U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,"
                 "U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,"
                 "U+2C60-2C7F,U+A720-A7FF"),
}
_FAMILIES = {"pt-sans-narrow": "PT Sans Narrow", "montserrat": "Montserrat", "jost": "Jost"}
SLIDE_FONTS = ("pt-sans-narrow", "montserrat")

# Russian nation name → the flag class of a card (`n-usa`); Blitz has Europe.
NATION_CODES = {name: code for code, name in NATIONS.items()} | {"Европа": "europe"}

_SILHOUETTE = (
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 160 100'>"
    "<g fill='#FFFFFF' fill-opacity='.10'>"
    "<rect x='54' y='30' width='46' height='20' rx='6'/>"
    "<rect x='98' y='36' width='56' height='6' rx='3'/>"
    "<path d='M18 50h124l-8 18H26z'/>"
    "<rect x='16' y='68' width='128' height='16' rx='8'/></g></svg>"
)
PLACEHOLDER = "data:image/svg+xml;utf8," + quote(_SILHOUETTE)

MACHINES = ("машина", "машины", "машин")


@dataclass(frozen=True)
class Slide:
    name: str
    html: str
    width: int = WIDTH
    height: int = HEIGHT


@lru_cache
def fonts_css(families: tuple[str, ...] = SLIDE_FONTS) -> str:
    """@font-face rules of the bundled `families` (file-name stems: "pt-sans-narrow")."""
    rules = []
    for path in sorted((ASSETS_DIR / "fonts").glob("*.woff2")):
        # pt-sans-narrow-cyrillic-700-normal
        *family, subset, weight, style = path.stem.split("-")
        family = "-".join(family)
        if family not in families:
            continue
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        rules.append(
            f"@font-face{{font-family:'{_FAMILIES[family]}';font-style:{style};"
            f"font-weight:{weight};font-display:block;"
            f"src:url(data:font/woff2;base64,{encoded}) format('woff2');"
            f"unicode-range:{_UNICODE_RANGES[subset]}}}"
        )
    return "\n".join(rules)


@lru_cache
def environment() -> Environment:
    return Environment(loader=FileSystemLoader(TEMPLATES_DIR), autoescape=True,
                       trim_blocks=True, lstrip_blocks=True)


def fmt_int(value: int) -> str:
    # Narrow no-break space between thousands: "12 345".
    return f"{int(value):,}".replace(",", " ")


def _num(value: int) -> str:
    # The narrow space of fmt_int all but vanishes in the slides' fonts.
    return fmt_int(value).replace(" ", " ")


def plural(n: int, forms: tuple[str, str, str]) -> str:
    n = abs(n)
    if n % 10 == 1 and n % 100 != 11:
        return forms[0]
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return forms[1]
    return forms[2]


def _size(grid: tuple[int, int]) -> int:
    return grid[0] * grid[1]


def _chunks(items: tuple, size: int) -> list[tuple]:
    """Pages of at most `size`, evened out: 16 → 8 + 8, not 12 + 4."""
    if not items:
        return []
    pages = -(-len(items) // size)
    per_page = -(-len(items) // pages)
    return [items[i:i + per_page] for i in range(0, len(items), per_page)]


def _mark(tank: Tank, mark_premium: bool) -> str:
    """Tag in the card's corner: premium, or a Blitz collectible."""
    if tank.is_premium:
        return "прем" if mark_premium else ""
    return "колл" if tank.is_collectible else ""


def _kind(tank: Tank) -> str:
    """Name colour, as in the game's carousel: gold premium, blue collectible."""
    return "prem" if tank.is_premium else "coll" if tank.is_collectible else ""


def _cells(tanks, images: dict[int, str], mark_premium: bool = True) -> list[dict]:
    return [
        {"name": t.name, "tier": t.tier_roman, "mark": _mark(t, mark_premium), "kind": _kind(t),
         "flag": NATION_CODES.get(t.nation, "none"), "image": images.get(t.tank_id, PLACEHOLDER),
         "placeholder": t.tank_id not in images}
        for t in tanks
    ]


def _tier_range(tanks: tuple[Tank, ...]) -> str:
    high, low = tanks[0].tier_roman, tanks[-1].tier_roman
    return f"уровень {high}" if high == low else f"уровни {high}–{low}"


def hero_tanks(account: WotAccount, count: int = HERO_TANKS) -> tuple[Tank, ...]:
    """Showcase: half tier X, half the highest premiums, the rest by tier."""
    picked: list[Tank] = []
    for pool in (account.tops[:count // 2],
                 [t for t in account.premiums if t.tier < 10][:count // 2],
                 account.tanks):
        for tank in pool:
            if len(picked) < count and tank not in picked:
                picked.append(tank)
    return tuple(sorted(picked, key=lambda t: t.sort_key))


def _tag(watermark: str) -> dict:
    name = watermark.strip()
    return {"name": name, "size": 22 if len(name) <= 14 else max(13, 22 * 14 // len(name))}


def _stats(account: WotAccount) -> list[tuple[str, str]]:
    def date(value: datetime | None) -> str:
        return f"{value:%d.%m.%Y}" if value else ""

    win = "" if account.win_percent is None else f"{account.win_percent:.2f}".replace(".", ",") + " %"
    clan = f"[{account.clan_tag}]" if account.clan_tag else account.clan_name
    stats = [
        ("Проведено боёв", _num(account.battles) if account.battles else ""),
        ("Процент побед", win),
        ("Личный рейтинг", _num(account.rating) if account.rating else ""),
        ("Аккаунт создан", date(account.registered)),
        ("Последний вход", date(account.last_activity)),
        ("Клан", clan),
        ("Игровой клиент", account.launcher),
    ]
    return [(label, value) for label, value in stats if value]


def _cover_context(account: WotAccount, images: dict[int, str], now: datetime) -> dict:
    premium = f"до {account.premium_until:%d.%m.%Y}" if account.has_premium(now) else "нет"
    tiers = account.top_tiers
    stats = _stats(account)
    cols = STAT_COLUMNS.get(len(stats), 4)
    return {
        "region": account.region_phrase or account.region,
        "money": [
            ("gold", "Золото", _num(account.gold)),
            ("credits", account.credits_name, _num(account.credits)),
            ("premium", "Премиум", premium),
        ],
        "stats": stats,
        "stat_cols": cols,
        "stat_rows": -(-len(stats) // cols),
        "tally": [
            (f"{plural(account.tank_count, MACHINES).capitalize()} в ангаре", account.tank_count),
            (f"{tiers} уровня", account.top_count),
            ("Премиум", account.premium_count),
            (f"Премиум {tiers} уровня", account.top_premium_count),
        ],
        "hero": _cells(hero_tanks(account), images),
        "date": f"{now.astimezone():%d.%m.%Y}",
    }


def build_slides(account: WotAccount, images: dict[int, str], *, watermark: str = "",
                 now: datetime | None = None, limit: int = MAX_PICTURES) -> list[Slide]:
    """At most `limit` pictures of the account; a Tanks Blitz one gets game screenshots."""
    if account.game == BLITZ:
        from wot_lot_bot.blitz_screens import build_screens  # it builds on this module

        return build_screens(account, images, limit=limit)
    if limit <= 0:
        return []
    now = now or datetime.now(timezone.utc)
    pages: list[tuple[str, str, dict]] = [("cover", "cover.html.j2", _cover_context(account, images, now))]
    # Big 4x3 cards while a section fits in two sheets, dense small cards beyond.
    premium_grid = BIG_GRID if len(account.premiums) <= 2 * _size(BIG_GRID) else PREMIUM_GRID
    hangar_grid = BIG_GRID if len(account.tanks) <= 2 * _size(BIG_GRID) else HANGAR_GRID
    sections = (
        ("tops", f"Техника {account.top_tiers} уровня", account.tops, BIG_GRID),
        ("premium", "Премиум техника", account.premiums, premium_grid),
        ("hangar", "Вся техника в ангаре", account.tanks, hangar_grid),
    )
    every = [_chunks(tanks, _size(grid)) for _, _, tanks, grid in sections]
    given = allocate([len(chunks) for chunks in every], limit - 1)
    for (key, title, tanks, grid), chunks, shown in zip(sections, every, given):
        if shown < len(chunks):
            # Out of pictures: the section's best tanks (they come first) over the sheets it got.
            chunks = _chunks(tanks[:shown * _size(grid)], _size(grid))
        dense = grid is not BIG_GRID
        for number, chunk in enumerate(chunks, 1):
            chips = [f"{len(tanks)} {plural(len(tanks), MACHINES)}"]
            if dense:
                chips.append(_tier_range(chunk))
            if len(chunks) > 1:
                chips.append(f"часть {number} из {len(chunks)}")
            cols, rows = grid
            rows = max(DENSE_MIN_ROWS if dense else 2, -(-len(chunk) // cols))
            pages.append((key if len(chunks) == 1 else f"{key}-{number}", "grid.html.j2", {
                "title": title, "chips": chips, "dense": dense, "cols": cols, "rows": rows,
                # On the premium sheets every tank is premium: no tag on each.
                "cells": _cells(chunk, images, mark_premium=key != "premium"),
            }))

    base = {"csp": CSP, "fonts_css": fonts_css(),
            "css": (ASSETS_DIR / "slide.css").read_text(encoding="utf-8"),
            "theme": "wot", "game_title": account.game_title,
            "tag": _tag(watermark), "sheet_total": len(pages)}
    slides = []
    for index, (name, template, context) in enumerate(pages, 1):
        html = environment().get_template(template).render(**base, **context, sheet=index)
        slides.append(Slide(name=f"{index:02d}-{name}.png", html=html))
    return slides
