"""Tanks Blitz lot pictures that pass for screenshots of the game.

Buyers on PayGame trust screenshots from the game and walk past drawn cards.
Blitz sellers there mostly post the garage's tank filter: a row of tank cards
over the blurred garage, the game's own count "Найдено подходящих танков: N"
above it and the filter buttons below. Every picture here is that screen with
another filter on: the whole garage, tier X, premium and collectible tanks,
then tiers IX and VIII. A long row is shown the way the game scrolls it: the
first picture from its start, the next ones scrolled on.

Everything on a screen comes from the Lolz item: counts, names, tiers,
nations. What the item does not hold is left out rather than made up: the
daily XP badges on the cards, restorable tanks, free slots. Vehicle types are
not in the item either, so every card carries the same type mark.

The game fits every tank, a tier I tankette or a Maus, into the same box of
its card; the pictures Lolz links to draw tanks to scale, so each one is
measured by its opaque pixels and fitted the same way.

A page is laid out in CSS pixels of the 1920x886 screen that PayGame shows and
zoomed to 2340x1080, the size of a 19.5:9 phone screenshot. The Lolz item ID
is never printed: the pictures go to another marketplace.
"""
from __future__ import annotations

import base64
import binascii
import io
from dataclasses import dataclass
from functools import lru_cache

from PIL import Image, UnidentifiedImageError

from wot_lot_bot.account import ROMAN, TOP_TIER, Tank, WotAccount
from wot_lot_bot.budget import MAX_PICTURES, allocate
from wot_lot_bot.render import CSP
from wot_lot_bot.slides import ASSETS_DIR, PLACEHOLDER, Slide, environment, fonts_css

SCREEN_WIDTH, SCREEN_HEIGHT = 1920, 886
PIXEL_WIDTH, PIXEL_HEIGHT = 2340, 1080
ZOOM = PIXEL_WIDTH / SCREEN_WIDTH

ROW_START = 130      # x of the first card while the row is not scrolled
SCROLLED_START = 5   # x of the first card of a scrolled row
CARD_STEP = 243      # a card is 233 wide, then a 10 gap
FIRST_PAGE = 7       # cards wholly on screen in an unscrolled row; the 8th peeks in
PAGE = 8             # cards on screen in a scrolled row
TANK_BOX = (-2, 6, 204, 126)  # where a card puts its tank: left, top, right, bottom
OPAQUE = 24                   # alpha above which a pixel belongs to the tank
# The daily XP plate on every card and its filter button. The game shows it on
# each tank not played that day: every tank of an idle account.
DAILY_XP = 5

# Blitz keeps the nation in bits 4-7 of a tank_id, see account._blitz_nation;
# 7 is the crossover vehicles' "other" nation.
NATION_CODES = ("ussr", "germany", "usa", "china", "france", "uk", "japan", "other", "europe")
# The filter's flags, in the game's order.
FLAGS = ("ussr", "usa", "germany", "uk", "japan", "china", "france", "europe", "other")

REGULAR, SPECIAL, PREMIUM, COLLECTIBLE = "regular", "special", "premium", "collectible"
KINDS = (REGULAR, SPECIAL, PREMIUM, COLLECTIBLE)  # the filter's tank colours, in order
_KIND_ORDER = {PREMIUM: 0, COLLECTIBLE: 1, REGULAR: 2}
_CARD_CLASS = {PREMIUM: "prem", COLLECTIBLE: "coll", REGULAR: ""}


def kind(tank: Tank) -> str:
    return PREMIUM if tank.is_premium else COLLECTIBLE if tank.is_collectible else REGULAR


def nation_code(tank: Tank) -> str:
    code = (tank.tank_id >> 4) & 0xF
    return NATION_CODES[code] if code < len(NATION_CODES) else "none"


def row_order(tank: Tank) -> tuple:
    """Highest tier first, premium and collectible before the rest, then the filter's nation order."""
    nation = nation_code(tank)
    return (-tank.tier, _KIND_ORDER[kind(tank)],
            FLAGS.index(nation) if nation in FLAGS else len(FLAGS), tank.name.casefold())


