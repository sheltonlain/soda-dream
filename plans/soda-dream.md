# Plan: Soda Dream Online Ordering

> Source PRD: `prd/soda-dream.md` (PRD: Soda Dream Online Ordering, 2026-11-30)

## Architectural decisions

Durable decisions that apply across all phases:

- **Stack**: Python, Django, SQLite, uv; Tailwind CSS + DaisyUI via django-tailwind-cli; HTMX + django-htmx; Ruff; pytest + pytest-django + factory_boy; Pillow; Stripe (test mode). Time zone America/Chicago, timezone-aware datetimes.
- **Project layout**: settings in a `config` project package; four apps split by business area:
  - **accounts**: User, RewardsAccount, PointsTransaction; signup, phone verification, linking, the shared role-check helper (decorator + mixin).
  - **menu**: MenuCategory, MenuItem, Size, MenuItemSize, AddInCategory, AddIn, RewardItem; menu query function; sold-out toggles; admin menu pages.
  - **orders**: Order, OrderItem, OrderItemAddIn, OrderStatusChange, StoreHours, SlotOverride, StoreSettings; cart, checkout services, status changes, available slots, board, POS, staff order query function, admin slot/settings pages.
  - **payments**: Payment, GiftCard, GiftCardTransaction; the processor-neutral payment gateway module; gift card redeem, reload, claim, release.
  - Cross-app links that would create circular imports use string model references.
