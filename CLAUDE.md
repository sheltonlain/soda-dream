# CLAUDE.md

Soda Dream: Django ordering app for a drink shop (customers order ahead, staff run a live board + POS, admins manage menu/slots). Class project (CIDM 3312). Local only, no deployment.

Source of truth: `prd/soda-dream.md` (requirements, data model, business rules) and `plans/soda-dream.md` (23 phases, Phase 20 removed; URLs, acceptance criteria). Read the relevant phase before building it. Files in `prototypes/` are UI references only; don't reuse their code.

## Tech stack

- Python, Django, SQLite; **uv** for everything (`uv add`, `uv run`), never pip.
- Tailwind CSS + DaisyUI via django-tailwind-cli; HTMX + django-htmx.
- Ruff (lint + format); pytest + pytest-django + factory_boy; Pillow; Stripe (test mode).
- `TIME_ZONE = "America/Chicago"`, `USE_TZ = True`.

## Architecture

- Settings package is `config`. Apps: `accounts`, `menu`, `orders`, `payments` (see the plan for which models go where). Use string model refs across apps to avoid circular imports.
- Custom `User` (AbstractUser + `role`: customer/employee/admin) must exist before the first migration. Only admins get `is_staff`.
- Where logic lives:
  - One-record rules → model methods. Multi-model workflows → service functions in one `transaction.atomic()`. Views stay thin.
  - Validation in model `clean()` + shared ModelForms (Django admin reuses them).
  - FBVs for workflow/HTMX pages; generic CBVs only for plain admin CRUD.
- Access control, three layers, all required:
  1. Shared role helper behind a decorator and mixin: logged out → login redirect, wrong role → 403.
  2. `visible_to(user)` querysets on orders, gift cards, points: not yours → 404.
  3. Models/services take the acting user and raise `PermissionDenied`.
- Role checks: `accounts.permissions` (`role_required` / `RoleRequiredMixin`, `STAFF_ROLES` / `ADMIN_ROLES`). `is_staff` and `is_superuser` are derived from `role` in `User.save()`; never set them directly.
- Cart = `Order` with status `cart` (one per user, DB constraint). The POS ticket is also a cart (`in_store`, one per employee). The default staff-facing manager hides carts.
- Status changes go only through the single status-change method (forward-only, writes `OrderStatusChange`).
- Snapshot prices, names, and totals onto order rows at placement. Receipts must never change.
- Ledgers: points balance + `PointsTransaction`, gift card balance + `GiftCardTransaction`. Always update both in the same transaction.
- Money: `Decimal` everywhere; amounts in cents only at the payment gateway boundary.
- Customer-owned data (orders, points, gift cards) hangs off `RewardsAccount` (keyed by phone), not `User`.
- Phones are stored as 10 digits: always pass input through `accounts.models.normalize_phone`.
- Points change only through `RewardsAccount.add_points` (updates balance + `PointsTransaction` together). Earning happens only in `Order.earn_points()`, called by `change_status` on `picked_up` (once per order, DB constraint).
- Rewards go on cart lines only through `OrderItem.apply_reward` / `remove_reward` (reward lines are quantity 1). Their points are spent only in `place_online_order`, after payment.
- Menu prices: `MenuItem.has_sizes` drinks get a price for every `Size.objects.drink_sizes()`; treats get one price in the hidden `Size.objects.one_size()`. Show sizes with `MenuItemSize.size_label` (blank for the one size).
- Menu items and add-ins are edited only on `/manage/`. Django admin ("Back office", django-unfold) shows them read-only; ModelAdmins inherit `unfold.admin` classes, not Django's.
- Sold out changes only through `set_sold_out(sold_out, user)` on `MenuItem` / `AddIn` (staff only). It's separate from `is_active` (archiving).
- Pause online orders only through `orders.services.pause_online_orders_today` (admin-only; folds today's later overrides into one 0-capacity override; never touches bookings). Slot overrides and store settings are edited on `/manage/` and in Django admin through the shared `SlotOverrideForm` / `StoreSettingsForm`.
- Main lists (menu, staff order history): plain form → query function with a sort whitelist → Paginator. State goes in URL params. The same view returns the full page or the results partial when `request.htmx`.
- HTMX history snapshots are off (`historyCacheSize: 0` in `base.html`): Back reloads the URL, so views must rebuild full state from URL params.

## Payments

- All Stripe calls go through one gateway module in `payments`. No Stripe objects or exceptions leave it, and tests use a fake gateway.
- Save checkout choices on the cart order, not in the session. Placing an order must be safe to run twice (reload, double-click) and must never charge for an order that can't be placed.
- After a card charge, place the order only through `orders.services.complete_card_payment` (verifies the payment, refunds if placement fails).
- With no Stripe keys, gift-card-only checkout must still work.
- At the counter any gift card with a balance works by code; online it must be claimed first.
- Webhooks and real SMS are out of scope on purpose (SMS prints to the console).

## Workflow

- TDD: tests first for model methods, services, query functions. View tests for access rules (redirect/403/404) and HTMX partials.
- Commit each plan phase as one whole commit ("Implement <feature> phase <N>"), not separate red/green commits.
- Before committing: `uv run pytest` and `uv run ruff check`.
- Secrets come from `.env`; keep `.env.example` committed with variable names only.
- `seed_demo` (built on the test factories) is extended in every phase so each phase can be demoed.
- `README.md` is the setup/demo guide: update its Demo section when `seed_demo` changes.
- `PROMPTS.md`: only append a session log when the user asks. Newest at the top, never edit old entries.
