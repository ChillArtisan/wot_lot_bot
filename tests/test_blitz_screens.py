import base64
import io
import json
import re
from pathlib import Path

import pytest
from PIL import Image

from wot_lot_bot.account import BLITZ, from_item
from wot_lot_bot.blitz_screens import (ALL, DAILY_XP, FIRST_PAGE, PAGE, ROW_START, SCROLLED_START, TANK_BOX, TOP,
                                       VALUE, build_screens, nation_code, opaque_box, pages, plan, tank_place)
from wot_lot_bot.budget import MAX_PICTURES, allocate, split
from wot_lot_bot.slides import build_slides

FIXTURES = Path(__file__).parent / "fixtures"


def _blitz(tanks: list[dict], **fields) -> dict:
    item = {"category_id": 16, "wot_blitz": 1, "wot_battle_count": 10, "wotTanks": tanks}
    return item | fields


def _tanks(count: int, tier: int = 10, premium: int = 0, start: int = 1) -> list[dict]:
    return [{"tank_id": (start + i) << 8, "name": f"T{start + i}", "tier": tier, "is_premium": premium,
             "is_collectible": 0} for i in range(count)]


def _found(html: str) -> str:
    return html.split("Найдено подходящих танков: ")[1].split("<")[0]


def test_allocate_takes_turns():
    assert allocate([11, 8], 9) == [5, 4]
    assert allocate([1, 20], 9) == [1, 8]
    assert allocate([2, 0, 1], 9) == [2, 0, 1]
    assert allocate([3, 3], 0) == [0, 0]


def test_split_gives_the_odd_picture_to_the_last_game():
    assert split(10, 1) == [10]
    assert split(10, 2) == [5, 5]
    assert split(9, 2) == [4, 5]
    assert split(10, 0) == []


@pytest.mark.parametrize("count", [0, 1, 7, 8, 9, 15, 16, 23, 64])
def test_pages_show_every_tank_eight_at_most(count):
    tanks = tuple(from_item(_blitz(_tanks(count))).tanks) if count else ()
    result = pages(tanks)
    assert {t for page in result for t in page.tanks} == set(tanks)
    assert all(len(page.tanks) <= PAGE for page in result)
    assert result[0].start == ROW_START
    assert all(page.start == SCROLLED_START for page in result[1:])
    # The row's end, and with it the "buy a slot" tile, is on screen only in a short row.
    assert [page.row_end for page in result] == [count <= FIRST_PAGE] + [False] * (len(result) - 1)


def test_screens_fit_the_picture_limit():
    account = from_item(_blitz(_tanks(30) + _tanks(40, tier=8, premium=1, start=100) + _tanks(20, tier=9, start=200)))
    for limit in range(1, 13):
        screens = plan(account, limit)
        assert len(screens) <= limit
        assert screens[0].flt == ALL and screens[0].number == 1
    assert len(plan(account)) == MAX_PICTURES
    assert plan(account, 0) == []
    # X and premium share the pictures in turn, before tiers IX and VIII.
    keys = [screen.flt.key for screen in plan(account, 5)]
    assert keys == ["all", "x", "x", "prem", "prem"]


def test_small_garage_skips_repeats_and_tier_pages():
    # All tanks are tier X: an X filter would show the same row again.
    account = from_item(_blitz(_tanks(3)))
    assert [s.name for s in build_screens(account, {})] == ["blitz-01-all.png"]
    # A garage that fits whole needs no tier IX/VIII pages.
    account = from_item(_blitz(_tanks(5, tier=9) + _tanks(5, tier=8, start=50)))
    assert [s.flt.key for s in plan(account)] == ["all", "all"]


def test_filters_are_switched_on_screen():
    account = from_item(_blitz(_tanks(2) + _tanks(2, tier=8, premium=1, start=10) + _tanks(2, tier=5, start=20)))
    html = {s.name: s.html for s in build_screens(account, {})}
    assert sorted(html) == ["blitz-01-all.png", "blitz-02-x.png", "blitz-03-prem.png"]
    assert 'class="btn cut on"' not in html["blitz-01-all.png"]
    assert html["blitz-01-all.png"].count('class="wide cut clear off"') == 1
    assert '<div class="btn cut on"><span>X</span></div>' in html["blitz-02-x.png"]
    assert 'class="btn cut k-premium on"' in html["blitz-03-prem.png"]
    assert 'class="btn cut k-collectible on"' in html["blitz-03-prem.png"]
    assert [_found(h) for h in html.values()] == ["6", "2", "2"]