- **Custom User** (subclass of Django's abstract user, with a `role` field) exists before the first migration.
- **URLs** (app-namespaced: `accounts:`, `menu:`, `orders:`, `payments:`):
  - Customer: `/` (menu), `/menu/<slug>/` (customize item), `/cart/`, `/checkout/`, `/checkout/complete/` (payment return), `/orders/`, `/orders/<pk>/` (tracker / receipt), `/rewards/`, `/account/`, `/account/gift-cards/…`
  - Auth: `/accounts/signup/`, `/accounts/login/`, `/accounts/logout/`, `/accounts/verify-phone/`
  - Staff: `/staff/board/`, `/staff/orders/` (history), `/staff/orders/<pk>/` (detail drawer), `/staff/orders/<pk>/advance/`, `/staff/orders/<pk>/cancel/`, `/staff/pos/…`, `/staff/sold-out/`
  - Admin custom pages: `/manage/menu-items/…`, `/manage/add-ins/…`, `/manage/slot-overrides/…`, `/manage/settings/`
  - Django admin: `/admin/` (admins only)
- **Slugs vs pks**: MenuItem has a unique `slug`, generated from the name on create and never changed afterward; used only for the customer item page. Every other URL uses pks.
- **Auth / authorization** (three layers):
  1. Role-required decorator and mixin backed by one shared helper: logged-out → redirect to login; wrong role → 403.
  2. `visible_to(user)` queryset methods on orders, gift cards, and points: staff see all, customers see only records linked to their rewards account, anything else → 404.
  3. Model methods and services take the acting user and raise PermissionDenied.
  - Only admins have `is_staff` (Django admin access). Employees use the `/staff/` pages; admins can use `/staff/` and `/manage/`.
- **Models and relationships**: the 20 models and on-delete rules exactly as listed in the PRD's data model section (PROTECT + archive for menu/size/add-in/reward; CASCADE from Order to its lines; PROTECT on links to User; SET_NULL on RewardsAccount.user; at most one cart-status Order per user via DB constraint; custom manager hides carts from staff lists).
- **Code design**: one-record rules are model methods; multi-model workflows are service functions wrapped in one DB transaction; views stay thin. Class-based generic views for plain admin CRUD; function-based views for workflow and HTMX pages. Validation in model `clean()` and shared ModelForms (reused by Django admin).
- **Lists**: the customer menu and staff order history each use a plain Django form, a dedicated query function with a whitelisted sort, Django's Paginator, state in URL query params, and the same view returns the full page or the results partial for HTMX requests.
- **Payments**: all processor calls go through the gateway module (plain values in/out: cents, order ID, processor payment ID, small result object; refund status `succeeded` / `pending` / `failed`). Tests use a fake gateway. With no Stripe keys, gift-card-only checkout still works.
- **Demo data**: `seed_demo` management command (built on the test factories) starts in Phase 2 and is extended by each phase so every phase can be demoed. Secrets come from `.env`; `.env.example` is committed.
- **Testing**: tests first for model methods, services, and query functions; view tests for access rules (redirect / 403 / 404) and HTMX partials; templates checked by hand in the browser. Each phase is committed as one whole commit.

---

## Phase 1: Project skeleton, custom User, roles, login/logout

**User stories**: 8, 89

### What to build

A running Django project with the four apps, the custom User with a `role` field (customer default, employee, admin), and login/logout. The shared role helper protects a placeholder staff page and a placeholder manage page. Admins can open Django admin and promote a user's role there. Tooling is wired up: uv, Ruff, pytest with factories, Tailwind/DaisyUI build, HTMX, `.env` loading, and a base layout with the customer navbar shell.

### Acceptance criteria

- [x] Custom User exists in the first migration; `role` defaults to customer.
- [x] Users can log in and out; logged-out access to a protected page redirects to login.
- [x] A customer gets 403 on the staff placeholder; an employee gets 403 on the manage placeholder; an admin can open both.
- [x] Only admins have `is_staff`; an admin can change a user's role in Django admin.
- [x] `pytest` and `ruff check` pass; Tailwind builds; secrets read from `.env`, and `.env.example` lists variable names.

---

## Phase 2: Read-only menu browsing

**User stories**: 9, 10, 11, 12, 13, 14, 15, 16

### What to build

The customer menu at `/`: category tabs including "All" with per-tab match counts, search by name or description, sort by menu order / name / price, 12 cards per page, all state kept in the URL, and HTMX partial updates. Cards show photo, description, starting price, a category badge (All tab only), and sold-out items faded with a "Sold out" label. MenuCategory, MenuItem (with slug), Size, and MenuItemSize are managed through Django admin. `seed_demo` creates categories (including Build Your Own), sizes, items with prices, and some sold-out items.

### Acceptance criteria

- [x] Menu query function filters by category and search, applies only whitelisted sorts, excludes archived items, and is tested.
- [x] Tab counts reflect the current search.
- [x] Refresh and the back button restore search, tab, sort, and page.
- [x] HTMX requests return only the results partial; normal requests return the full page.
- [x] Sold-out items stay visible but faded and labeled; archived items and inactive categories don't appear.
- [x] Starting price is the lowest active size price.
- [x] `seed_demo` populates a browsable menu.

---

## Phase 3: Signup, phone verification, rewards account linking

**User stories**: 1, 2, 3, 4, 5

### What to build

Signup with name, email, password, and phone. A 6-digit code is "sent" through a small SMS module whose dev backend prints to the console. The code is stored hashed, expires in 10 minutes, allows 5 attempts, and can be resent after 60 seconds. On success, the user links to the existing RewardsAccount for that phone (keeping its points and cards) or a new one is created. Unverified users see a banner explaining they must verify before checking out.

### Acceptance criteria

- [x] Signup creates a customer-role user with an unverified phone and sends a code.
- [x] Correct code verifies and links to an existing walk-in RewardsAccount, or creates one; points on the existing account carry over.
- [x] Wrong codes count attempts; after 5, or after 10 minutes, the code no longer works.
- [x] Resend is blocked for 60 seconds and issues a new code.
- [x] A RewardsAccount already linked to another user can't be claimed.
- [x] Unverified users see the verify banner on every customer page.
- [x] Verification and linking run in one transaction and are tested as a service.

---

## Phase 4: Cart with sizes

**User stories**: 17, 22, 23, 24

### What to build

The item page at `/menu/<slug>/` lets a logged-in customer pick a size and quantity and add the item to their cart. The cart is an Order with status cart (one per user, enforced by a DB constraint) and persists across visits and after hours. After adding, a short confirmation with a "View cart" link appears. The cart page lets customers change quantity, edit a line, or remove it. Sold-out items can't be added; the server re-checks on every add.

### Acceptance criteria

- [x] Adding an item creates the cart if none exists; a second cart for the same user is impossible at the DB level.
- [x] Line price = size price × quantity, and the cart subtotal is calculated by a tested model method.
- [x] Sold-out or archived items are rejected server-side even if the form is submitted directly.
- [x] Editing, changing quantity, and removing lines work via HTMX.
- [x] The cart survives logout/login.
- [x] Logged-out users are sent to login when adding; carts don't appear in staff lists.

---

## Phase 5: Add-ins and Build Your Own

**User stories**: 18, 19, 20, 21, 25

### What to build

AddInCategory (with min/max choices) and AddIn (flat price, sold-out flag). Each MenuItem allows a set of add-in categories, and the item page shows only those add-ins, with quantities (extra pumps) and sold-out add-ins disabled. Build Your Own items require exactly one base and any number of flavors. Cart lines store add-ins through OrderItemAddIn (quantity, price and name at purchase) and show them as small text with prices under each line.

### Acceptance criteria

- [x] Server-side validation rejects add-ins from categories the item doesn't allow, violations of a category's min/max, and sold-out add-ins.
- [x] Build Your Own with zero or two bases is rejected; with one base and any flavors it's accepted.
- [x] Line price = (size price + add-in prices × quantities) × line quantity, tested.
- [x] Editing a cart line re-validates its add-ins.
- [x] Add-ins appear as small text with quantity and price under each cart line.
- [x] `seed_demo` adds add-in categories (including Bases) and add-ins.

---

## Phase 6: Staff sold-out toggles

**User stories**: 79

### What to build

A staff page at `/staff/sold-out/` listing menu items and add-ins, with a one-tap toggle (HTMX) to mark each sold out or back in stock. Employees and admins can use it; customers can't.

### Acceptance criteria

- [x] Employees and admins can toggle items and add-ins; customers get 403, logged-out users are redirected.
- [x] A toggled-off item immediately shows as sold out on the customer menu and can't be added.
- [x] A toggled-off add-in shows as unavailable on item pages and is rejected server-side.
- [x] Sold out is independent of archiving.

---

## Phase 7: Checkout page, pickup slots, and totals

**User stories**: 26, 27, 28, 29, 34

### What to build

The single-column checkout page at `/checkout/` with HTMX sections: pickup time → editable cart → (placeholder for rewards and gift card) → totals → (payment placeholder). StoreHours, StoreSettings (single row: tax rate, minimum lead time, upcoming window, default capacity), and SlotOverride (model and Django admin only for now) are added. Available slots are 15-minute slots for today and tomorrow (nothing further ahead), built from each day's StoreHours and adjusted by overrides; today's start at least the lead time from now (rounded up), and tomorrow's start at opening. The pickup section groups them under "Today" and "Tomorrow" headings. Only placed/preparing/ready orders count toward capacity; full slots are hidden and nearly full ones show "1 left". If neither day has a slot left, checkout says so and when ordering reopens. The chosen pickup time is saved on the cart order as it's picked. Totals show subtotal, tax (8.25% on subtotal minus discounts), and total, and update as choices change.

### Acceptance criteria

- [x] Slot function is tested for lead time and rounding, capacity counting (cart and cancelled excluded), full/"1 left", overrides that reduce, close (0), and extend hours.
- [x] Unverified customers can view but not proceed past checkout.
- [x] Choosing a pickup time saves it on the cart order; a slot that's no longer valid is cleared with a message.
- [x] After hours, the page offers tomorrow's slots from opening; with no slots today or tomorrow, it shows the reopen time instead.
- [x] Totals are calculated by a tested model method and refresh via HTMX.
- [x] `seed_demo` creates StoreHours and StoreSettings.

---

## Phase 8: Gift-card-only order placement

**User stories**: 32, 33, 36, 39, 40, 91

### What to build

The first end-to-end order. GiftCard (code, balance, active flag, optional owner RewardsAccount), GiftCardTransaction ledger, and Payment are added. At checkout a customer can add a gift card code (claiming an unowned card to their account) and choose a saved card; the choice is saved on the cart order. When the gift card covers the whole total, the card step is skipped and the place-online-order service runs: it locks the cart order row (`select_for_update()`), re-checks sold-out items, slot capacity, and gift card balance, then writes the gift card redemption, Payment, snapshot totals, and the placed status change in one transaction. The confirmation page shows order number, pickup time, and payment breakdown, and refreshing it never places the order twice.

### Acceptance criteria

- [x] Claiming an unowned card saves it to the customer's account; a card owned by another account can't be claimed.
- [x] Gift card balance and ledger always change together; a card hits inactive at $0.
- [x] Placing an order snapshots prices, names, and totals; receipts don't change if menu prices change later.
- [x] If an item sold out or the slot filled in the meantime, nothing is charged and the customer sees a clear message.
- [x] Calling completion twice (reload, double-click) places one order; the second call shows the existing order.
- [x] Checkout works with no Stripe keys configured when the gift card covers the total; the card section shows a "card payments unavailable" message.
- [x] Customer navbar has a working Cart link; the cart is empty after placement.
- [x] `seed_demo` creates an unclaimed gift card with enough balance for a demo order.

---

## Phase 9: Stripe card payment

**User stories**: 35, 37, 38

### What to build

The processor-neutral gateway module and the Stripe Payment Element on the checkout page. Clicking Pay re-validates the cart and creates or updates a PaymentIntent for the amount left after the gift card. The return URL at `/checkout/complete/` verifies server-side that the PaymentIntent succeeded, the amount matches, and it belongs to this cart, then runs the same place-online-order service. Points and gift card balance are only charged after the card is approved. If placement fails after the card was charged, the card is refunded automatically and the customer sees a message.

### Acceptance criteria

- [x] No Stripe objects, exceptions, or non-payment IDs leave the gateway module; tests use a fake gateway.
- [x] Mixed gift card + card payment writes two Payment rows that add up to the order total.
- [x] A declined card leaves the cart, gift card balance, and points untouched.
- [x] A mismatched amount or a PaymentIntent for a different cart is rejected.
- [x] A sold-out item or full slot discovered after the charge triggers an automatic refund and a clear message.
- [x] A repeated return-URL hit for the same PaymentIntent does not place a second order (existing Payment with the same processor ID is a secondary check).
- [x] Manual browser check with Stripe test card succeeds.

---

## Phase 10: Staff live board (basics)

**User stories**: 52, 53, 57, 58, 59, 64

### What to build

The staff board at `/staff/board/` with Placed, Preparing, and Ready columns, refreshing every 10 seconds via HTMX polling (paused while staff are typing, filters preserved). New orders show a "NEW" badge. Each card has a one-tap button to advance to the next status; every change goes through the single status-change method that writes an OrderStatusChange and allows forward moves only. A Find order box filters by name, phone, or order number. Opening a card shows a detail drawer (items, add-ins, notes, rewards, payments, status timeline).

### Acceptance criteria

- [x] Status-change method is tested: forward-only, staff-only (PermissionDenied for customers), records from/to/changed-by/timestamp.
- [x] Advancing from Ready to picked_up removes the card from the board.
- [x] Polling doesn't reset the Find box or jump while typing.
- [x] Find matches name, phone, and order number.
- [x] Customers get 403 on the board, drawer, and advance URLs.
- [x] `seed_demo` creates today's orders in each board column.

---

## Phase 11: Board urgency, Upcoming lane, Ready timers

**User stories**: 54, 55, 56

### What to build

Urgency on each board card, from a tested model method: amber when due within 10 minutes or a walk-in has waited more than 5 minutes; red when late, a walk-in has waited more than 10 minutes, or an order has sat in Ready more than 10 minutes. Cards show "due in X min", "X min late", or "waiting X min". Placed orders with pickup beyond the upcoming window (from StoreSettings), including tomorrow's orders, sit in a collapsed Upcoming lane, and tomorrow's cards show their day. Ready cards show how long they've been waiting.

### Acceptance criteria

- [x] Urgency method is tested at each threshold boundary for online, in-store, and Ready orders.
- [x] Orders beyond the upcoming window appear only in the collapsed Upcoming lane and move into Placed as their time approaches.
- [x] Ready cards show waiting time based on when they entered Ready.
- [x] Colors and labels update on each poll.

---

## Phase 12: Customer order tracking and history

**User stories**: 41, 42, 43, 51

### What to build

The customer Orders page at `/orders/`: a live tracker for the current order (Placed → Preparing → Ready → Picked up) that polls every 15 seconds and stops when finished, plus a paginated list of past orders with a status filter. `/orders/<pk>/` shows a receipt with items, add-ins, totals, payments, and (once cancellation exists) cancel reason and refunds. `visible_to(user)` limits everything to the customer's own rewards account, including in-store orders linked to it.

### Acceptance criteria

- [x] `visible_to` is tested: staff see all, customers only their own, others 404.
- [x] A customer opening another customer's order gets 404.
- [x] Tracker stops polling once the order is picked up or cancelled.
- [x] In-store orders linked to the customer's rewards account appear in their history.
- [x] Status filter and pagination work and are kept in the URL.

---

## Phase 13: Earning points and the Rewards page

**User stories**: 44, 45, 46, 47

### What to build

When an order moves to picked_up, 1 point per dollar of the pre-tax amount after discounts is posted once, writing a PointsTransaction and updating the saved balance together. The Rewards navbar button shows the balance. `/rewards/` shows the balance, active reward items (affordable ones highlighted, progress toward the rest), and the full points history. RewardItem is added (managed in Django admin).

### Acceptance criteria

- [x] Points post exactly once per order at pickup; re-running pickup logic doesn't double-post.
- [x] Points are calculated on subtotal minus discounts, before tax, and tested.
- [x] Balance and ledger always change in the same transaction.
- [x] Orders with no rewards account earn nothing and don't error.
- [x] Navbar shows the current balance for verified customers.
- [x] `visible_to` applies to points history.
- [x] `seed_demo` creates reward items and a walk-in-only rewards account with points.

---

## Phase 14: Redeeming rewards online

**User stories**: 30, 31

### What to build

At checkout, customers can apply a reward to an eligible cart line. Eligibility: the line's item is in one of the reward's categories and matches its size if set. A reward line's base price is $0; on a reward drink the 3 cheapest add-in units are free (extra pumps count separately, Bases don't count), recorded as free quantity. The reward and points spent are saved on the line. Points are deducted when the order is placed, inside the place-online-order transaction, and re-checked there. Editing a line re-checks eligibility and removes the reward if it no longer qualifies.

