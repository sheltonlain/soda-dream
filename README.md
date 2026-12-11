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
