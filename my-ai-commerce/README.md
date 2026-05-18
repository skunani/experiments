# my-ai-commerce

AI shopping agent that takes a free-text grocery list and compares the **final cart total** (incl. delivery + handling fees) across **Swiggy Instamart**, **Zepto**, and **BigBasket** — so you can pick the cheapest one and check out manually.

The agent uses Playwright (headed Chromium with persistent profiles) to drive the real websites, an LLM (GitHub Models) to parse your shopping list and pick the right product from search results, and prints a side-by-side comparison.

> ⚠️ **The agent never places the order.** It adds the chosen items to your cart on each portal so you can open the winning portal and complete checkout yourself.

---

## Quick start

```powershell
# 1. Clone & install dependencies
pip install -r requirements.txt
playwright install chromium

# 2. Configure
copy .env.example .env
# then edit .env — set GITHUB_TOKEN, DELIVERY_PINCODE, DELIVERY_LAT, DELIVERY_LNG

# 3. First run (headed): you'll be asked to log in to each portal once.
#    Sessions are saved under profiles/<portal>/ and reused on later runs.
python run.py --list "2L milk, 1kg atta, 6 eggs, 500g paneer"
```

Subsequent runs will reuse your logged-in sessions and finish in ~2-3 minutes.

## CLI options

```text
python run.py --list "..."              # inline shopping list
python run.py --list-file shop.txt      # read list from a file
python run.py --portals zepto,instamart # restrict to specific portals
python run.py --pincode 110001          # override delivery pincode
python run.py --channel msedge          # use installed Edge instead of bundled Chromium
python run.py --channel chrome          # use installed Chrome
python run.py --review                  # ask for confirmation before each add-to-cart
python run.py --no-clear-cart           # don't empty existing carts before run
python run.py --headless                # run headless (only after first manual login)
python run.py --auto-close              # close browsers when done (default: keep open for checkout)
python run.py --debug-screenshots       # save a PNG of each search-results page (debugging)
```

> 💡 **Browsers stay open by default in headed mode** so you can verify the carts and complete checkout in the cheapest portal. Press **Enter in the terminal** when you're done to close them.

## Architecture

```
shopping list (text)
        │
        ▼
   list_parser  (LLM)   ──►  ShoppingItem[]
        │
        ▼
   orchestrator
        │
   ┌────┼────┬─────────────┐
   ▼    ▼    ▼             ▼
 Instamart  Zepto  BigBasket    (each is a PortalAdapter)
  search → match (LLM) → add-to-cart → read cart totals
        │
        ▼
   reporter ──► CLI table + reports/<timestamp>/index.html
```

## Project layout

```
src/
├── config.py                # env + constants
├── models.py                # pydantic data classes
├── llm/
│   ├── client.py            # GitHub Models (OpenAI-compatible) client
│   ├── cache.py             # disk cache for LLM calls
│   ├── parse_list.py        # text -> ShoppingItem[]
│   └── match_product.py     # ShoppingItem + candidates -> best match
├── browser/
│   ├── session.py           # Playwright persistent context per portal
│   ├── stealth.py           # navigator.webdriver, etc. patches
│   └── utils.py             # safe_click, wait_for_any, screenshot
├── portals/
│   ├── base.py              # PortalAdapter ABC
│   ├── instamart.py
│   ├── zepto.py
│   └── bigbasket.py
├── orchestrator.py
└── report.py                # rich CLI + Jinja2 HTML
```

## Updating selectors when sites change

Each adapter declares its selectors at the top of the file (search box, product card, add button, cart row, total row). When a site updates its layout, only that one constants block needs to change. See `src/portals/<portal>.py`.

## Running tests

```powershell
pytest
```

## Status

🚧 Under active construction — see the [phased plan](./plan.md) (kept in the session workspace, not in the repo).