### Acceptance criteria

- [x] Eligibility is tested for category, size, and inactive rewards.
- [x] Free add-in calculation is tested: cheapest units first, quantity counted, Bases excluded, units past the limit charged.
- [x] Discount total and tax update correctly with a reward applied.
- [x] Customers can't apply a reward they can't afford or spend another account's points (PermissionDenied).
- [x] Points are deducted only after payment succeeds and placement completes; a failed card costs no points.
- [x] Receipt shows free add-ins as "(free)".

---

## Phase 15: Staff cancel with automatic refunds

**User stories**: 60, 61, 62

### What to build

Cancel lives inside the detail drawer and requires a reason. The cancel service checks permission, active status, and reason; refunds card payments through the gateway first (`succeeded` or `pending` continue; `failed` stops with nothing changed). Then, in one transaction, it restores spent points, restores gift card balance (reactivating the card), writes negative Payment rows for each payment, and records the cancelled status with its reason. The drawer tells the employee how much cash or terminal money to return. Customer receipts show the cancel reason and refunds.

### Acceptance criteria

- [x] Cancel without a reason is rejected; customers can't cancel (403 / PermissionDenied).
- [x] After cancel, the order's payments sum to $0, points and gift card balances are restored with ledger rows.
- [x] A failed card refund leaves the order, points, gift card, and payments unchanged.
- [x] A pending refund is accepted and cancellation proceeds.
- [x] Cancelled orders can't be cancelled or advanced again.
- [x] The drawer shows the cash/terminal amount to return.

