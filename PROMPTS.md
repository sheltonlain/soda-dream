# PROMPTS.md — AI Usage Log

This file is the record of AI use on this codebase. At the end of every
agent session, direct the agent to write the session log with this prompt:

> Append a session log to PROMPTS.md at the repo root, under today's date,
> newest entry at the top. Record every prompt I gave you this session, in
> order, including any corrections. End the entry with a short summary:
> the outcome, any places where I deviated from a recommended answer or
> asked follow-up questions, and anything that went sideways.

Two rules:

- Entries are added only by that prompt, never unprompted.
- New entries go at the top. Never rewrite or delete an old entry — the
  log is part of your work, and an honest log of a session that went
  sideways is worth more than a tidy one.

Each entry has this shape:

    ## YYYY-MM-DD — <one-line summary>

    ### Prompts
    1. ...

    ### Summary
    - **Outcome:** what was built and what was kept
    - **Deviations:** recommendations overridden, follow-up questions asked
    - **Sideways:** failures, wrong turns, and how they were caught

## 2026-12-11 — README demo walkthroughs for each account type

### Prompts
1. Update the README to have a demo walkthrough for each different account type. We want to quickly showcase all of the major features we have built across account types.
2. Update PROMPTS.md, commit, and push

### Summary
- **Outcome:** Added a "Walkthroughs" section to `README.md` under the demo logins table, with numbered steps for
  `customer` (menu, Build Your Own, cart, checkout with reward and gift card, live tracker, rewards, wallet, access
  rules, sign-up with the walk-in phone), `employee` (live board, advancing, Find, drawer, cancel with refund, order
  history, a full POS sale, sold-out toggles, access rules), and `admin` (menu items, add-ins, slot overrides, pause
  button, store settings, Django admin). Steps use the codes, phones, and orders `seed_demo` creates. No code changes.
- **Deviations:** None; no follow-up questions were asked.
- **Sideways:** The first draft had wrong board button labels ("Start", "Ready") and suggested `/orders/1/` as
  someone else's order (it could be the customer's own); both were caught by checking the code and fixed. The
  walkthrough was checked against templates, URLs, and seed data, not clicked through in a browser.

## 2026-12-10 — Implemented phase 23: final demo seed and README

### Prompts
1. /implement @prd/soda-dream.md @plans/soda-dream.md Implement hase 23
2. Yes. Please also add instructions for obtaining free API keys from Stripe.
3. Everything checks out
4. Yes to all

### Summary
- **Outcome:** Most of `seed_demo` already met the phase, so the gaps were filled: a `TODAY_FINISHED` list adds
  orders from earlier today (an online pickup, a walk-in pickup, and an online cancel refunded to the house gift
  card), so today has every status. Their times are clamped to today when seeding just after midnight. The board
  seed test now checks every status today and that payments add up. A new `README.md` covers install (uv), `.env`
  (secret key generation), free Stripe test keys step by step, migrate, `seed_demo` / `--reset`, running with
  Tailwind, tests and Ruff, plus a Demo section (logins, test cards, every seeded gift card, walk-in phone,
  console SMS codes) and the deliberate gaps. A fresh throwaway database was migrated and seeded, rerun, and
  reset (36 orders each time, every status). 468 tests pass; all four acceptance criteria are ticked; CLAUDE.md
  gained one line about keeping the README's Demo section in step with `seed_demo`.
- **Deviations:** No TDD behaviors were selected (seed data and documentation have no good candidates); the user
  approved building it normally. The user added the Stripe key instructions to the README scope.
- **Sideways:** A first attempt to check URLs used a guessed name (`orders:board`) that doesn't exist; it was
  redone by resolving the actual paths. Ruff flagged one docstring over 120 characters, which was wrapped.

## 2026-12-10 — Implemented phase 22: admin slot overrides, pause button, store settings

### Prompts
1. /implement @prd/soda-dream.md @plans/soda-dream.md Implement phase 22
2. yes, go ahead
3. yes, go ahead
4. yes, go ahead
5. yes
6. yes
7. yes
8. yes, confirmed
9. yes to both

### Summary
- **Outcome:** `pause_online_orders_today(by, now)` in `orders/services.py` (admin-only) adds one 0-capacity
  override from the current slot (or opening) to the end of today, trims an override in progress, deletes today's
  later overrides (so an "open late" window is covered too), never touches bookings, and refuses when nothing is
  left today. Admin pages in `orders/manage_views.py`: `/manage/slot-overrides/` (list with bookings kept, pause
  button or "closed right now" banner, create, delete) and `/manage/settings/`. `SlotOverrideForm` and
  `StoreSettingsForm` are shared with Django admin, so overlaps are rejected in both by `SlotOverride.clean()`.
  `SlotOverride.booked_orders()` counts kept bookings; `BOOKED_STATUSES` moved onto `Order`; `_floor_to_slot`
  became public. The manage field template gained date/time inputs (15-minute steps). `seed_demo` closes the last
  hour of tomorrow once per date. Three behaviors were built test-first (pause closes the rest of today but keeps
  tomorrow; pause folds existing overrides; only admins can pause). 468 tests pass; all five acceptance criteria
  are ticked; CLAUDE.md gained one line about pausing and the shared forms.
- **Deviations:** None from the recommendations. The design choices (pause deletes today's later overrides rather
  than refusing; pause covers today only, so checkout still offers tomorrow; already-closed days get a message)
  were approved up front. Checkout reuses the existing "No more pickup times today" note rather than saying
  "paused".
- **Sideways:** The first RED for behavior 1 was a `NotImplementedError`, not an assertion; the stub was changed
  to return an empty override. `strftime` with `%-d`/`%-I` doesn't work on Windows, so messages use Django's
  date formatting. Overlap validation already existed in `SlotOverride.clean()` but had no direct test; one was
  added during the acceptance check because the criterion asks for it. A `cd` in a Bash call moved the working
  directory into the templates folder for one step. Ruff flagged a fixture imported into a test module (F811);
  it was re-exported by assignment instead.

## 2026-12-10 — Implemented phase 21: admin menu management

### Prompts
1. /implement @prd/soda-dream.md @plans/soda-dream.md Implement phase 21
2. yes, go ahead with those three
3. yes, make it pass
4. yes, move on to behavior #3
5. yes, make it pass
6. yes, move on to behavior #1
7. yes, make it pass
8. yes, go ahead with the rest of the phase
9. The UI is weird for the dropdown under Size. Also, should treats have sizes as a requirement? Do our others? I
   don't think they do. I tried to add a cookie and I had to select a size. I think that all treats should be
   without a size, and all of the drinks should automatically have every size we offer. Also what is the display
   order box for? When I click arhive and restore the page should not jump to the top. Let's rename Django admin to
   something that makes more sense for this project.
10. (Answers to four questions) Per-item toggle for drink/treat; "relabel and default to beginning since they are
    new" for display order; "Back office" as the new name; view-only menu items in Django admin with a link to
    Manage.
11. yes, make them pass and hide the Regular radio
12. Let's make an easy way to get back to the main site from the Django admin. And yes to hiding the old regular
    sizes for treats. Everything passes.
13. everything passes, go ahead with the acceptance criteria
14. Yes to both

### Summary
- **Outcome:** Admin-only `/manage/menu-items/` and `/manage/add-ins/` pages (generic class-based views in
  `menu/manage_views.py`): lists that include archived items, create/edit, Archive/Restore that swaps just the row
  over HTMX, and a delete that catches `ProtectedError` and sends the admin to the edit page with "has been
  ordered… Archive it instead." Pricing was redesigned mid-phase: `MenuItem.has_sizes` (drinks get a required price
  for every `Size.objects.drink_sizes()`, treats get one price in a hidden `Size.objects.one_size()`, "Regular"),
  with a migration that marks the existing treats, and `MenuItemSize.size_label` hides "Regular" on the item page,
  POS picker, cart, checkout, receipts, board, and POS ticket. Display order became "Menu position", defaulting new
  items to first (`make_room_in_category` moves the others down). Django admin was restyled with django-unfold
  0.112.0 (supports Django 6.1), renamed "Back office", given links back to the site, and shows menu items and
  add-ins read-only with an "Edit on Manage page" link. Three behaviors were built test-first (delete refused for
  ordered items; drinks need every size's price / treats one price; an ordered item can't switch between sizes and
  one price). 447 tests pass; all five acceptance criteria are ticked.