@dataclass(frozen=True)
class Filter:
    key: str
    tiers: frozenset[int] = frozenset()
    kinds: frozenset[str] = frozenset()

    def keeps(self, tank: Tank) -> bool:
        return ((not self.tiers or tank.tier in self.tiers)
                and (not self.kinds or kind(tank) in self.kinds))


ALL = Filter("all")
TOP = Filter("x", tiers=frozenset({TOP_TIER}))
VALUE = Filter("prem", kinds=frozenset({PREMIUM, COLLECTIBLE}))
NINE = Filter("ix", tiers=frozenset({9}))
EIGHT = Filter("viii", tiers=frozenset({8}))


@dataclass(frozen=True)
class Page:
    start: int                 # x of the first card
    tanks: tuple[Tank, ...]
    row_end: bool = False      # the end of the row is on screen: the "buy a slot" tile follows


def pages(tanks: tuple[Tank, ...]) -> list[Page]:
    """The row as screenshots: from its start, then scrolled on by up to 8 cards a time.

    The last scrolled page is pulled back to keep 8 cards on screen, as the
    game's scroll would; a tank may show twice, none is missed.
    """
    if len(tanks) <= FIRST_PAGE:
        return [Page(ROW_START, tanks, row_end=True)]
    result = [Page(ROW_START, tanks[:FIRST_PAGE + 1])]
    for first in range(FIRST_PAGE, len(tanks), PAGE):
        first = min(first, len(tanks) - PAGE)
        result.append(Page(SCROLLED_START, tanks[first:first + PAGE]))
    return result


def count(account: WotAccount, flt: Filter) -> int:
    """The game's "found" number: the API counters win when the tank list is cut short."""
    listed = sum(1 for tank in account.tanks if flt.keeps(tank))
    if flt == ALL:
        return max(account.tank_count, listed)
    if flt == TOP:
        return max(account.top_count, listed)
    if flt == VALUE:
        return max(account.premium_count, listed)
    return listed


@dataclass(frozen=True)
class Screen:
    flt: Filter
    page: Page
    number: int    # of the filter's pages shown
    total: int


def plan(account: WotAccount, limit: int = MAX_PICTURES) -> list[Screen]:
    """Screens of a lot within `limit` pictures.

    The whole garage's first page leads. Tier X and premium/collectible share
    the next pictures in turn; tiers IX and VIII come next, but only when the
    garage is too big to show whole; the garage's further pages take the rest.
    A filter that keeps the very tanks of an earlier one is skipped.
    """
    if limit <= 0:
        return []
    ordered = tuple(sorted(account.tanks, key=row_order))
    rows: dict[Filter, list[Page]] = {}
    seen: list[tuple[Tank, ...]] = []
    for flt in (ALL, TOP, VALUE, NINE, EIGHT):
        tanks = tuple(tank for tank in ordered if flt.keeps(tank))
        if flt != ALL and (not tanks or tanks in seen):
            continue
        seen.append(tanks)
        rows[flt] = pages(tanks)

    budget = limit - 1
    main = [flt for flt in (TOP, VALUE) if flt in rows]
    given = dict(zip(main, allocate([len(rows[flt]) for flt in main], budget)))
    budget -= sum(given.values())
    rest = len(rows[ALL]) - 1
    if rest > budget:  # the garage will not fit whole: tiers IX and VIII show more of it
        tiers = [flt for flt in (NINE, EIGHT) if flt in rows]
        given |= dict(zip(tiers, allocate([len(rows[flt]) for flt in tiers], budget)))
        budget -= sum(given.get(flt, 0) for flt in tiers)
    given_all = 1 + min(rest, budget)

    screens = [Screen(ALL, rows[ALL][0], 1, given_all)]
    for flt in (TOP, VALUE, NINE, EIGHT):
        shown = rows.get(flt, [])[:given.get(flt, 0)]
        screens += [Screen(flt, page, number, len(shown)) for number, page in enumerate(shown, 1)]
    screens += [Screen(ALL, page, number, given_all)
                for number, page in enumerate(rows[ALL][1:given_all], 2)]
    return screens