---

## Phase 16: Staff order history list

**User stories**: 63

### What to build

The staff "main list" at `/staff/orders/`: search (name, phone, order number), filters for status, order type, and day, whitelisted sorts, and pagination, all kept in the URL with HTMX partial updates. Rows open the same detail drawer used on the board. Carts never appear.

### Acceptance criteria

- [x] Staff order query function is tested for each filter, search field, and sort, and ignores non-whitelisted sorts.
- [x] Carts are excluded.
- [x] HTMX requests return the results partial; refresh/back restore state.
- [x] Customers get 403.

---

## Phase 17: POS ticket with cash or terminal payment

**User stories**: 65, 66, 67, 68, 69, 73, 75, 76, 77, 78

### What to build

The POS at `/staff/pos/`: item buttons on the left (Popular tab first, item search, Build Your Own) and a live ticket on the right. The ticket is a draft Order (status cart, type in-store, placed-by the employee; one per employee) using the same pricing and validation as online orders. Food goes straight onto the ticket; drinks open a size and add-in picker. Tapping a line edits it; lines take an optional note (up to 60 characters). The employee enters the customer's name and records cash (amount received, change due; only the order's share stored) or a store-terminal card. Send is disabled until payments cover the total. Sending calls the create-in-store-order service, which puts the order straight into Preparing, and shows a large completion screen with change due and the customer's name. Clearing a ticket with items asks for confirmation.

