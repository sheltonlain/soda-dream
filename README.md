# Soda Dream

An online ordering app for a drink-and-treat shop, built with Django for CIDM 3312. Customers order ahead and
pick up at a chosen 15-minute slot. Staff run a live order board and a point-of-sale screen. Admins manage the
menu, pickup slots, and store settings. Everything runs locally; there is no deployment.

- Requirements: [`prd/soda-dream.md`](prd/soda-dream.md)
- Build plan and acceptance criteria: [`plans/soda-dream.md`](plans/soda-dream.md)

## Tech stack

Python 3.13+, Django, SQLite, [uv](https://docs.astral.sh/uv/), Tailwind CSS + DaisyUI (django-tailwind-cli),
HTMX (django-htmx), django-unfold (Django admin theme), Stripe (test mode), pytest + factory_boy, Ruff.

## Setup

### 1. Install

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then from the project folder:

```bash
uv sync
```

This creates `.venv` and installs everything, dev tools included. Use `uv run …` for every command below.

### 2. Configure `.env`

Copy the example file and fill it in:

```bash
cp .env.example .env        # Windows PowerShell: Copy-Item .env.example .env
```

| Variable | What to put |
| --- | --- |
| `DJANGO_SECRET_KEY` | Any long random string. Generate one with the command below. |
| `DJANGO_DEBUG` | `true` for local use (serves uploaded photos and static files). |
| `DJANGO_ALLOWED_HOSTS` | Leave as `localhost,127.0.0.1`. |
| `STRIPE_PUBLISHABLE_KEY` | Optional. Your Stripe **test** publishable key (`pk_test_…`). See below. |
| `STRIPE_SECRET_KEY` | Optional. Your Stripe **test** secret key (`sk_test_…`). See below. |
| `DEMO_PASSWORD` | The password for the demo logins that `seed_demo` creates. Pick anything. |

Generate a secret key:

```bash
uv run python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

`.env` is ignored by git. Never commit real keys.

#### Getting free Stripe test keys (optional)

Card payments use Stripe in test mode. Test mode is free, needs no business details or bank account, and never
moves real money. Without keys, checkout still works when a gift card covers the whole order (the card section
shows "card payments unavailable").

1. Create a free account at <https://dashboard.stripe.com/register> and confirm your email. You can skip the
   "activate payments" business questions; they're only needed for live payments.
2. In the Dashboard, make sure you're in a **sandbox / test mode** (the banner at the top says so). New accounts
   start there.
3. Open **Developers → API keys** (<https://dashboard.stripe.com/test/apikeys>).
4. Copy the **Publishable key** (starts with `pk_test_`) into `STRIPE_PUBLISHABLE_KEY`.
5. Reveal and copy the **Secret key** (starts with `sk_test_`) into `STRIPE_SECRET_KEY`.
6. Restart the server so it reads the new `.env`.

Only use `pk_test_` / `sk_test_` keys here. The app has no webhooks, so nothing else needs setting up in Stripe.

### 3. Create the database

```bash
uv run python manage.py migrate
```

### 4. Load the demo data

```bash
uv run python manage.py seed_demo
```

This builds the whole demo shop (see [Demo](#demo)). It's safe to run again: it won't duplicate anything. To
wipe the shop data and start over:

```bash
uv run python manage.py seed_demo --reset
```

`--reset` deletes all orders, payments, gift cards, rewards accounts, menu data, store hours, and the demo logins,
then seeds again. If `DEMO_PASSWORD` is empty, the logins (and the orders that need them) are skipped with a
warning.

### 5. Run the app

```bash
uv run python manage.py tailwind runserver
```

This builds the Tailwind CSS, watches templates for changes, and starts Django at <http://127.0.0.1:8000/>.
(To build the CSS once and use the plain server instead: `uv run python manage.py tailwind build`, then
`uv run python manage.py runserver`.) The first run downloads the Tailwind CLI.

### 6. Run the tests and linter

```bash
uv run pytest
uv run ruff check
uv run ruff format --check
```

The tests use a fake payment gateway, so they need no Stripe keys or network.

## Demo

After `seed_demo`, log in at <http://127.0.0.1:8000/accounts/login/>. Every login's password is your
`DEMO_PASSWORD`.

| Username | Role | Try |
| --- | --- | --- |
| `customer` | Customer (Casey Customer, phone 806-555-0100, verified) | Menu, saved cart, checkout, Orders tracker and history, Rewards, Account gift cards |
| `employee` | Employee | Staff board (`/staff/board/`), order history (`/staff/orders/`), POS (`/staff/pos/`), sold-out toggles (`/staff/sold-out/`) |
| `admin` | Admin | Everything staff can do, plus `/manage/` (menu items, add-ins, slot overrides, pause button, settings) and Django admin (`/admin/`) |

### Walkthroughs

A quick tour of the main features for each account type, about 5 minutes each. For the live updates, use two
browser windows (one normal, one private) so you can stay logged in as a customer and as staff at the same time.

#### Customer (`customer`)

1. **Browse the menu** at `/`. Switch category tabs, search for "cherry", and sort by price. The filters stay in
   the URL, so Back and reload keep them. Sold-out items (Peach Sunrise, Lemon Cookie) show but can't be ordered.
2. **Customize a drink.** Open **Build Your Own Soda**, pick a size, and try adding it with no base: you must
   choose exactly one. Peach is sold out in Flavors. Add it to your cart.
3. **Edit the cart** at `/cart/`. The three saved items are already there. Change a quantity or edit a line's
   size and add-ins; the totals update in place.
4. **Check out** at `/checkout/`:
   - Pick a pickup slot. Slots fill up, respect the 15-minute lead time, and tomorrow's last hour is closed
     (the sample early-close override).
   - Under Rewards, apply **Free Treat** to the Sugar Cookie. Its price drops to $0 and the points are spent only
     once the order is placed.
   - Add gift card **`DEMO-2026-GIFT-0050`**. It covers the whole order, so you can place it with no card.
     (With Stripe keys, pay with **4242 4242 4242 4242** instead, or try the declined card
     **4000 0000 0000 0002**: nothing is charged and the cart stays.)
   - Place the order and see the receipt.
5. **Track orders** at `/orders/`. Today's Cherry Limeade order shows a live tracker. In the staff window, advance
   it on the board: the tracker moves along within 15 seconds. Below, the history has two pages, a status filter,
   and a cancelled order showing the staff's reason and its refund.
6. **Rewards** at `/rewards/`: your points balance, which rewards you can afford, progress toward the rest, and a
   points history linked to orders. Points are earned when an order is picked up.
7. **Gift card wallet** at `/account/`. Card `••••RD25` has a partly used balance; open its History. Click
   **Give away** to remove it from your wallet and show its code once to share. Add a card by code here too.
8. **Access rules:** visit `/staff/board/` or `/manage/` (403 Forbidden). Open one of your orders, then change
   the number in the URL to an order that isn't yours: 404.

To see a new customer sign up, log out and follow [Signing up a new customer](#signing-up-a-new-customer). Use
phone **806-555-0199** and the 60 points Riley earned at the counter show up on the new account's Rewards page.

#### Employee (`employee`)

1. **Live board** at `/staff/board/`. Orders sit in Placed, Preparing, and Ready columns and refresh every 10
   seconds. The colored edge shows urgency (amber, then red, for orders waiting too long); later and tomorrow's
   pickups wait in the collapsed **Upcoming** lane. Line notes such as "light ice" are highlighted.
2. **Move orders along.** Click a card's button (Start preparing, Mark ready, Picked up) to advance it. Statuses only move
   forward, and each change is logged. Advance Casey Customer's online order and watch the customer's tracker.
3. **Find and inspect.** Type a name, an order number, or phone **806-555-0199** in Find. Click a card to open the
   detail drawer with its lines, payments, and status timeline.
4. **Cancel with a refund.** In the drawer, open **Cancel order…**, enter a reason, and confirm. Online orders are
   paid by gift card, so the refund happens for real and the customer sees the reason on their order.
5. **Order history** at `/staff/orders/`. Filter by status, type (online / in store), and day; search by name,
   phone, or number; and sort by time, pickup time, total, or name. Open an order for its full detail.
6. **Ring up a walk-in** at `/staff/pos/`:
   - Tap items from Popular or a category tab. Drinks open a picker for size and add-ins; add a **+ Note** to a line.
   - Enter the customer's name, then look up phone **806-555-0199** (Riley Walker, 60 points). Reward buttons
     appear on eligible lines: use **Free Treat** on a cookie.
   - Apply gift card **`DEMO-COUN-TERC-ARD5`** ($5). The amount due drops.
   - Choose **Cash**, enter the amount received to see the change, or choose **Store terminal**. Then click
     **Send to board as Preparing**. The order shows up on the board.
7. **Sold out** at `/staff/sold-out/`. Toggle an item or add-in (say, Cherry Limeade). Refresh the customer menu:
   it now shows as sold out. Toggle it back.
8. **Access rules:** `/manage/` returns 403, and `/admin/` won't let an employee in.

#### Admin (`admin`)

Admins can use everything above (board, POS, history, sold out) plus:

1. **Menu items** at `/manage/menu-items/`. Create an item: pick a category, turn sizes on for a drink (a price for
   each size) or off for a treat (one price), choose which add-in groups it allows, and upload a photo. It shows
   on the customer menu right away. **Archive** an item to hide it without deleting its order history.
2. **Add-ins** at `/manage/add-ins/`. Add or edit add-ins and their prices, or archive one.
3. **Slot overrides** at `/manage/slot-overrides/`. See tomorrow's sample early close, then add your own (for
   example, a rush hour with fewer orders per slot). The customer's pickup slots change to match.
4. **Pause online orders.** Click **Pause online orders for the rest of today**. In the customer window, checkout
   now has no pickup slots left today; orders already placed are untouched. Delete the pause override to reopen.
5. **Store settings** at `/manage/settings/`: tax rate, pickup lead time, orders per slot, and the board's Upcoming
   window. Change the tax rate and the cart totals follow; placed orders keep their saved totals.
6. **Back office** at `/admin/` (Django admin). Browse orders, payments and refunds, gift cards, users and
   rewards accounts, store hours, and reward items. Menu items and add-ins are read-only here; they're edited on
   `/manage/`.

### What the demo shop contains

- **Menu:** 16 items in 5 categories, including Build Your Own (pick exactly one base) and a few sold-out items and
  add-ins. Items have no photos until an admin uploads one on `/manage/menu-items/`.
- **Store:** open every day (7 am–9 pm, Sunday 10 am–6 pm), 8.25% tax, 15-minute lead time. Tomorrow closes an
  hour early through a sample slot override.
- **Today's orders in every status:** Placed, Preparing, and Ready orders on the staff board (with amber and red
  urgency, plus two in the Upcoming lane, one for tomorrow), and a few picked up or cancelled earlier today.
- **History:** three weeks of past orders for `customer` (two pages, one cancelled with a refund) and a week of
  orders from other regulars and walk-ins for the staff history page.
- **Rewards:** Free Treat (25 pts), Free Medium Drink (50 pts), Free Large Drink (100 pts). `customer` has enough
  points for the first two.
- **Saved cart:** `customer` starts with three items in their cart, ready for checkout.

### Paying at checkout

| Method | Details |
| --- | --- |
| Gift card (no Stripe keys needed) | Add code **`DEMO-2026-GIFT-0050`** ($50, unclaimed) at checkout. It covers the demo cart, so the card step is skipped. |
| Stripe test card | **4242 4242 4242 4242**, any future expiry date, any 3-digit CVC, any ZIP. Needs the Stripe keys above. |
| Declined test card | **4000 0000 0000 0002** shows that a declined card costs nothing and leaves the cart alone. |

### Other demo data

- **Partly used gift card:** `DEMO-WALL-ETCA-RD25` is already in `customer`'s wallet on `/account/` (try "Give away").
- **POS gift card:** `DEMO-COUN-TERC-ARD5` ($5, unclaimed). Apply it by code on the POS, then pay the rest in cash or
  on the terminal.
- **Walk-in rewards account:** phone **806-555-0199** (Riley Walker, 60 points, no online login). Look it up on the
  POS to redeem a reward, or sign up a new customer with this phone to see the points carry over.
- **House gift card:** `DEMO-HOUS-EORD-ERS1` pays for the seeded online orders, so staff can cancel them and see a
  real refund. It isn't in anyone's wallet.

### Signing up a new customer

Sign up at `/accounts/signup/`. SMS is simulated: the 6-digit verification code is **printed in the terminal
running the server**. Enter it on the verify page to finish signing up.

## Known gaps (deliberate)

- **SMS delivery is simulated.** The verification logic is real (hashed code, 10-minute expiry, 5 attempts, 60-second
  resend), but codes print to the console instead of being texted.
- **No Stripe webhooks** (a stretch goal). If a customer closes the tab after paying but before Stripe redirects
  back, the order isn't placed. Checkout choices are saved on the order and completion locks the order row, so a
  `payment_intent.succeeded` webhook could be added later without changing the checkout logic.
- **Customers can't change their phone number**; staff or an admin can update it. See Phase 20 in the plan.
- Local only: no hosting or deployment, and browser checks are manual (no Playwright tests).