@lru_cache
def _defs() -> str:
    return (ASSETS_DIR / "blitz-defs.svg").read_text(encoding="utf-8")


@lru_cache
def _css() -> str:
    return (ASSETS_DIR / "blitz.css").read_text(encoding="utf-8")


@lru_cache(maxsize=1024)
def opaque_box(uri: str) -> tuple[int, int, int, int, int, int] | None:
    """(width, height, left, top, right, bottom) of the tank in a `data:` picture.

    None for a picture without transparency or one Pillow cannot read (SVG).
    """
    try:
        data = base64.b64decode(uri.split(",", 1)[1])
        with Image.open(io.BytesIO(data)) as image:
            if image.mode not in ("RGBA", "LA", "PA") and "transparency" not in image.info:
                return None
            alpha = image.convert("RGBA").getchannel("A")
            box = alpha.point(lambda a: 255 if a > OPAQUE else 0).getbbox()
            return (image.width, image.height, *box) if box else None
    except (IndexError, ValueError, binascii.Error, OSError, UnidentifiedImageError):
        return None


def tank_place(uri: str) -> str:
    """Inline style that fits the tank of `uri` into TANK_BOX; "" leaves the picture to the CSS."""
    box = opaque_box(uri)
    if not box:
        return ""
    width, height, x0, y0, x1, y1 = box
    left, top, right, bottom = TANK_BOX
    scale = min((right - left) / (x1 - x0), (bottom - top) / (y1 - y0))
    x = left + ((right - left) - (x1 - x0) * scale) / 2 - x0 * scale
    y = bottom - y1 * scale
    return f"left: {x:.1f}px; top: {y:.1f}px; width: {width * scale:.1f}px; height: {height * scale:.1f}px"


def _card_flag(nation: str) -> str:
    """Symbol of a card's backdrop: the Soviet emblem sits lower-left there than on the filter button."""
    return "c-ussr" if nation == "ussr" else f"f-{nation}"


def _cards(page: Page, images: dict[int, str], picked: Tank | None) -> list[dict]:
    return [
        {"left": page.start + index * CARD_STEP, "name": tank.name, "tier": tank.tier_roman,
         "kind": _CARD_CLASS[kind(tank)], "flag": _card_flag(nation_code(tank)),
         "image": images.get(tank.tank_id, PLACEHOLDER), "placeholder": tank.tank_id not in images,
         "place": tank_place(images[tank.tank_id]) if tank.tank_id in images else "",
         "picked": tank == picked}
        for index, tank in enumerate(page.tanks)
    ]


def build_screens(account: WotAccount, images: dict[int, str], *,
                  limit: int = MAX_PICTURES) -> list[Slide]:
    ordered = sorted(account.tanks, key=row_order)
    hero = ordered[0] if ordered else None  # the tank in the garage: its card is underlined
    base = {
        "csp": CSP, "fonts_css": fonts_css(("jost",)), "css": _css(), "defs": _defs(), "zoom": ZOOM,
        "hero_image": images.get(hero.tank_id, "") if hero else "",
        "flags": FLAGS, "xp": DAILY_XP,
    }
    slides = []
    for index, screen in enumerate(plan(account, limit), 1):
        flt, page = screen.flt, screen.page
        context = {
            "count": count(account, flt),
            "cards": _cards(page, images, hero),
            "slot_left": page.start + len(page.tanks) * CARD_STEP if page.row_end else None,
            "tiers": [{"label": ROMAN[tier], "on": tier in flt.tiers} for tier in range(1, TOP_TIER + 1)],
            "kinds": [{"name": name, "on": name in flt.kinds} for name in KINDS],
            "filtered": bool(flt.tiers or flt.kinds),
        }
        html = environment().get_template("blitz_filter.html.j2").render(**base, **context)
        suffix = f"-{screen.number}" if screen.total > 1 else ""
        slides.append(Slide(name=f"blitz-{index:02d}-{flt.key}{suffix}.png", html=html,
                            width=PIXEL_WIDTH, height=PIXEL_HEIGHT))
    return slides