### Acceptance criteria

- [x] Each employee has at most one draft; drafts never appear on the board or history.
- [x] Shared payment rule (payments add up to the order total) is tested and enforced server-side, not just by the disabled button.
- [x] In-store orders start in Preparing with a recorded status change.
- [x] Cash change due is correct; only the order total is stored as the cash Payment.
- [x] Line notes over 60 characters are rejected.
- [x] Sold-out items and add-ins can't be added.
- [x] Customers get 403.

---

## Phase 18: POS rewards and gift cards

**User stories**: 70, 71, 72, 74

### What to build

On the POS, the employee looks up a rewards account by phone, or creates one with just a phone number if none exists, and links it to the ticket. Before redeeming, a reminder asks them to confirm the customer's name. They can redeem a reward on an eligible ticket line (same eligibility and free add-in rules as online), recording the employee as created-by. They can apply a gift card by code (redeemed for real on Send) and then cover the rest with cash or terminal.

### Acceptance criteria

- [x] Phone lookup finds an existing account or offers to create one; created accounts have no linked user.
- [x] Redemption writes a PointsTransaction with the employee as created-by and is deducted on Send.
- [x] Ineligible lines can't take a reward.
- [x] Unclaimed and claimed gift cards work by code; balance and ledger update together on Send.
- [x] Gift card + cash and gift card + terminal combinations satisfy the payment-total rule.
- [x] The linked rewards account earns points when the order is picked up.