- **Deviations:** The first build kept a size-dropdown formset ("at least one size", "can't remove an ordered
  size"). After the user's manual check, two approved TDD tests were rewritten and re-approved to match the new
  drink/treat pricing. The user picked a per-item "Has sizes" toggle over the recommended category setting, and
  "default to beginning" over the recommended "default to end" for new items' position. Criterion 4 still says
  "sizes formset"; it was ticked against the stricter replacement rule, and its wording was left for the user to
  decide. A pre-existing gap was noted but not fixed: receipts read the live item name, so renaming an item
  changes past receipts.
- **Sideways:** Two Bash commands ran a bare `python -`, which opened an interactive REPL and hung until stopped;
  later edits used `uv run python`. A heredoc saved a `×` in the Windows codepage, breaking test collection; it
  was rewritten as ASCII. The first admin "no sizes" test expected the shared message, but Django admin's
  `min_num` made the blank row required first; the test was changed to delete the last size instead. A
  stray debug loop in the field template and the DaisyUI 4 class `tabs-boxed` (the project uses DaisyUI 5) were
  caught while reviewing.

## 2026-12-10 — Implemented phase 19: customer gift card wallet

### Prompts
1. /implement @prd/soda-dream.md @plans/soda-dream.md Implement phase 19
2. yes, approved
3. Yes
4. yes
5. Go ahead
6. yes
7. go on
8. yes, go ahead
9. The display fot eh gift card given away box is wonky. How can we fix the UI? In step 6, when I tried to
   checkout, I got an error: That payment doesn't belong to this order.
10. manual checks passed, continue
11. are the claude updates necessary? but yes to prompts and the rest

### Summary
- **Outcome:** Three behaviors were built test-first: `GiftCard.release(account)` (clears the owner, writes a $0
  release ledger row, refuses $0 cards and cards the account doesn't own), the `/account/` wallet listing only the
  customer's own cards with money left (`visible_to(...).usable()`), and a 404 when giving away a card that isn't
  yours. Then, normally: the `/account/` page (profile with a "call or visit the shop to change your phone" note,
  wallet with per-card history), add-a-code (`POST /account/gift-cards/add/`, reusing `GiftCard.claim`), give away
  (`POST /account/gift-cards/<pk>/give-away/`, the full code shown once via a session key popped on the next account
  page load), the navbar Account link, and a partly used gift card in the demo customer's wallet from `seed_demo`.
  Gift card URLs live in a new `payments:` URL namespace. 411 tests pass; all four acceptance criteria are ticked.
- **Deviations:** The user asked whether a proposed CLAUDE.md line (gift card ownership changes only through
  `claim` / `release`) was necessary; Claude said no, since the existing Ledgers rule and the model methods already
  cover it, so CLAUDE.md was left unchanged. The order link was dropped from gift card history rows, because a
  claimed card's history can include the previous owner's orders.
- **Sideways:** The "given away" box used a DaisyUI `alert` with `flex-col`, but `.alert` is a column grid, so the
  lines sat side by side; it was rebuilt as a card with a Copy button. During manual checkout of the claimed card,
  the user got "That payment doesn't belong to this order" even though the Stripe PaymentIntent did belong to the
  cart: `complete_card_payment` checked ownership before checking whether the payment could be read, so a
  temporary read failure (no order id) was misreported. This was a Phase 9 bug; the check order was fixed and a
  test added. The underlying read failure wasn't reproduced. The user's charged-but-unplaced test cart was
  recovered by clicking Pay again. While restyling, a Python edit saved the template in the Windows codepage,
  breaking 7 view tests with a UnicodeDecodeError; it was repaired to UTF-8 and the other edited files were checked.

## 2026-12-10 — Removed phase 20 (customer phone change) from scope

### Prompts
1. @plans/soda-dream.md I've decided that the ability for customers to change their own phone numbers is out of
   scope. Let's remove phase 20. We need to document this change. Please make a note of it and leave a space for
   me to write why I decided to remove it in my own words.
2. Update PROMPTS.md and commit these changes, including @plans/soda-dream.md

### Summary
- **Outcome:** Phase 20 in the plan was replaced by a dated "removed" note with a placeholder for the user's
  reason, which the user then filled in themselves. Phases 21–23 kept their numbers, because code comments,
  `prototypes/admin-style.html`, and this log already refer to them. "Phone change" was dropped from the accounts
  app's duties and `/account/phone/` from the URL list. In the PRD, stories 6 and 7 are struck through but keep
  their numbers. Phone change was removed from the Solution, phone verification rules, and Account page text. It
  was added to Out of Scope, and a dated Further Notes entry points to the reason in the plan. CLAUDE.md now says
  "23 phases, Phase 20 removed". No code changed; no phone-change code existed yet.
- **Deviations:** None. Claude chose not to renumber later phases and to keep a single reason placeholder (in the
  plan) rather than one in each document.
- **Sideways:** None. `prototypes/customer-account.html` still mentions phone change in its header comment; it
  was left as is because prototypes are UI references only.

## 2026-12-10 — Implemented phase 18: POS rewards and gift cards

### Prompts
1. /implement @prd/soda-dream.md @plans/soda-dream.md Implement phase 18
2. go ahead
3. go ahead
4. go ahead
5. go ahead
6. go ahead
7. go ahead
8. go ahead
9. Is there a way that we can save the customer's name on a walk in account?
10. go ahead
11. Relist the entire manual verification for this phase
12. When I update the name or remove the accout, the name for the order does not update or go away. Some of the
    prices on the item cards on this page are not displaying correctly (cherry limeade specifically). Let's make it
    so that you can also add a note to any of the treats when they are added to the ticket. In step 26, the points
    balance still shows zero. Where is the clear ticket button for step 29? I cannot find it
13. they pass, move on to the acceptance criteria
14. Are the updates to CLAUDE necessary?
15. add just the gift card line
16. yes, update PROMPTS.md then commit and push

### Summary
- **Outcome:** The POS links a rewards account by phone. `accounts.services.find_rewards_account` /
  `create_rewards_account` are staff only, normalize the phone, and create walk-in accounts with no user. Linking
  goes through `Order.set_rewards_account`, which removes rewards from the ticket when the account changes.
  Ticket lines show only the rewards they qualify for, using `Order.reward_lines` (now shared with checkout).
  A name reminder shows on the account panel, and each reward button asks for confirmation. Gift cards go on by
  code with `Order.set_ticket_gift_card`: any card with a balance, claimed or not. The ticket shows the gift card
  amount and the amount due. `create_in_store_order` now re-checks ticket rewards against a locked points balance,
  redeems the gift card first, and takes cash or terminal only for the remainder (change worked out on that). It
  spends points with the employee as created-by, all in one transaction. The completion screen shows points
  redeemed, points left, and points to earn. Following the user's question, `RewardsAccount.name` was added
  (migration 0004) with `display_name`; the linked user's name wins. Staff can enter it on create or edit it on
  the panel. Send fills a blank name from the ticket and never overwrites an existing one. The ticket name follows
  the account name until staff type their own. After the browser check: any ticket line, treats included, takes a
  note through a note-only box, and Clear ticket is larger and shows once anything is on the ticket. The PRD data
  model and Further Notes record the name field. `seed_demo` names the walk-in "Riley Walker" and adds a $5
  counter gift card. CLAUDE.md gained one line on counter vs online gift card rules. TDD covered phone lookup or
  create, rewards spent on Send, and gift card plus cash or terminal on Send. 398 tests pass.
- **Deviations:** The user asked to save walk-in names, beyond the plan. Claude recommended an optional field,
  never overwritten automatically, with a dated PRD note, and the user approved it. The user asked for the full
  manual list to be relisted. Claude proposed two CLAUDE.md lines; when asked whether they were necessary, Claude
  said only the gift card rule earned its place, and the user kept just that line. A Phase 23 README criterion
  edit the user made in the plan was carried in this commit.
- **Sideways:** One view test asserted an HTML-escaped apostrophe that was literal template text; the assertion
  was fixed. In the browser: the ticket name didn't follow account renames or removal (fixed with a sync that
  leaves typed names alone). POS item prices showed raw database values like `$2.95000000000000` and `$2.5`, a
  Phase 17 bug fixed with `floatformat:2`. Treats had no quick way to take a note. The Clear button was hidden on
  an empty ticket and too small to find. The "points still zero" report wasn't a bug: the database showed that
  order still in Preparing (an earlier picked-up order had earned correctly), and advancing it fixed the balance.

## 2026-12-10 — Implemented phase 17: POS ticket with cash or terminal payment

### Prompts
1. /implement @prd/soda-dream.md @plans/soda-dream.md Implement phase 17
2. yes, approved
3. yes, approved
4. yes, move on to cycle 2
5. yes, approved
6. yes, move on to cycle 3
7. yes, approved
8. yes, go ahead with the rest of the phase
9. When I picked a drink, the ticket did not update. I had to refresh the page to get the drink to appear on the
   ticket. When I update the size, the same thing happpens. I don't see a clear ticket button. When we get the
   confirmation, can there also be a view board button next to new in store order? Also, let's make the quantity
   adders look more like the rest site with a number in the middle and a plus or minus beside it.
10. yes, manual checks passed
11. Are the claude lines necessary? But yes to the rest

### Summary
- **Outcome:** `/staff/pos/` (`orders:pos`, views in `orders/pos_views.py`) is the walk-in point of sale. Item
  buttons sit on the left: Popular tab first, search across categories, and sold-out items disabled. They come
  from `menu.queries.pos_tabs` / `pos_items`. The live ticket sits on the right. The ticket is an in-store cart
  from `Order.pos_draft_for` (staff only; the one-cart-per-user constraint makes it one per employee). Food
  (`MenuItem.needs_picker` false: one size, no add-in groups) goes straight on; drinks open a size/add-in/note
  picker; tapping a line edits it. `OrderItem.note` is new (migration 0008, 60 characters, checked in `add_item` /
  `change`) and shows on the board card, drawer, and receipt. The name for the order is saved on the draft as
  it's typed. Send runs `orders.services.create_in_store_order`: staff and own-ticket only, re-checks empty and
  sold-out lines, snapshots prices and totals, records cash or store-terminal payment, and goes straight to
  Preparing. Cash goes through `cash_change_due` (short cash rejected; only the order total is stored). Totals
  go through the shared `payments.models.ensure_payments_cover`. A big completion screen shows the name and the
  change due, with New in-store order and View board buttons. Clear asks to confirm. `seed_demo` gives two walk-in
  board orders line notes. TDD covered the payment rule, sending to Preparing with snapshots, and cash change.
  380 tests pass.
- **Deviations:** After the browser check the user asked for a more visible Clear button, a View board button on
  the completion screen, and quantity steppers matching the cart (− number +). Claude proposed two CLAUDE.md
  lines; the user asked whether they were necessary. Claude said neither was required (the second, about HTMX
  event timing, only optional), so CLAUDE.md was left unchanged.
- **Sideways:** In cycle 2 the first RED was a `DoesNotExist` (the staff manager hides carts), not an assertion
  failure; the test was changed to load the order with `all_objects` and assert the staff lists separately. Two
  view tests needed fixes: no draft existed before an invalid picker post, and an escaped apostrophe in the error
  text. In the browser, adding or editing a drink didn't update the ticket until a refresh: the "close picker"
  event fired on receipt, removing the form that sent the request, so htmx skipped the swap. Fixed by firing it
  after settle (`trigger_client_event(..., after="settle")`), with a test pinning the header. Clear was a faint
  button under the lines and was moved beside the ticket number.

## 2026-12-10 — Implemented phase 16: staff order history list

### Prompts
1. /implement @prd/soda-dream.md @plans/soda-dream.md implement phase 26
2. Yes I meant 16
3. Yes, go on
4. yes
5. go on
6. yes
7. yes
8. Since there is no RED, do not treat this as TDD. Add it as a regression test and move on
9. Everything works, but can we get a clear filters button? If you select a date, it's hard to undo it.
10. yes
11. No CLAUDE.md change, yes update PROMPTS.md, then commit and push

### Summary
- **Outcome:** `/staff/orders/` (`orders:staff_orders`) is the staff order history: a `StaffOrderFilterForm`
  (find, status, type, day, sort) feeds `orders.queries.staff_orders`, with a `STAFF_SORTS` whitelist (newest,
  oldest, pickup time, total both ways, customer name; anything else falls back to newest), 20 per page, state in
  the URL, and the results partial for HTMX. The day filter matches the day an order is *for* (pickup time, or
  ring-up time for walk-ins) using local-midnight bounds. Rows open the board's detail drawer with
  `?from=history`, so advance/cancel refresh the list instead of the board columns. A Clear button resets the
  filters but keeps the sort. Staff navbar gained an Orders link. `seed_demo` adds a week of past orders from
  regulars and walk-ins (two cancelled), with the regulars' setup factored into `seed_regulars()`. TDD covered
  the filters and the sort whitelist. 353 tests pass.
- **Deviations:** Asked for "phase 26", which doesn't exist; Claude asked and it was phase 16. The third TDD
  behavior (carts excluded) passed on first run because the default manager already hides carts; Claude showed it
  failing against `all_objects`, but the user ruled it isn't TDD without a real RED and kept it as a regression
  test. After the browser check the user asked for a Clear filters button, since an entered date was hard to undo.
- **Sideways:** The first view test passed the HTMX header as a query parameter instead of a header and failed;
  fixed. A past walk-in order for "Alex" would have earned points on the walk-in account and broken its 60-point
  seed test, so it was renamed to "Jamie". The first Clear-button test matched exact template whitespace and was
  rewritten to check the button tag. Known gap: if a coworker advances an order first, the history drawer's
  advance does nothing visible until it's reopened.

## 2026-12-10 — Implemented phase 15: staff cancel with automatic refunds

### Prompts
1. /implement @prd/soda-dream.md @plans/soda-dream.md Implement phase 15
2. yes
3. yes
4. explain the caveat more
5. yes, add the idempotency key
6. yes
7. go on
8. yes
9. when I type in spaces and press cancel, don't jump to the top of the page. Stay on the reason box. Otherwise all look good
10. yes, it works now
11. are those claude updates necessary? But yes to the rest

### Summary
- **Outcome:** `orders.services.cancel_order` checks staff, an active status, and a reason; refunds card payments
  through the gateway first (pending counts, failed stops with nothing changed); then in one transaction writes a
  negative Payment for every payment, refunds gift cards (new `GiftCard.refund`, reactivating a used-up card),
  returns redeemed points as an `adjust` row, and records the cancel via `change_status` (which now allows
  cancel from placed/preparing/ready and requires a reason). `gateway.refund` gained an optional idempotency key
  (one per payment), and the fake gateway now behaves like Stripe (keys replay, no over-refunds).
  `Order.money_to_hand_back` lists cash/terminal refunds. `POST /staff/orders/<pk>/cancel/` returns the drawer
  and reloads the board columns (`order-cancelled` event); the drawer has a collapsed reason form, refund rows,
  and a "give back" alert. `seed_demo` pays today's online orders with an unowned house gift card so they can be
  cancelled without Stripe, and adds a cancelled order to the demo customer's history. TDD covered the full
  refund, the failed refund, and the staff/reason guard. 340 tests pass.
- **Deviations:** Asked for more detail on the caveat about calling Stripe inside the transaction. Claude
  corrected its own earlier claim (`select_for_update` is a no-op on SQLite, so it doesn't stop a double-click
  refund) and found a real dead end: a retry after a rolled-back cancel would hit "already refunded" and never
  finish. The user approved adding an idempotency key. In manual testing the user asked that a rejected reason
  keep focus on the reason box instead of jumping to the top; fixed with `autofocus` on error. Asked whether the
  two proposed CLAUDE.md lines were necessary; Claude said no (docstring and seed comment cover them), so
  CLAUDE.md was left unchanged.
- **Sideways:** The first test fixture used a gift card that covered the whole total, so placement failed;
  fixed before RED. Cycles 2 and 3 passed on first run because cycle 1 already built the checks; mutation
  checks showed the failed-refund test is guarded by both refund-first ordering and the transaction, and the
  guard test catches dropping the up-front staff check (a customer would have triggered a real refund). Seeded
  online orders had made-up Stripe IDs that can't be refunded, which led to the house gift card. The seeded
  cancelled order was first created out of date order; merged into the oldest-first loop.

## 2026-12-10 — Implemented phase 14: redeeming rewards online

### Prompts
1. /implement @prd/soda-dream.md @plans/soda-dream.md Implement phase 14
2. yes, go ahead with all three
3. yes, make it pass
4. yes, move on to free add-ins
5. yes, make it pass
6. yes
7. yes, make it pass
8. yes, build the rest of the phase
9. manual checks pass, verify the acceptance criteria
10. are these updates to claude necessary? but yes to prompts

### Summary
- **Outcome:** `OrderItem` gained `reward_item` and `points_spent` (migration 0007). `RewardItem.is_eligible_for`
  checks active, category, and size. `OrderItem.assign_free_add_ins` makes the cheapest add-in units free up to
  the reward's limit, counting each pump and skipping required categories (Bases); `OrderItem.discount` is the
  base price plus free add-ins, and `Order.calculate_discount` sums it so tax is on what's left.
  `apply_reward` checks ownership (PermissionDenied), eligibility, and affordability (counting points already
  applied), and splits a multi-unit line so a reward line is always quantity 1; `remove_reward` undoes it, and
  editing a line re-checks the reward (removed with a warning if it no longer fits). `place_online_order` locks
  the rewards account, re-checks eligibility and balance, and writes the redeem rows in the placing
  transaction, so a declined card or failed re-check costs no points; checkout is also blocked when points ran
  short after applying. Checkout gained a Rewards section (HTMX, reloads cart and totals); cart, receipt, and
  staff drawer show the reward and "(free)" add-ins. TDD covered eligibility, free add-ins, and points spent at
  placement, all approved as proposed. 320 tests pass. No seed change: existing reward items and points cover
  the demo.
- **Deviations:** Approved the TDD list and the "Bases = required category" rule as proposed. Asked whether the
  two proposed CLAUDE.md lines were necessary; Claude recommended dropping the free add-in line (it's in the
  method's docstring) and keeping only the "rewards only through apply_reward, points spent at placement" rule.
- **Sideways:** One scripted edit failed because Python on Windows read the UTF-8 file as cp1252 and the `×`
  in a match string didn't match; nothing was written, earlier edits were checked for mangled characters (none),
  and the script was re-run with `PYTHONUTF8=1`. The first draft of the free add-in test had a garbled
  assertion, rewritten before RED was shown. Ruff caught one over-long docstring line.

## 2026-12-10 — Implemented phase 13: earning points and the Rewards page

### Prompts
1. /implement @prd/soda-dream.md @plans/soda-dream.md Implement phase 13
2. yes, approved
3. yes, approved
4. yes, move on to behavior 2
5. yes, approved
6. yes, move on to behavior 3
7. yes, approved
8. yes, go ahead
9. manual checks passed, verify the acceptance criteria
10. are both necessary for CLAUDE?
11. yes
12. yes, update PROMPTS.md then commit and push

### Summary
- **Outcome:** `PointsTransaction` gained an `order` link and an `earn_once_per_order` DB constraint.
  `Order.earn_points()` posts 1 point per whole dollar of the snapshotted subtotal minus discounts (before
  tax, rounded down) through `add_points`, called by `change_status` (now atomic) on `picked_up`; orders
  with no rewards account or under $1 earn nothing and write no row. Added `PointsTransaction.objects.visible_to`,
  the `RewardItem` model (Django admin), the `/rewards/` page (balance, affordable rewards highlighted,
  progress toward the rest, paginated points history), and the navbar points badge via a context processor.
  `accounts.urls` is now mounted at the root so `/rewards/` lives in the accounts app. `seed_demo` adds three
  reward items. TDD covered three behaviors (post once at pickup, subtotal minus discounts before tax,
  points `visible_to`); all approved as proposed, with rounding down confirmed. 299 tests pass.
- **Deviations:** Approved every proposal as given. Asked whether both proposed CLAUDE.md lines were needed;
  Claude kept only the earning rule (merged into the existing points line) and dropped the URL-mounting note
  as derivable from `config/urls.py`.
- **Sideways:** Cycle 1's first run failed with an AttributeError, not an assertion, so an empty
  `earn_points()` stub was added to get a real RED. Cycle 1's green step was kept to `int(subtotal)` on purpose
  so cycle 2 could fail first. Earning at pickup broke three seed tests: `--reset` deleted orders before the
  points rows that now protect them (reordered), and the demo customer's seeded history now earns points, so
  the balance assertion changed from a fixed 25 to 25 plus the ledger's earn rows. Existing local data needs
  `seed_demo --reset` for seeded history to show earned points.

## 2026-12-10 — Implemented phase 12: customer order tracking and history

### Prompts
1. /implement @prd/soda-dream.md @plans/soda-dream.md implement phase 12
2. approved, go ahead
3. approved, make it pass
4. yes, go to cycle 2
5. approved, make it pass
6. yes, go to cycle 3
7. approved, make it pass
8. yes, build the rest of the phase
9. what is the demo gift card code
10. manual checks pass, verify the acceptance criteria
11. are the claude updates necessary? But yes to the rest

### Summary
- **Outcome:** Added `Order.objects.visible_to(user)` (staff see all; customers only orders linked to their
  rewards account, including in-store ones), a `customer_orders` query with a status whitelist, and
  `Order.is_in_progress`. Built the customer Orders page (live trackers that poll every 15 s and stop once
  picked up or cancelled, plus a paginated history with a status filter kept in the URL), a receipt page
  with cancel reason and refund rows, a shared `_receipt.html` reused by the checkout confirmation, and the
  navbar Orders link. `seed_demo` now gives the demo customer an order on today's board and 12 past orders
  (two in-store). TDD covered three behaviors (visible_to, customer_orders filter, tracker stops polling);
  all approved as proposed. 282 tests pass.
- **Deviations:** Approved every proposal as given. Asked mid-check for the demo gift card code. Asked
  whether the proposed CLAUDE.md line was necessary; Claude said no (visible_to is already covered, and the
  seed detail is in a code comment), so CLAUDE.md was left unchanged.
- **Sideways:** The cancelled tracker's first wording ("This order was cancelled.") failed the approved
  cycle 3 test, which checks for the "Cancelled" label; the template was reworded, not the test. A new
  pagination test expected page 2 in the wrong order and was fixed. An empty-state placeholder in the order
  list was a hack and was replaced with a status label from the view. Seeding failed on the one-cart-per-user
  constraint because the demo customer keeps a saved cart; seeded orders are now created in their first
  status with that change recorded directly. Seeded history first got order numbers in reverse date order;
  it's now built oldest first. Claude first reported 210 tests; the real count was 282. The PROMPTS.md edit
  failed on a whitespace mismatch while the phase commit ran in the same step, so this entry went in a
  follow-up commit.

## 2026-12-10 — Implemented phase 11: board urgency, Upcoming lane, Ready timers

### Prompts
1. /implement @prd/soda-dream.md @plans/soda-dream.md Implement phase 11
2. yes, go ahead
3. yes, go ahead
4. yes, go ahead
5. yes, go ahead
6. yes, go ahead
7. yes, go ahead
8. yes, go ahead
9. yes, verified, go ahead
10. is the update to Claude necessary? but yes to the rest

### Summary
- **Outcome:** Added `Order.urgency(now)` (amber/red levels and "due in / late / waiting" labels at the PRD
  thresholds), `Order.is_upcoming(now, window)` with the window from StoreSettings, a collapsed Upcoming lane
  that stays open across polls and opens when Find matches, Ready timers from the Ready status change, a color
  legend, and seed orders covering every color plus today/tomorrow Upcoming orders. TDD covered three
  behaviors (urgency thresholds, Upcoming split, Ready waiting time); all approved as proposed. 269 tests pass.
- **Deviations:** Approved every proposal as given. Asked whether the proposed CLAUDE.md line was necessary;
  Claude said no (board-only detail, discoverable in code), so CLAUDE.md was left unchanged.
- **Sideways:** Behavior 1 was tested with three test functions (online, walk-in, Ready) instead of one,
  noted when presented. The Upcoming test first failed with a KeyError, not an assertion, so an empty
  `upcoming` context was scaffolded before showing RED. A seed order first named "Cream Soda", which is an
  add-in, not a menu item; caught before running. The seed test caught Sam's order landing in Upcoming
  depending on the time of day; moved it one slot closer.

## 2026-12-10 — Implemented phase 10: staff live board basics

### Prompts
1. /implement @prd/soda-dream.md @plans/soda-dream.md implement phase 10
2. yes, go ahead with both
3. yes, make them pass
4. yes, go on to behavior 2
5. yes, make it pass
6. yes, manual checks pass
7. are they necessary?
8. yes, update PROMPTS.md then commit and push

### Summary
- **Outcome:** Built the staff board at `/staff/board/` with Placed, Preparing, and Ready columns, a 10-second HTMX poll that skips while staff type in Find, NEW badges for orders placed in the last 2 minutes, and a one-tap advance button per card (`/staff/orders/<pk>/advance/`). Added `Order.advance(by)` (one forward step through `change_status`), `board_orders(find)` in `orders/queries.py` (Find matches name, phone however typed, or order number; `#12` means order number only), and a detail drawer at `/staff/orders/<pk>/` (items, add-ins, totals, payments, status timeline) that reloads after any status change and doubles as a full page without HTMX. `seed_demo` now adds 6 of today's orders across all three columns, online and walk-in. TDD covered two behaviors: advancing one step (staff only) and the board query with Find. 263 tests pass.
- **Deviations:** None from the recommended path. Questioned whether the two proposed CLAUDE.md lines were needed; agreed neither was, so CLAUDE.md is unchanged.
- **Sideways:** The first `advance` test failed with an AttributeError (no method yet), not an assertion; a do-nothing stub fixed the RED step, and test 1 was rewritten to check saved state instead of the return value. Seeding the dev database silently skipped the board orders because the "once a day" check counted real Phase 9 test orders; narrowed it to the seeded regulars' orders. The next seed run then crashed (rolled back cleanly) because Dirty Dr. Fizz was sold out in the dev database; the seed now writes these earlier-in-the-shift lines directly instead of through `add_item`. An old seed test that expected no payments after reset was updated for the reseeded board orders.

## 2026-12-10 — Implemented phase 9: Stripe card payment

### Prompts
1. /implement @prd/soda-dream.md @plans/soda-dream.md implement phase 9
2. yes, go ahead
3. yes, go ahead
4. yes
5. yes, go ahead
6. yes
7. yes, go ahead
8. where do I get Stripe's test keys?
9. I got this error when I tried to pay Unexpected token '<', "<!DOCTYPE "... is not valid JSON
10. I reset my seed. Can you provide me with the demo gift card number
11. when I click pay on a sold out item, it does say it cannot process because an item is sold out. But it does not say which item which is confusing
12. yes, manual check passed
13. are the claude changes necessary?
14. just add the first one and continue with the rest
15. yes update PROMPTS as well and go on

### Summary
- **Outcome:** Added a processor-neutral Stripe gateway (`prepare_payment`, `get_payment`, `refund`) with a fake for tests, the Payment Element on checkout, a `/checkout/pay/` view, and `complete_card_payment`, which verifies the PaymentIntent (succeeded, this cart, right amount), places the order with gift card + card Payment rows, and refunds the card automatically if placement fails. The return URL places the order and redirects to the plain confirmation URL. TDD covered three behaviors: mixed payment placed once, refund after a failed re-check, and rejection of declined / wrong-cart / wrong-amount payments. 244 tests pass.
- **Deviations:** Asked where to get Stripe test keys. Asked for the sold-out blocker to name the sold-out item(s); it now does, for both items and add-ins. Questioned whether the three proposed CLAUDE.md lines were needed; only the `complete_card_payment` line was added.
- **Sideways:** The first real payment failed with a JSON parse error: stripe-python 17 objects aren't dicts, so `metadata.get()` crashed the Pay view with an HTML 500 page. The gateway tests had missed it because their stub used plain objects. Fixed with `.to_dict()`, switched the stub to real `stripe.PaymentIntent` objects (confirmed the old code fails them), and made the Pay button show a friendly message on non-JSON responses. A TDD red step first failed on a scaffolding error (stub returned None, then a carts-hidden manager) before reaching a real assertion failure.

## 2026-12-09 — Implemented phase 8: gift-card-only order placement

### Prompts
1. /implement @prd/soda-dream.md @plans/soda-dream.md Implement phase 8
2. yes
3. yes
4. yes
5. yes
6. yes
7. yes
8. On 7, when I place the order and hit back, it does repopulate my cart, making it appear as though the order has not been placed. If I select a pickup time on this screen, it says my cart is empty, but that is not what is shown on the summary or badge. All other steps work
9. yes, step 7 works now
10. are these necessary? (about the CLAUDE.md candidates) / Yes, add a log

### Summary
- **Outcome:**
  - **Models (`payments`):** `GiftCard` (code stored uppercase without dashes, balance, active flag, optional owner `RewardsAccount`), `GiftCardTransaction` (ledger), and `Payment`.
    - `GiftCard.issue()`, `claim()` and `redeem()` lock the row and write the ledger row along with the balance. A card goes inactive at $0.
    - A card owned by another account raises `PermissionDenied` on claim.
    - `GiftCard.objects.visible_to(user)` and `.usable()`.
    - Django admin is view-only, so the ledger can't be bypassed.
    - `payments/gateway.py` holds only `is_configured()` for now.
  - **Models (`orders`):** `OrderStatusChange`. `Order` gains `rewards_account`, `customer_name`, the chosen `gift_card`, and saved `subtotal`, `discount_total`, `tax` and `total`.
    - `Order.change_status()` moves orders forward only and writes the history row. Customers can only place their own cart.
    - Also `set_gift_card()`, `gift_card_amount()` and `snapshot_prices()`.
  - **Service:** `orders.services.place_online_order(order_id)`.
    - It locks the order and returns it unchanged if it's no longer a cart.
    - It re-checks the verified phone, empty cart, sold-out items and add-ins, the slot, and gift card coverage, all before any write.
    - Then it saves prices and totals, writes the gift card Payment and redemption, and records the placed status, all in one transaction.
  - **Checkout:**
    - A gift card section to pick a saved card or add one by code.
    - The summary shows "Gift card −$X" and "Due on card", and the pickup time.
    - "Place order" appears when the card covers the total. Otherwise the page says "Card payments are unavailable" (no Stripe keys) or shows a disabled Pay placeholder.
    - `/checkout/place/` (POST) leads to `/checkout/complete/?order=N`, a display-only confirmation.
  - **Seed:** an unclaimed `DEMO-2026-GIFT-0050` card with $50. `--reset` clears payments and gift cards.
  - **TDD:** three behaviors were approved: claiming a card, placing an order twice places it once, and a failed re-check charges nothing.
  - **Result:** 211 tests pass and Ruff is clean. All eight Phase 8 criteria were ticked.
- **Deviations:**
  - **CLAUDE.md:** the user asked whether the four suggested lines were necessary. Claude said none were strictly needed (already covered by the ledger rule, the plan, or code comments), so CLAUDE.md was left unchanged.
  - **SQLite transactions:** Claude added `"transaction_mode": "IMMEDIATE"` to the database settings without being asked. SQLite ignores `select_for_update()`, so without it the order lock would do nothing.
- **Sideways:**
  - **TDD order:** in cycle 1, Claude wrote `GiftCard.claim()` with the model, before its test, so the test passed on its first run. Claude said so and proved the test could fail by removing the ownership check (it failed with "DID NOT RAISE"), then restored it.
  - **Test fixes:** the first cycle 2 RED was a `DoesNotExist` error, not an assertion, because `Order.objects` hides carts. It was switched to `all_objects`.
  - **Double submit:** the first Place order button called `requestSubmit()` inside its own click handler, which would have sent the form twice. Claude caught it before testing and moved the disabling to the form's `onsubmit`.
  - **Regression:** hiding the Pay button without Stripe keys also hid the pickup label, which broke a Phase 7 test. The label now shows on its own line.
  - **Test assertions:** two new view tests asserted the wrong `HX-Trigger` format and the wrong "sold out" spelling, and were loosened.
  - **Back button (found in manual testing):** after placing an order, Back showed the old checkout page from the browser's cache, so the order looked unplaced. Fixed with `@never_cache` on the cart and checkout pages, plus a `pageshow` reload for pages marked `data-reload-on-back`. The user re-tested and confirmed.

## 2026-12-09 — Implemented phase 7: checkout page, pickup slots, and totals

### Prompts
1. /implement @prd/soda-dream.md @plans/soda-dream.md Implement phase 7
2. yes, go ahead
3. yes
4. yes, go ahead
5. yes, go ahead
6. what are the pros and cons of testing discounts now vs in phase 14
7. keep it, go ahead
8. yes, go ahead
9. my cart says Online ordering is closed for today. It reopens tomorrow at 7:00 AM. Your cart is saved.
10. Instead, can we make it to wher you can place orders for the current day or the following day? How hard would that be? We don't need to go any further in the future than that.
11. yes, go ahead with headings. Instead of saying sold out today, let's just say sold out. Everything else looks good
12. If the store is currently closed, let's show a note saying that the store is currently closed but you can place an order for tomorrow. Instead of showing all of the times at once, can we show 2 rows and then have a see more option or something like that
13. let's actually group by rows of 3 and the show more will add 3 more rows each time
14. No, 3 rows of 4 at a time is what I meant
15. Actually, let's do 4 rows of 4, and then show more will show the rest. After you make that change, please restate the manual verification instructions for the whole phase
16. Put pickup times above the order summary. If the store has an override extending orders for the day, the blue banner with the store closed should not appear. Everything else passes
17. yes, both look good, go ahead
18. are the claude updates necessary? Yes to the rest

### Summary
- **Outcome:**
  - **Models (`orders`):**
    - `StoreSettings`: a single row loaded with `load()`. Tax 8.25%, lead time 15 min, upcoming window 30 min, 4 orders per slot by default.
    - `StoreHours`: per weekday, with an optional capacity per slot.
    - `SlotOverride`: `clean()` requires 15-minute boundaries and rejects overlaps.
    - `Order.pickup_time`, plus `set_pickup_time()`, `calculate_totals()` (with a `calculate_discount()` hook for Phase 14), and `checkout_blocker()`.
  - **Slots:** `orders/slots.py` has `available_slots()` for today and tomorrow, plus `next_opening()` and `is_open_now()`. "Now" comes from `local_now()`, which tests freeze.
  - **Checkout page (`/checkout/`):**
    - Sections in order: pickup time, editable cart, rewards placeholder, then totals and the button.
    - Slots are grouped under Today and Tomorrow headings, 4 rows of 4 with "Show more times" for the rest.
    - A note appears when only tomorrow can be booked, and the reopen time shows when neither day has a slot.
    - The summary reloads on a `checkout-changed` HTMX event.
  - **Elsewhere:** Django admin for the three new models. `seed_demo` adds store hours and settings. The cart page's Checkout button works.
  - **TDD:** three behaviors were approved: slot lead time, rounding and capacity; overrides that reduce, close and extend; and totals with tax on subtotal minus discount.
  - **Result:** 169 tests pass and Ruff is clean. All six Phase 7 criteria were ticked.
- **Deviations:**
  - **Discount test:** the user asked about the pros and cons of testing the discount now (with a monkeypatch) vs in Phase 14. They kept Claude's recommendation to test it now.
  - **Booking window:** after seeing the closed message at night, the user widened booking from today only to today or tomorrow. Claude updated the PRD (stories 15, 27 and 29, the pickup-slots and sold-out rules, Out of Scope, and a dated note) and the plan (Phase 7 text and criterion, Phase 11's Upcoming lane).
  - **Wording:** "Sold out today" became "Sold out" everywhere.
  - **UI changes:** the user added the store-closed note, then went through several slot layouts: 2 rows, rows of 3, 3 rows of 4, and finally 4 rows of 4 with one "Show more". They also moved pickup above the cart and hid the note when an override keeps today open.
  - **CLAUDE.md:** the user asked whether the suggested CLAUDE.md lines were needed. Claude said they weren't strictly needed, so CLAUDE.md was left unchanged.
- **Sideways:**
  - **Test fixes:** two RED attempts failed on errors rather than assertions (an `IndexError` and a `NotImplementedError`). One was fixed by folding the check into the first test, the other by having the stub return zero totals.
  - **Wrong expectation:** one `next_opening` test wrongly expected `None`, because the same weekday next week is open. The assertion was corrected.
  - **Misread layout:** Claude read "rows of 3" as three per row, and the user corrected it.

## 2026-12-09 — Implemented phase 6: staff sold-out toggles

### Prompts
1. /implement @prd/soda-dream.md @plans/soda-dream.md Implement phase 6
2. yes, go ahead
3. go on
4. go on
5. yes
6. go on
7. all manual checks passed. One quick question -- say we run out of root beer and mark it as sold out. Would that automatically update our rootbeer float to be sold out? Or if we run out of cherry flavor, would that automatically mark the cherry limeade as sold out?
8. Can you make a note that we may add this at the end, but leave it as is for now?
9. Yes tp both and commit

### Summary
- **Outcome:**
  - **Model rule:** a `SoldOutMixin` on `MenuItem` and `AddIn` adds `set_sold_out(sold_out, user)`. Staff only (`PermissionDenied` otherwise); it saves only `is_sold_out`, so archiving (`is_active`) is untouched. `get_sold_out_url()` gives each model its toggle URL.
  - **Screens:** `/staff/sold-out/` lists active items and add-ins grouped by category. Each row has a one-tap HTMX toggle that posts to `/staff/sold-out/items/<pk>/` or `/staff/sold-out/add-ins/<pk>/` and swaps just that row. The button sends the state it wants, so a double-tap can't flip it back. Archived records 404, GET gets 405, and non-HTMX posts redirect back to the page. Staff get a "Sold out" navbar link.
  - **TDD:** the user approved two behaviors: (1) `set_sold_out` is staff-only and leaves the archive flag alone; (2) the toggle endpoint redirects logged-out users, gives customers 403, and returns only the row partial to staff.
  - **Result:** 14 new tests in `menu/tests/test_sold_out.py`, including end-to-end checks that a toggled item and add-in are shown as unavailable and rejected. 134 tests pass and Ruff is clean. All four phase 6 criteria were ticked. `seed_demo` needed no changes; it already seeds sold-out items and the Peach flavor.
- **Deviations:** The user asked whether marking an ingredient sold out (the Root Beer base, the Cherry flavor) would also mark items like Root Beer Float or Cherry Limeade. Claude explained it doesn't, since items and add-ins have no ingredient link, and recommended leaving it. At the user's request, Claude noted it in the PRD's Out of Scope list as a possible addition after Phase 23. The user approved adding a one-line `set_sold_out` rule to CLAUDE.md.
- **Sideways:** The first version of the row template worked out item vs. add-in from the `slug` field. Claude replaced that with `get_sold_out_url()` on each model before reporting GREEN.

## 2026-12-09 — Implemented phase 5: add-ins and Build Your Own

### Prompts
1. /implement @prd/soda-dream.md @plans/soda-dream.md implement phase 5
2. yes
3. yes
4. yes
5. go ahead
6. yes
7. go ahead
8. go ahead
9. Can we make the add-ins buttons + and - as well? Otherwise everything passes
10. Yes
11. IS this a necessary addition to CLAUDE? But yes go ahead with the rest

### Summary
- **Outcome:**
  - **Models:** `AddInCategory` has `min_choices`, an optional `max_choices` (blank means unlimited), a DB check that max ≥ min, and the same check in `clean()`. `AddIn` has a flat price, sold-out and active flags, and a PROTECT link to its category. `MenuItem.allowed_add_in_categories` is a new M2M. `OrderItemAddIn` stores quantity, `unit_price` and `name` snapshots, and a `free_quantity` saved for phase 14. Migrations are `menu/0002` and `orders/0002`.
  - **Shared rule:** `MenuItem.validate_add_ins({AddIn: qty})` checks that each add-in comes from an allowed, active category, that each category's min/max is respected (counted in units, so 2× Cola is two bases), that nothing is sold out or archived, and that no add-in exceeds 6 units. `Order.add_item`, `OrderItem.change` and quantity increases in `set_quantity` all call it.
  - **Pricing:** line price = (size price + add-ins × their quantities) × line quantity.
  - **Form:** `CartLineForm` builds a radio field for single-choice categories (Bases) and a quantity field per add-in for the rest. Sold-out add-ins keep their fields, so a forced post reaches the model rule.
  - **Screens:** the item page and the inline cart editor share `orders/_add_in_fields.html`. Cart lines list add-ins as small text ("2× Vanilla +$1.00") and show a hint when an add-in has sold out.
  - **Admin and seed:** admin covers add-in categories (with add-ins inline), add-ins, and a picker for allowed categories on menu items. `seed_demo` adds Bases (exactly one, only on Build Your Own), Flavors (Peach is sold out), Creams and Extras, plus allowed categories for each menu category and add-ins on the demo cart.
  - **TDD:** the user approved three behaviors: (1) `validate_add_ins` rejects disallowed categories, min/max violations and sold-out add-ins; (2) line price includes add-ins; (3) editing a line re-checks its add-ins and keeps the old ones on error.
  - **Result:** 120 tests pass and Ruff is clean. All six phase 5 criteria were ticked.
- **Deviations:** After the manual check, the user asked for − / + buttons on add-in quantities. Claude added a stepper with a small delegated script in `base.html` that uses `stepUp`/`stepDown`, so it also works in HTMX-swapped editors and stays within 0–6. The user asked whether the proposed CLAUDE.md line about `validate_add_ins` was necessary. Claude said it wasn't, because the existing "rules are model methods" guidance already covers it, so nothing was added.
- **Sideways:** One view test first checked a checked radio by matching the template's exact whitespace. Claude replaced that with a regex. Ruff then flagged two long lines, and `ruff format` fixed them.

## 2026-12-08 — Implemented phase 4: cart with sizes

### Prompts
1. /implement @prd/soda-dream.md @plans/soda-dream.md Implement phase 4
2. Yes go on
3. yes
4. yes
5. go on
6. yes
7. This is good. Go on
8. yes go on
9. what customer accountcan I use for this
10. I am not able to login as admin. What is the password?
11. Everything looks good. If an item in the cart is sold out, give a hint to remove it
12. Are the changes to CLAUDE necessary? But yes, proceed with the rest

### Summary
- **Outcome:** Claude added `Order` and `OrderItem` (migration `orders/0001`). A partial unique constraint allows one cart-status order per `placed_by`. `all_objects` is the default manager and `objects` hides carts. `OrderItem` has a nullable `unit_price` that is snapshotted later (Phase 8). The model methods are `Order.cart_for` / `existing_cart` / `add_item` / `calculate_subtotal` / `item_count` and `OrderItem.price_each` / `line_total` / `set_quantity` / `change`, with quantity limited to 1–20. On the menu side, `MenuItem.is_available` / `is_orderable` and `MenuItemSize.ensure_orderable()` were added. The customer pages are the item page `/menu/<slug>/` (menu cards now link to it) with an HTMX "Added · View cart" confirmation, and `/cart/` with HTMX −/+, inline edit (size and quantity, with errors retargeted into the row), and remove. The navbar Cart link shows a count through a context processor and updates through out-of-band swaps. `check_role` now sends logged-out HTMX requests to login with `HX-Redirect`. Django admin lists orders with their lines inline. `seed_demo` gives the demo customer a two-line cart, and `--reset` clears orders first. Through TDD, the user approved three behaviors: (1) one cart per user, enforced by the database; (2) line total = size price × quantity, with the subtotal summing the lines; (3) `add_item` rejects items that are sold out, archived, in a hidden category, or in a retired size. The phase ended with 98 tests passing and Ruff clean. All six Phase 4 criteria were ticked.
- **Deviations:** Claude made online carts customer-only (staff get 403), so the one-cart constraint doesn't clash with the future one-per-employee POS draft. After the manual check, the user asked for a hint on cart lines whose item is sold out. Lines now say "Sold out today. Remove it to check out.", or "No longer on the menu." for archived items. The user asked whether the proposed CLAUDE.md lines were necessary. Claude said CLAUDE.md already covers the main trap (the default manager hides carts), so nothing was added.
- **Sideways:** (1) The user couldn't find which demo login to use and then couldn't log in as admin. A database check showed that all three demo accounts accept `DEMO_PASSWORD`, and a test login through both login pages succeeded, so the account was fine. Claude gave the password from `.env` and listed likely causes (username vs. email, an existing customer session). (2) Ruff's DJ012 rule flagged the new `MenuItem` properties placed before `save()`, so Claude reordered them.

## 2026-12-08 — Implemented phase 3: signup, phone verification, rewards account linking

### Prompts
1. /implement @prd/soda-dream.md @plans/soda-dream.md Implement phase 3
2. approved, go ahead
3. approved, go ahead
4. approved, go ahead
5. approved, go ahead
6. approved, go ahead
7. approved, go ahead
8. approved, go ahead
9. When verified, it does not say I have 60 points, but it does say the rest. On the number that is already taken, let's have the warning message pop up and remove the text that says we'll text you a 6 digit code. That is confusing to customers. everything else works
10. works now, go ahead
11. (CLAUDE.md question) Are these necessary? / (PROMPTS.md question) Yes, add a log
12. (CLAUDE.md follow-up) Add the two lines (Recommended)

### Summary
- **Outcome:** Claude added phone verification fields to `User`, a `RewardsAccount` (unique 10-digit phone, optional one-to-one user, saved points balance), and a minimal `PointsTransaction` ledger with `RewardsAccount.add_points()` (migration `accounts/0002`). It also added `accounts/sms.py` (prints to the console; tests use an in-memory outbox) and `accounts/services.py` (`send_phone_code`, `resend_wait_seconds`, `verify_phone`). The customer pages are signup (email doubles as the username), verify phone with a live resend countdown, and a verify banner in `base.html`, plus Sign up links. Django admin got phone fields and a rewards account page with a read-only ledger. `seed_demo` now creates `admin`/`employee`/`customer` logins from `DEMO_PASSWORD` and a walk-in-only account, (806) 555-0199, with 60 points. Through TDD, the user approved three behaviors. (1) Verifying links to an existing walk-in account and keeps its points, or creates a new account, and refuses an account linked to someone else. (2) Five wrong codes, or 10 minutes, kill the code. (3) Resend waits 60 seconds and replaces the old code. The phase ended with 61 tests passing and Ruff clean. All seven Phase 3 criteria were ticked, and two lines (normalize phones; points only via `add_points`) were added to CLAUDE.md.
- **Deviations:** `PointsTransaction` and `add_points` arrived in Phase 3 rather than Phase 13, so the seeded walk-in's points go through the ledger. After the manual check, the user asked for the "phone already taken" error to appear as a pop-up (now a DaisyUI modal, shown only for that error) and for the "We'll text you a 6-digit code" hint to be removed. The user asked whether the four proposed CLAUDE.md lines were necessary. Claude recommended keeping only the two that guard later phases, and the user agreed.
- **Sideways:** (1) The first run of Behavior 1 failed on `NotImplementedError`, not an assertion. Claude made the stub a no-op to get a real RED. (2) To keep wrong-guess attempts from being rolled back, Claude first split `verify_phone` into two transactions. It caught that this broke the "one transaction" criterion before moving on, and restructured it so the error is raised after a single atomic block commits. (3) The expiry test first failed because the `clock` fixture captured "now" before the code was sent. The fixture now jumps forward from the moment it's called. (4) The reported missing "60 points" message was not a bug. A database check showed that every test signup used a new phone number, and the seeded walk-in (806) 555-0199 was still unlinked.

## 2026-12-08 — Implemented phase 2: read-only menu browsing

### Prompts
1. /implement @prd/soda-dream.md @plans/soda-dream.md Implement phase 2
2. approved, go ahead
3. approved, keep -price
4. yes, move on to behavior 2
5. approved, go ahead
6. yes, move on to behavior 3
7. approved, hide them, go ahead
8. yes, build the rest of the phase
9. The price is not formatted correctly. It shoud always have 2 decimal places. When I press back, the states do return, but the search box is blank and the filter does not revert. This is confusing when returning to a page that shows a specific search item. Also, instead of having menu order as default, I think most popular or signature drinks should be the default search. I don't think we need a sort titled menu order after all. Everything else runs great. One side question -- how hard would it be to stylize the django admin page  to look similar to the rest of the site? I know we orginially decided not to, but I think it would flow better.
10. There is no vanilla cookie. Do I need to reseed? Otherwise everything looks good so far. Once we address the vanilla cookie, ask me about the admin again so I can address it
11. (admin style question) /prototype the UI for 1 and 2. Either way, we will save the restyle for phase 21
12. are thesse lines for CLAUDE necessary?
13. yes, add it
14. Yes (update PROMPTS.md, then commit and push)

### Summary
- **Outcome:** Claude added the menu models (`MenuCategory`, `Size`, `MenuItem` with a slug set once on create, `MenuItemSize`) and their Django admin, plus Pillow. The customer menu at `/` has category tabs with "All" and match counts, search, a sort whitelist, 12 cards per page, state in the URL, and HTMX partial swaps. Search and sort sit outside the swapped region so typing keeps focus, and responses vary on `HX-Request`. Through TDD, the user approved three behaviors in `menu/queries.py`: (1) `menu_items()` filters, searches, sorts with a whitelist, and hides archived items and inactive categories; (2) `category_tabs()` counts follow the current search, with 0-count tabs kept; (3) the starting price is the lowest *active* size price. `seed_demo` lives in `orders/management/commands/`, is built on the factories (now `django_get_or_create`), is safe to re-run, and has `--reset`. It seeds 5 categories (including Build Your Own), 4 sizes, and 16 items, 3 of them sold out. The phase ended with 30 tests passing and Ruff clean. All seven Phase 2 criteria were ticked, and one line about HTMX history was added to CLAUDE.md.
- **Deviations:** The user approved adding a "Price: high to low" sort beyond the plan. They chose to hide items that have no active sizes rather than show them without a price. After the manual check, the user replaced the "Menu order" default with "Popular" (popular items first, then menu order) and dropped the "Menu order" sort. That changed the assertions in the approved Behavior 1 test, and Claude flagged it for re-approval. The user asked about restyling Django admin. Claude offered a light-touch CSS-variable override or `django-unfold`, and the user asked for prototypes of both, with the restyle itself saved for Phase 21. The user also asked whether the proposed CLAUDE.md lines were necessary. Claude recommended dropping the `seed_demo` line and keeping only the HTMX history rule.
- **Sideways:** (1) After Behavior 2 passed, Claude suspected and then confirmed with a probe test that tab counts counted an item once per size, because of the join used for the starting price. The test had passed only because every test item had one size. Claude fixed it with `Count(distinct=True)` and gave a test item several sizes. (2) The manual check found that prices showed without two decimals (fixed with `floatformat:2`). It also found that Back restored the results but not the search box or sort, because HTMX's history snapshot doesn't capture typed input values. Claude turned off the HTMX history cache (`historyCacheSize: 0`, `refreshOnHistoryMiss: true`), so Back reloads the URL. (3) The user was confused by "Vanilla Cookie", which exists only in test fixtures, not the seed data. No reseed was needed.

## 2026-12-08 — Implemented phase 1: project skeleton, custom User, roles, login/logout

### Prompts
1. /implement @prd/soda-dream.md @plans/soda-dream.md Implement phase 1
2. approved, go ahead
3. Yes, go ahead
4. yes, move on to behavior 2
5. yes, go ahead
6. Proceed
7. manual checks pass, go ahead
8. yes add the CLAUDE.md line, update PROMPTS.md. Commit each phase as a whole and change CLAUDE.md to reflect this decision

### Summary
- **Outcome:** Claude set up the project from nothing: the uv project, the `config` settings package (reads `.env`, America/Chicago time zone), the four apps, and the custom `User` with `role` in `accounts/0001_initial`. It also added factories and pytest fixtures, Ruff config, Tailwind + DaisyUI via django-tailwind-cli (official CLI with the daisyUI plugin), django-htmx, a base layout with the customer navbar shell, the login and logout pages, a placeholder staff board (function view), and a placeholder manage page (class view). Through TDD, the user approved two behaviors. (1) Role-based access: one `check_role` helper sits behind the `role_required` decorator and `RoleRequiredMixin`. Logged-out users are redirected to login with `next`, and the wrong role gets 403. (2) `is_staff` follows `role` on every save. The phase ended with 18 tests passing and Ruff clean. The user confirmed the manual browser checks, and all five Phase 1 criteria were ticked.
- **Deviations:** The user accepted every proposal without changes. Claude asked the user to approve making the "Staff status" checkbox read-only in Django admin, and the user agreed. At the end, the user chose one commit per phase instead of separate red/green commits and asked Claude to record that in CLAUDE.md. The user also approved adding a CLAUDE.md line about the role helpers and the derived `is_staff`/`is_superuser`.
- **Sideways:** (1) A plain test showed that an admin-role user could open Django admin but couldn't change anything, because they had no model permissions. Claude fixed this by also deriving `is_superuser` from `role`, making that checkbox read-only too, and adding a `create_superuser` that sets `role=admin`. Without that last part, the new rule would have locked `createsuperuser` users out. The initial migration was regenerated before it was ever committed. (2) `ruff format` rewrote Python code blocks inside `research/stripe-demo-payments.md`. Claude saw the unexpected change in `git status`, restored the file, and excluded `*.md` from Ruff. (3) django-tailwind-cli warned that loading daisyUI through tailwind-cli-extra is deprecated, so Claude switched to `TAILWIND_CLI_DAISY_UI_SOURCE = "plugin"` and dropped the `cupcake` theme, which the default plugin build doesn't include. (4) PowerShell wrote `.env` with a UTF-8 BOM, which would have broken the first variable. Claude rewrote the file without the BOM before anything read it.

## 2026-11-30 — Wrote CLAUDE.md; fixed .gitignore so .env.example can be committed

### Prompts
1. Write CLAUDE.md and include the tech stack and key architecture designs. We want to keep this document concise, to the point, and not verbose. Include only necessary information that cannot be easily determined by reading the codebase.
2. Is everything in payments truly necessary, or is this something we could change our mind about as we go through TDD? Also yes, make that fix
3. Yes, good rule of thumb. Update PROMPTS.md, then commit and push to main

### Summary
- **Outcome:** There's no application code yet, so Claude built `CLAUDE.md` (about 45 lines) from the PRD, the plan, the data-model export, and `PROMPTS.md`. It covers the tech stack (uv only), where logic lives, the three access-control layers, the cart stored as an Order, price snapshots, ledgers, the list/HTMX pattern, payments, and the workflow rules (TDD commit order, pre-commit checks, `seed_demo`, PROMPTS.md). It points to the PRD and plan for details instead of copying them. Claude added one rule that isn't in the PRD, using `Decimal` for all money, and said so. While reading, Claude found that `.gitignore`'s `.env.*` also ignored `.env.example`, which the plan says to commit. With the user's OK, it added `!.env.example`.
- **Deviations:** The user questioned whether all the payment rules belonged in CLAUDE.md. Claude agreed that some of them were implementation details tests should pin down, and trimmed the section to goals and boundaries: the gateway module with a fake in tests, checkout choices saved on the order, placement safe to repeat with no charge for an order that can't be made, gift-card checkout without Stripe keys, and webhooks/SMS out of scope. It cut `select_for_update()`, the three refund statuses, the no-unique-processor-ID note, and the gateway's API shape (all still in the PRD). The user adopted the rule of thumb: CLAUDE.md holds goals and boundaries; exact rules belong in tests.
- **Sideways:** The first draft listed `select_for_update()` as a required rule, but Django silently ignores it on SQLite. Tests need to guard against double placement with a status check inside the transaction instead. That was caught only when the user pushed back on the payments section. This session started after a `/clear`, so prompts from before it aren't recorded here.

## 2026-11-30 — Broke the PRD into a 23-phase tracer-bullet implementation plan

### Prompts
1. `/prd-to-plan`
2. What do you mean by slug in question 3?
3. Use the slug, phases and order look good
4. Update PROMPTS.md and then commit and push to main
5. *(answered Claude's question about getting the plan onto main)* Bring both to main (Recommended)

### Summary
- **Outcome:** Claude read `prd/soda-dream.md`, the data-model export, and `project-idea.md`, and found no application code yet. It proposed the decisions that apply to every phase: the four apps plus `config`; namespaced URLs split into customer pages, `/staff/`, `/manage/`, and `/admin/`; the three access-control layers; and `seed_demo` growing a little in every phase. It then proposed 23 thin vertical slices, each mapped to PRD user stories. The first full order uses a gift card only (Phase 8) and comes before Stripe (Phase 9), so the whole flow works without API keys. The user approved the breakdown and order unchanged. Claude wrote `plans/soda-dream.md`, where each phase has a "What to build" section and acceptance criteria. No application code was written.
- **Deviations:** The user asked what "slug" meant before deciding. Claude explained slug vs. pk URLs and offered pks everywhere as the simpler option. The user kept the recommended slug for the customer menu item page only (`/menu/<slug>/`, set once when the item is created and unchanged on rename). The user did not merge any phases, even though Claude suggested 10+11, 17+18, and folding 6 into 2 or 5.
- **Sideways:** After `/clear` the PRD wasn't in context, so Claude found it in the repo instead of asking for it. When it was time to commit, the repo was on `docs/stripe-research`, not `main`. PR #1 had already merged that branch's Stripe research, but the Square vs Stripe commit (`883803c`) was only on the branch, and the plan relies on the PRD gateway rules from that commit. Claude asked before pushing. The user chose to merge the branch into `main` and push directly, so the Square research reached `main` without a pull request. Claude added the slug's "never changes on rename" rule itself, and the user accepted it without comment. This session started after a `/clear`, so prompts from before it aren't recorded here.

## 2026-11-30 — Compared Square's sandbox with Stripe test mode; made the payment gateway processor-neutral

### Prompts
1. `/research` Research Square and compare the pros and cons of using it's demo version vs Stripe for this project
2. Would it be difficult to switch from Stripe to Square for this project or in the future?
3. *(rejected Claude's PowerShell command)* What can you do instead?
4. Option 1
5. yes, add those two rules to the PRD
6. Based on your research findings, would you recommend Stripe or Square?
7. Update PROMPTS.md, then commit and push

### Summary
- **Outcome:** A background agent researched Square's Sandbox against primary sources (Square's own docs, GitHub repos, pricing pages, blog, and one staff-answered forum thread) and wrote `research/square-vs-stripe-demo-payments.md`. It reused the Stripe facts from `research/stripe-demo-payments.md`. Its recommendation is to stay with Stripe test mode. Square's one real advantage is a simpler checkout: the server charges the card and places the order in one request, with no redirect. Its drawbacks for this project are refunds that come back `PENDING` (and a Sandbox bug, confirmed by Square staff in September 2026, that leaves them stuck there), no equivalent of `stripe listen` for testing webhooks, and losing the Stripe-based PRD work. Claude searched the repo and found that Stripe appears only in the PRD and prototypes, so switching now would be cheap, and the planned gateway module keeps a later switch manageable. Two rules were added to the PRD's checkout section. First, the gateway's interface is processor-neutral, and Stripe objects and errors never leave it. Second, a refund result can be `succeeded`, `pending`, or `failed`; a pending refund lets the cancel go ahead, and only a failed one stops it. Claude recommended Stripe unless an instructor requires Square. No application code was written.
- **Deviations:** The user asked follow-up questions about switching cost and a final recommendation before committing. They chose option 1 (read-only file search) after rejecting a shell command, and accepted both suggested PRD rules as written.
- **Sideways:** Claude's first attempt to check the repo used a PowerShell command (`git ls-files` plus `Select-String`), and the user rejected it. Claude offered three alternatives and used the read-only Grep tool instead. One Grep call failed because ripgrep doesn't accept `{a,b}` brace groups mixing paths in `glob`, so Claude searched each path separately. Claude decided by itself that a pending refund lets the cancel go ahead, said so, and offered to change it. A pending refund that later fails won't be noticed by the app. The research agent couldn't verify several items, which are listed in the file: whether Square signup asks for business, SSN, or bank details; whether the Sandbox refund bug is fixed; which PCI SAQ level Square's card form qualifies for; the current `squareup` version; and two Stripe details (skipping the redirect for cards that don't need 3D Secure, and how long refunds take in test mode). This session started after a `/clear`, so prompts from before it aren't recorded here.

## 2026-11-30 — Researched Stripe test payments for Django; made checkout completion webhook-ready

### Prompts
1. `/research` Research using Stripe as a demo payment method inside a web app. Is it a good platform? Can it run actual card info, or just demos? Is there another best practice for Django applications to simulate card payments?
2. Can you explain more about closing the gap with payment_intent?
3. Would this complicate the project or change existing logic we have decided on?
4. yes, add those two to the PRD. We will keep this topic as a stretch goal. Please also append our research document to include this more in-depth explanation about this topic.
5. Update PROMPTS.md

### Summary
- **Outcome:** A background agent researched Stripe test mode, test cards, live-mode requirements, Payment Element vs. Checkout, webhooks and the Stripe CLI, PCI DSS, dj-stripe, and PayPal/Braintree/Square sandboxes against primary sources. It wrote `research/stripe-demo-payments.md` with 26 cited sources in a new `research/` folder. Conclusion: keep the PRD's Stripe test-mode Payment Element design, never put card fields in a Django form, and skip dj-stripe. Claude then explained the "closed tab" gap and how a `payment_intent.succeeded` webhook closes it, and assessed the impact on decided logic: mostly additive, but limited by the local-only setup. The PRD now has two groundwork changes: every checkout choice is saved on the cart order (a new chosen-gift-card field on Order), and completion locks the order row with `select_for_update()` instead of relying on a processor-ID check. The webhook is marked as a stretch goal in Out of Scope and Further Notes. Research section 9 holds the in-depth explanation, code sketches, edge cases, tests, and the local-only caveat. No application code was written, and nothing was committed.
- **Deviations:** The user asked two follow-up questions before deciding, then chose to keep webhooks as a stretch goal rather than build them now. They accepted Claude's suggestion to add only the two groundwork changes to the PRD.
- **Sideways:** Claude's first explanation suggested a unique constraint on `Payment.processor_id`. While checking the PRD for the next answer, Claude noticed that refund rows are negative Payments that reuse the Stripe ID, so a plain unique constraint would break cancellations. Claude switched to locking the order row. The research file had recommended the processor-ID unique check, and Claude edited those lines to point to section 9. The research agent couldn't verify several items, which are listed in the file: an explicit "test mode is free" statement, the current Python webhook verification function (Claude's code sketch still uses `construct_event`), the dj-stripe install page (it didn't load), the PCI v4.x SAQ A text, and PayPal/Square Python SDKs. Claude added the chosen-gift-card field to Order without confirming where the PRD had meant to store that choice. Claude also edited the Further Notes write-up line without being asked. This session started after a `/clear`, so prompts from before it aren't recorded here.

## 2026-11-30 — Grilled workflows, UI, and architecture; prototyped five screens; rewrote the PRD

### Prompts
1. `/grill-me @project-idea.md`
2. d
3. what are the pros and cons of choosing a vs b
4. B, plain form and query function
5. `/prototype` prototype the ui for these options. Include an all tab in C.
6. Can we try C's tabs with A's card grid
7. I like D. I do feel that the search bar looks too big. Is there a different way we can style this?
8. D1
9. b
10. C, model methods plus services
11. B, four apps
12. C, mixed by purpose
13. C, views plus model and service checks
14. B
15. a
16. A, record register payments
17. B, HTMX polling
18. `/prototype` prototype the ui for each of these options
19. I like B the most, but I feel like it is missing something. What changes could we make to B to enhance it or make it flow better?
20. add all the starred items as B2
21. Go with B2
22. A, refund everything automatically
23. `/prototype` the ui for these options
24. I like B. What can we do to enhance it? I think we also need a build your own option.
25. A, and add all the starred items as B2
26. B2
27. A, and yes run git init.
28. I like C. Can we still fix the second gap the way you suggested?
29. B and A, allow after-hours carts
30. `/prototype` the ui for these options
31. C
32. `/prototype` I agree with the rules. Can you prototype the UI for these choices
33. B. The only change I would make is that I would want the banner showing the number of points to be part of the rewards button.
34. If we go with B for now, can we swap to A later?
35. B, a seed_demo command
36. a
37. `/to-prd`
38. Update PROMPTS.md

### Summary
- **Outcome:** Settled 23 decisions on everything beyond the data models: search/sort/filter/pagination on both the customer menu and the staff order history (plain form plus query function); model methods plus services; four apps; mixed CBVs and FBVs; three-layer access control; Stripe Payment Element with a faked gateway; deducting gift card and points only after the card succeeds; recording register payments in-store; HTMX polling; automatic refunds on cancel; test-first for logic and access rules; simulated SMS phone verification; a 15-minute lead time with today-only booking; custom `/manage/` pages plus Django admin; a `seed_demo` command; and running locally only. Built five clickable Tailwind/DaisyUI prototypes in `prototypes/` (customer menu → D1, staff board → B2, in-store POS → B2, customer checkout → C, customer account → B with the points count inside the Rewards button), each with its decision noted at the top. Added new fields (cancel reason, customer name, line notes, popular flag, add-in min/max choices, phone verification fields, lead-time and upcoming-window settings) and Build Your Own with a required base. Ran `git init` and made the first commit (`2b90467`) of the planning files, with a `.gitignore`. Rewrote `prd/soda-dream.md` (91 user stories) to combine both sessions. No application code was written.
- **Deviations:** Chose search/sort/filter/pagination on both lists (D) over the staff list only (B). Asked for the pros and cons of django-filter versus a plain form before choosing the plain form. Combined menu prototypes (C's tabs with A's grid), then asked for a smaller search bar (D1). Chose to show sold-out items faded (B) over hiding them (A), which changes the written business rule. Chose Stripe Payment Element (B) over Stripe Checkout (A). Asked for improvements to the staff board and POS, and requested a Build Your Own option. Chose a simulated text code (C) over confirming at the counter (B), but kept the POS "confirm name" fix. Chose a one-page checkout (C) over the cart drawer (B). Chose separate account pages (B) over tabs (A), with the points count moved into the Rewards button. Asked whether Django admin (B) could later become custom pages (A). Chose local only (A) over "build for local, deploy later" (C). Requested prototypes five times instead of choosing from text.
- **Sideways:** `prd/soda-dream.md` from the previous session was missing (the `prd/` folder was empty), and the 11 open-question fixes it held can't be recovered; the new PRD says so. The project wasn't a git repository even though the requirements want TDD shown in commits; this was found at the start and fixed in Q16. The user's answer to Q4 skipped the add-to-cart and checkout re-check question, and Claude treated those checks as agreed. The user's answer to Q9 skipped both follow-ups, so Claude asked them again as Q10 and Q11. Claude chose some details itself, accepted without comment: bases don't count toward a reward's free add-ins, sold-out items keep their place and still count in totals, and America/Chicago is the time zone. After the user chose "local only" (A), Claude kept the "Stripe keys missing" fallback message from option C and flagged it for the user to drop if they wanted. Claude opened each prototype in the browser but never checked how it looked itself, and said so each time. The prototype files changed after the first commit, and they and the new PRD aren't committed yet.

## 2026-11-28 — Grilled the data model design for Soda Dream and wrote the PRD

### Prompts
1. `/grill-me` Based on the following information I have determined for the Soda Dream web application, help me determine the data models, one-to-many, and many-to-many relationships in my app: *(followed by the full Problem and Users, Core Workflows, and Business Rules write-up: users are employees, customers, admin; workflows are place order, fulfill order, rewards, in-store ordering, manage menu items; plus the list of business rules)*
2. C, one User table plus separate RewardsAccount. We will be using Python, Django, and uv for this project.
3. B, employees can create rewards accounts with phone numbers
4. I like C. And yes, individual add-ins can be marked sold-out.
5. A, each add-in belongs to one category
6. B, and yes, customers can order extra add-ins. Can we also make it so that the add-in information shows as small text at checkout?
7. B, store the cart as an Order with cart status
8. B, and yes, require a phone number at signup
9. B, keep a status history table
10. I like your recommendation, but is there a way we can also allow an admin to change slot availability as well? This would be useful if orders needed to be turned off for some reason, if the restaraunt was unexpectedly busy, or if business hours were extended or closed early for special events
11. Yes, this works. Let's block overlaps
12. C, with Stripe test mode for card payments
13. B, reloadable. How hard would it be to add an option for customers to purchase a gift card online? And if we chose in store for now, could we add online later?
14. B, and yes, points based on pre-tax after discounts
15. B, each menu item belongs to one category
16. B, sold out per item and flat add-in prices
17. B, charge add-ins, deduct points at checkout. Can we make it to where 3 add-ins are allowed for free, but anything past that is charged?
18. Reward drinks only, count quantity, 3 cheapest are free
19. A, a role field on User
20. C, and yes, the other on_delete choices look right
21. B, a StoreSettings model
22. `/export Soda Dream Data Models` *(run directly in Claude Code)*
23. Based on the ideas we have determined in this session, explain how the application enforces rules beyond basic CRUD, such as preventing conflicting reservations or restricting status changes. Good Django design is employed and all business logic is tested directly. Keep it short and explain in a few easy to understand, beginner friendly sentences
24. Explain this peice similarly: Validated Data Entry    Users create, view, update, and delete records through validated forms or an equivalent interface.
25. Is the peice where admins edit menu items and employees mark sold out items part of the add-to-cart form?
26. Help me Identify open questions that could prevent a core workflow from working, and how I can  address them. State what is out of scope.
27. Gift cards are only saved to one account. If someone uses a gift card in-store and links their rewards number then wants to give the remainder of the gift card to their friend to use, the friend could not put it on their account to checkout. What would our fix for this be?
28. Option A, release then claim
29. `/to-prd`
30. Update PROMPTS.md

### Summary
- **Outcome:** Settled a 20-model Django data design across 19 grill-me questions: 1 one-to-one, 4 many-to-many (2 with through tables), and the one-to-many links, plus delete behavior and business rules. Wrote short explanations of rule enforcement and validated data entry, listed 11 open questions and the out-of-scope items, added the gift card release-then-claim fix, and saved the PRD to `prd/soda-dream.md`. No application code was written.
- **Deviations:** Chose add-in categories (C) over a direct item-to-add-in list (B). Chose a gift card transaction ledger (C) over just a Payment table (B). Chose the 3 *cheapest* free add-ins over the recommended 3 most expensive. Asked follow-ups that expanded the design: small add-in text at checkout, admin slot overrides (pause/limit/extend/close early), online gift card purchases (deferred to later, with models prepared), 3 free add-ins on reward drinks, and gifting a partly used gift card to a friend.
- **Sideways:** Claude skipped menu categories and sizes at first and had to go back to them before designing rewards. The validated-data-entry explanation lumped the admin menu form and the employee sold-out toggle in with the add-in-to-cart form; the user caught it and Claude corrected it. The one-card-per-account rule left no way to give a gift card to a friend; the user found that gap after the open-questions review. The `/export` was taken before the later decisions, so it doesn't include them. The 11 open-question fixes in the PRD are still proposals the user hasn't confirmed.