def test_counts_trust_the_api_when_the_list_is_short():
    account = from_item(_blitz(_tanks(3), wotTankCount=120, wot_top_tanks=40, wotPremiumTankCount=25))
    screens = build_screens(account, {})
    assert _found(screens[0].html) == "120"
    # 3 listed tanks, all tier X: the X filter repeats them, so it is skipped.
    assert len(screens) == 1


def test_nothing_made_up_on_screen():
    item = json.loads((FIXTURES / "synthetic_blitz_item.json").read_text(encoding="utf-8"))
    for slide in build_slides(from_item(item), {}):
        # Restorable tanks and free slots are not in the item: their counts stay off.
        assert "Можно вернуть" not in slide.html and "Свободных" not in slide.html
        row = slide.html.split('<div class="row">')[1].split('<div class="line l1">')[0]
        # Every card wears the daily XP plate of a tank not played today, as in the game.
        assert row.count(f'class="xp">×{DAILY_XP}<') == row.count('<div class="card')


def test_tanks_are_fitted_into_the_card():
    # A 40x20 tank in a 100x80 picture: scaled up into the card's tank box.
    image = Image.new("RGBA", (100, 80))
    image.paste((90, 90, 90, 255), (30, 50, 70, 70))
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    uri = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()
    assert opaque_box(uri) == (100, 80, 30, 50, 70, 70)
    left, top, right, bottom = TANK_BOX
    place = dict(part.split(": ") for part in tank_place(uri).split("; "))
    scale = min((right - left) / 40, (bottom - top) / 20)
    assert float(place["width"].removesuffix("px")) == pytest.approx(100 * scale, abs=0.1)
    # The tank's bottom sits on the box's bottom.
    assert float(place["top"].removesuffix("px")) + 70 * scale == pytest.approx(bottom, abs=0.1)
    # No transparency (or not a raster picture): the CSS default applies.
    buffer = io.BytesIO()
    Image.new("RGB", (10, 10)).save(buffer, "JPEG")
    assert tank_place("data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode()) == ""
    assert tank_place("data:image/svg+xml;utf8,%3Csvg%3E") == ""


def test_short_row_ends_with_the_slot_tile():
    account = from_item(_blitz(_tanks(3, tier=7)))
    html = build_screens(account, {})[0].html
    assert html.count('class="card') == 3
    assert f'class="slot" style="left: {ROW_START + 3 * 243}px"' in html


def test_names_are_escaped_and_cards_coloured():
    tanks = [{"tank_id": 1 << 8, "name": "<script>x</script>", "tier": 8, "is_premium": 1},
             {"tank_id": 2 << 8, "name": "Coll", "tier": 8, "is_premium": 0, "is_collectible": 1}]
    html = build_screens(from_item(_blitz(tanks)), {})[0].html
    assert "<script>x" not in html
    assert 'class="card prem"' in html and 'class="card coll"' in html


def test_nation_from_tank_id():
    def tank(code: int):
        return from_item(_blitz([{"tank_id": (1 << 8) | (code << 4), "name": "X", "tier": 5,
                                  "is_premium": 0}])).tanks[0]
    assert [nation_code(tank(code)) for code in (0, 2, 5, 7, 8, 12)] == [
        "ussr", "usa", "uk", "other", "europe", "none"]


def test_picked_tank_is_the_best_one():
    account = from_item(_blitz(_tanks(1, tier=6) + _tanks(1, tier=10, start=9)))
    html = build_screens(account, {})[0].html
    assert html.count('class="picked"') == 1
    assert re.search(r'class="card".*?class="name">T9<', html, re.S)


def test_big_two_game_lot_fits_the_limit():
    # 300 WoT tanks used to take 25 slides.
    wot_tanks = [{"tank_id": i, "name": f"W{i}", "tier": 6 + i % 5, "is_premium": i % 3 == 0}
                 for i in range(1, 301)]
    item = {"category_id": 14, "wot_battle_count": 5, "wotTanks": wot_tanks,
            "wot_blitz_battle_count": 5, "wotBlitzTanks": _tanks(40, tier=10) + _tanks(30, tier=8, premium=1, start=60)}
    wot, blitz = (from_item(item, game) for game in ("wot", BLITZ))
    assert len(build_slides(wot, {})) == MAX_PICTURES
    wot_limit, blitz_limit = split(MAX_PICTURES, 2)
    assert len(build_slides(wot, {}, limit=wot_limit)) == wot_limit
    assert len(build_slides(blitz, {}, limit=blitz_limit)) == blitz_limit
    assert sum(TOP.keeps(t) for t in blitz.tanks) == 40
    assert sum(VALUE.keeps(t) for t in blitz.tanks) == 30