---

## Phase 19: Customer gift card wallet

**User stories**: 48, 49, 50

### What to build

The gift cards section of `/account/` (under `/account/gift-cards/…`): each card with balance and transaction history; $0 cards hidden automatically; an add-code form (same claim rule as checkout); and "give away" for a partly used card, which clears its owner (release ledger entry) and shows the code once so a friend can claim it.

### Acceptance criteria

- [x] Only the customer's own active cards are listed (`visible_to`); others 404.
- [x] $0 cards are hidden and can't be released.
- [x] Releasing clears the owner, writes a release transaction, and shows the code once.
- [x] A released card can be claimed by another customer.

---

## Phase 20: Change phone number (removed)

**Removed on 2026-12-10.** Customers changing their own phone number is now out of scope, so this phase won't be built. User stories 6 and 7 are dropped, and `/account/phone/` won't exist. The phone stays fixed after signup verification. The later phases keep their numbers (21–23) so existing references to them still work.

**Why it was removed:**

> After some consideration, I decided that customers should not be able to change their own phone numbers. We run into the issue of customers trying to change their number to one that is already associated with an account. In a real world scenario, this would be convenient for customers, but for the scope of this project, I feel that it is an unnecessary extra step. In the theorhetical real world, this is a small shop, so the customer could easily be assisted by calling the shop or walking in. Our admin could easily update their information. If the shop grew, then we could start changing phone numbers online and implement email verification as well

