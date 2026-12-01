# wot_lot_bot

Telegram bot: a Lolz Market World of Tanks or Tanks Blitz listing link in → lot pictures + lot text out; for an item with both games the bot asks which one (or both) to make pictures for (Blitz files are `blitz-*.png`). The owner uploads them to a PayGame lot. The owner sells Tanks Blitz; WoT is secondary.

## Layout
- `src/wot_lot_bot/lolz.py` — link parsing, `GET /{item_id}` (base `https://prod-api.lzt.market`, Bearer token).
- `account.py` — `scrub`/`games`/`from_item`: whitelist of WoT and Blitz fields → one `WotAccount` per game. The only way item data travels further.
- Blitz on Lolz: before the Oct 2026 merge, category 16 with the plain WoT field names and `wot_blitz` = 1 (confirmed by the API schema; Blitz tank records carry `is_collectible`). Merged items (category 14, Nov 2026 on live listings) put Blitz under `wot_blitz_*`/`wotBlitz*` (`account._blitz_name`); no Blitz launcher, rating or last activity, no vehicle type. `dump_item.py` prints any Blitz field the bot does not read. Blitz nation comes from `(tank_id >> 4) & 15`.
- `budget.py` — PayGame takes at most 10 pictures per offer (`MAX_PICTURES`); `allocate` shares them between sections in turn, `split` between two games.
- `blitz_screens.py` + `templates/blitz_filter.html.j2` + `assets/blitz.css` + `assets/blitz-defs.svg` — Blitz pictures pass for phone screenshots of the game's tank filter ("Найдено подходящих танков: N", card row, filter buttons over the blurred garage): 2340x1080 PNG, laid out at 1920x886 CSS px and zoomed. Screens: whole garage, X, premium+collectible, then IX/VIII only if the garage cannot be shown whole. Buyers stopped buying with the old drawn cards; screenshots of the game earn trust. Font Jost (OFL, close to the game's Futura-like face; cyrillic, latin, latin-ext as `latinext`). Every tank is measured by its opaque pixels (Pillow) and fitted into `TANK_BOX`, as the game sizes a tankette like a Maus. The layout was matched to PayGame Blitz lot screenshots (Nov 2026 client) by overlaying renders on them; re-check that way after a client update. Lolz's Blitz pictures (wotinspector `hd-<id>@480.png`) are side views, the game's cards a higher 3/4 view: no source of the latter found.
- `slides.py` + `templates/{base,cover,grid,cells}*.j2` + `assets/slide.css` — WoT slides, 1280x720 (cover, tier X, premium, hangar), styled after the hangar UI, with the shop tag. `theme-blitz` there is unused now. WoT pictures are 160x100; hi-res renders exist on `ptl-ru-cdn.tanki.su/dcont/tankopedia_images/<tag>/<tag>_image.png` (tag = image name after the nation, lowercased; ~92% coverage), Blitz ones at `hd-<id>@960.png` too.
- `render.py` — Chromium `--screenshot`, network cut off (ported from paygame_bot `paygame/screenshot.py`).
- `bot.py` — aiogram router, admins only; `summary.py` — lot text.

## Rules
- Bought listings carry login data. Never log, print, store or render anything outside `account.WOT_FIELDS`. Fixtures come only from `scripts/dump_item.py` (scrubbed). `raw/` is gitignored for a reason.
- Never print the Lolz item ID on pictures: they go to another marketplace.
- Blitz screens show only what the item holds; anything the game shows that the item lacks (restorable tanks, free slots, pins, ranks) is left out, never invented. The one game state drawn is the daily XP plate (`DAILY_XP`), which the game puts on every tank not played that day. Known gap: every card has the same vehicle-type mark (the item has no type).
- Never more than `MAX_PICTURES` pictures per lot.
- Code, comments, commits in English; bot messages in Russian.
- Never touch `.env`.

## Commands
- Tests: `.venv/Scripts/python.exe -m pytest -q`
- Design loop: `.venv/Scripts/python.exe scripts/render_fixture.py tests/fixtures/<id>.json out` then look at `out/*.png` (`synthetic_item.json` is WoT, `synthetic_blitz_item.json` is Blitz without pictures, `270354708.json` holds both games with pictures).
- Real listing → fixture: `.venv/Scripts/python.exe scripts/dump_item.py <link>`
- Run locally: `.venv/Scripts/python.exe -m wot_lot_bot` (Chrome is auto-detected on Windows).
- Server: `docker compose up -d --build` in `~/wot-lot-bot` on `ssh junction`; deploy only on explicit request.