---

## Phase 21: Admin menu management

**User stories**: 80, 81, 82, 88

### What to build

Custom admin pages under `/manage/menu-items/` and `/manage/add-ins/`: create and edit menu items with photo, category, description, a sizes-and-prices formset, allowed add-in categories, and a popular flag; archive items (items that have ever been ordered can't be deleted, only archived). Manage add-ins and their prices the same way. Sizes, menu categories, add-in categories, reward items, store hours, and user roles stay in Django admin, sharing the same ModelForms and `clean()` rules. Restyle Django admin with django-unfold so it matches the site (direction chosen in `prototypes/admin-style.html`, variant 2).

### Acceptance criteria

- [x] Only admins can reach `/manage/` pages; employees get 403.
- [x] Deleting an ordered item fails with PROTECT and the UI offers archive instead; never-ordered items can be deleted.
- [x] Archived items disappear from the menu and POS but remain on past receipts.
- [x] Sizes formset requires at least one size; slug is generated on create and unchanged on rename.
- [x] Photo upload works and displays on the menu.

---

## Phase 22: Admin slot overrides, pause button, store settings

**User stories**: 83, 84, 85, 86, 87

### What to build

Custom pages at `/manage/slot-overrides/` to create and delete overrides (date, time window, capacity with 0 = closed, reason, created-by), and a one-click "Pause online orders for the rest of today" button that creates a closing override from now to close. Overlapping overrides are rejected on save. Existing bookings are kept. `/manage/settings/` edits tax rate, minimum lead time, upcoming window, and default slot capacity.

### Acceptance criteria

- [x] Overlap validation is tested in model `clean()` and enforced in both the custom page and Django admin.
- [x] Pause creates a 0-capacity override from now to closing; checkout immediately shows ordering closed.
- [x] Orders already booked in an affected slot stay intact.
- [x] Settings changes affect new orders only; old receipts keep their snapshotted tax.
- [x] Only admins can access these pages.

---

## Phase 23: Final demo seed and README

**User stories**: 90

### What to build

Finish `seed_demo`: a full menu (including Build Your Own and sold-out items), rewards, store hours, settings, admin/employee/customer logins (demo password from the environment), today's orders in every status, a walk-in-only rewards account, and an unclaimed gift card, with a reset option. The README gains a Demo section with the logins, the Stripe test card, the seeded gift card code, and notes that SMS delivery is simulated and webhooks are a deliberate stretch goal.

### Acceptance criteria

- [ ] On a fresh database, one command produces a shop where every workflow in this plan can be tried.
- [ ] Reset clears and re-seeds without errors; running twice without reset doesn't duplicate data.
- [ ] Demo password comes from the environment; no secrets are committed.
- [ ] README Demo section lists logins, the Stripe test card, the seeded gift card, and the documented gaps. Steps to install, configure, migrate, load sample data, run the application, and run tests. Include demonstration account access.

