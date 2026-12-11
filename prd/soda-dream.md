# PRD: Soda Dream Online Ordering

## Problem Statement

Soda Dream is a drink-and-treat shop with long lines at busy times. Customers can't order ahead, so they wait in line to order and wait again for their drink. Regulars want to earn and spend loyalty points, but walk-in customers often don't have an online account, and there is no single place where a customer's points, gift cards, and orders live.

Staff have no shared view of what to make next. Online and walk-in orders arrive through different channels, nobody can tell at a glance which order is due or late, and cancellations and refunds are handled by memory. Admins have no easy way to keep the menu, prices, photos, and store hours up to date, or to pause online orders when the shop is overwhelmed.

## Solution

A Django web app with three roles: customer, employee, and admin.

- **Customers** browse a menu with category tabs, customize drinks (sizes, add-ins, or Build Your Own), choose a 15-minute pickup slot for today or tomorrow, apply rewards and gift cards, pay by card, and track the order live until pickup. They can see their own order history, points history, and gift cards, and give a gift card away.
- **Employees** work from a live order board that shows what is due, late, or waiting. They move orders forward with one tap, cancel orders with a required reason (refunds are automatic), and ring up walk-ins on a fast point-of-sale screen that links rewards by phone number, redeems rewards, and records cash, store-terminal, or gift card payments. They can mark items sold out.
- **Admins** can do everything employees can, plus manage menu items (with photos, sizes, and prices), add-ins, store settings, and slot overrides, including a one-click "pause online orders" button.

Everything customer-related is tied to a rewards account identified by a unique phone number. That lets walk-ins earn points without an online login, and lets those points carry over once they sign up and verify their phone.

## User Stories

### Customer: account and identity
1. As a customer, I want to sign up with my name, email, password, and phone number, so that I can order online and earn points.
2. As a customer, I want to verify my phone number with a 6-digit code, so that nobody else can claim my rewards account.
3. As a customer who has earned points in-store, I want my verified online account to link to my existing in-store rewards account, so that my points and gift cards carry over.
4. As an unverified customer, I want a clear banner telling me to verify my phone, so that I know why I can't check out yet.
5. As a customer, I want to request a new code after 60 seconds if mine didn't arrive, so that I'm not stuck.
6. ~~As a customer, I want to change my phone number by verifying the new number with a code, so that my rewards account moves with me.~~ (Removed 2026-12-10; see Further Notes.)
7. ~~As a customer, I want to be told if my new phone number already has its own rewards account, so that I know to ask staff.~~ (Removed 2026-12-10; see Further Notes.)
8. As a customer, I want to log in and out, so that my account stays private.

### Customer: menu
9. As a customer, I want to browse the menu by category tabs, including an "All" tab, so that I can find what I want quickly.
10. As a customer, I want each tab to show how many items match my search, so that I know where to look.
11. As a customer, I want to search the menu by name or description, so that I can find a specific drink.
12. As a customer, I want to sort the menu by menu order, name, or price, so that I can compare options.
13. As a customer, I want the menu paginated, so that the page stays fast and readable.
14. As a customer, I want my search, filter, sort, and page kept in the URL, so that refresh and the back button work.
15. As a customer, I want sold-out items to stay visible but faded and marked "Sold out", so that I know they're unavailable for now rather than gone.
16. As a customer, I want to see a photo, description, and starting price on each menu card, so that I can decide what to order.

### Customer: customizing and cart
17. As a customer, I want to choose a size for a drink, so that I get the amount I want at the right price.
18. As a customer, I want to add add-ins and extra pumps (for example 2× vanilla), so that my drink tastes how I like it.
19. As a customer, I want only add-ins that make sense for an item to appear, so that I can't order nonsense combinations.
20. As a customer, I want sold-out add-ins shown as unavailable, so that I don't pick them.
21. As a customer, I want to build my own drink by choosing a size, exactly one base soda, and any flavors, so that I can make something that isn't on the menu.
22. As a customer, I want a short confirmation with a "View cart" link after adding an item, so that I can keep browsing.
23. As a customer, I want my cart saved to my account, so that it is still there if I come back later or after hours.
24. As a customer, I want to edit, change the quantity of, or remove a cart line, so that I can fix mistakes.
25. As a customer, I want add-ins shown as small text under each item with their prices, so that I can see what I'm paying for.

### Customer: checkout
26. As a customer, I want one checkout page with my cart, pickup time, rewards and gift cards, totals, and payment, so that I can finish my order in one place.
27. As a customer, I want to choose a pickup time from 15-minute slots today or tomorrow, with today's starting at least 15 minutes from now, so that the shop has time to make my order and I can order tomorrow's pickup after hours.
28. As a customer, I want full pickup times hidden and nearly full ones marked "1 left", so that I choose a time that will work.
29. As a customer, I want to be told when no pickup times are left today or tomorrow and when online ordering reopens, so that I'm not confused.
30. As a customer, I want to redeem points for a reward item that fits my cart, so that I get my free drink or cookie.
31. As a customer, I want the 3 cheapest add-in units free on a reward drink, so that my reward feels generous.
32. As a customer, I want to use a gift card saved to my account, so that I can pay with it.
33. As a customer, I want to add a gift card code at checkout, so that a card I received is saved to my account.
34. As a customer, I want totals (subtotal, rewards discount, 8.25% tax, gift card, amount due on card) to update as I make choices, so that I always know what I'll pay.
35. As a customer, I want to pay the remaining amount with a card on the checkout page, so that I don't leave the site.
36. As a customer, I want to skip the card step when my gift card covers the whole total, so that checkout is quicker.
37. As a customer, I want my points and gift card balance charged only after my card is approved, so that a failed payment doesn't cost me anything.
38. As a customer, I want an automatic refund and a clear message if my pickup time filled up or an item sold out while I was paying, so that I'm never charged for an order that can't be made.
39. As a customer, I want refreshing the confirmation page to never place my order twice, so that I'm not double-charged.
40. As a customer, I want a confirmation page with my order number, pickup time, and payment breakdown, so that I know my order went through.

### Customer: tracking, history, rewards, gift cards
41. As a customer, I want my current order's status (Placed → Preparing → Ready → Picked up) to update on its own, so that I know when to head over.
42. As a customer, I want a list of my past orders with a status filter and pages, so that I can find an old order.
43. As a customer, I want to open a receipt for any past order, including cancel reasons and refunds, so that I understand what happened.
44. As a customer, I want my points balance shown in the Rewards navbar button, so that I always see it.
45. As a customer, I want to see which rewards I can afford and how close I am to the others, so that I'm motivated to come back.
46. As a customer, I want a points history showing every earn, redemption, refund, and staff adjustment, so that I can trust my balance.
47. As a customer, I want to earn 1 point per dollar spent (before tax, after discounts) when I pick up my order, so that loyalty pays off.
48. As a customer, I want my gift cards listed with balances and their transaction history, so that I know what each card has left.
49. As a customer, I want used-up gift cards hidden automatically, so that my list stays clean.
50. As a customer, I want to give a partly used gift card away so that a friend can claim it with its code.
51. As a customer, I want to see only my own orders, points, and gift cards, so that my information stays private.

### Employee: live board
52. As an employee, I want a live board with Placed, Preparing, and Ready columns, so that I can see the whole shift at a glance.
53. As an employee, I want new orders to appear on their own with a "NEW" badge, so that I don't miss them.
54. As an employee, I want each card colored and labeled by urgency (due in X min, X min late, waiting X min), so that I make the right drink next.
55. As an employee, I want orders scheduled more than 30 minutes ahead kept in a collapsed "Upcoming" lane, so that they don't crowd the urgent work.
56. As an employee, I want Ready cards to show how long they've been waiting, so that I notice orders nobody has picked up.
57. As an employee, I want to find an order on the board by name, phone, or order number, so that I can help a customer at the counter.
58. As an employee, I want a one-tap button to move an order to its next status, so that I can keep up during a rush.
59. As an employee, I want to open an order's details (items, add-ins, notes, rewards, payments, status timeline), so that I can answer questions.
60. As an employee, I want cancel to live inside the detail drawer and require a reason, so that I don't cancel orders by accident.
61. As an employee, I want cancelling to refund points, gift card balance, and card payments automatically, and to tell me how much cash or terminal money to return, so that refunds are correct.
62. As an employee, I want a cancel that can't refund a card to fail without changing anything, so that an order is never half-cancelled.
63. As an employee, I want an order history page with search, status, type, and day filters, sorting, and pages, so that I can look up any past order.
64. As an employee, I want the board to keep my filters and not jump while I'm typing, so that auto-refresh doesn't get in my way.

### Employee: point of sale
65. As an employee, I want a POS screen with item buttons on the left and a live ticket on the right, so that I can ring up walk-ins quickly.
66. As an employee, I want a Popular tab shown first and an item search, so that most orders take one tap.
67. As an employee, I want food to go straight onto the ticket and drinks to open a size and add-in picker, so that each item takes as few taps as possible.
68. As an employee, I want to tap a ticket line to edit it, so that I can fix mistakes without starting over.
69. As an employee, I want to add a note to a line (for example "light ice" or "nut allergy"), so that the drink is made right.
70. As an employee, I want to look up a customer's rewards account by phone, or create one if it doesn't exist, so that walk-ins earn points.
71. As an employee, I want a reminder to confirm the customer's name before redeeming their points, so that I don't spend someone else's points.
72. As an employee, I want to redeem a customer's reward on an eligible ticket line, so that they get their free item in-store.
73. As an employee, I want to enter a name for the order, so that the board shows who it's for.
74. As an employee, I want to apply a gift card by code and then record cash (with change due) or a store-terminal card for the rest, so that every payment is recorded.
75. As an employee, I want the Send button disabled until payment covers the total, so that I can't send an unpaid order.
76. As an employee, I want in-store orders to go straight to Preparing on the board, so that walk-ins wait less.
77. As an employee, I want a large completion screen showing the change due and the customer's name, so that I give the right change.
78. As an employee, I want to confirm before clearing a ticket that has items, so that I don't lose an order by accident.
79. As an employee, I want to mark a menu item or add-in as sold out (and back), so that customers can't order it.

### Admin
80. As an admin, I want to create, edit, and archive menu items with a photo, category, description, sizes and prices, allowed add-in categories, and a popular flag, so that the menu stays current.
81. As an admin, I want items that have ever been ordered to be archived rather than deleted, so that order history and reports stay correct.
82. As an admin, I want to manage add-ins and their prices, so that customization stays accurate.
83. As an admin, I want to create slot overrides for a date and time window with a capacity (0 = closed) and a reason, so that I can handle rushes, special events, early closes, and holidays.
84. As an admin, I want overlapping overrides to be rejected, so that the slot rules are never ambiguous.
85. As an admin, I want a one-click "Pause online orders for the rest of today" button, so that I can react quickly when the shop is overwhelmed.
86. As an admin, I want existing bookings kept when I add an override, so that customers who already ordered aren't affected.
87. As an admin, I want to edit store settings (tax rate, minimum lead time, upcoming window, default slot capacity), so that I can tune the shop without code changes.
88. As an admin, I want to manage sizes, menu categories, add-in categories (with required min/max choices), reward items, store hours, and user roles, so that the shop's setup data is correct.
89. As an admin, I want to promote a user to employee or admin, so that new staff can use the staff screens.

### Grader / developer
90. As a grader, I want a single command that seeds a realistic demo shop with logins for each role and today's orders, so that I can try every workflow right away.
91. As a grader, I want checkout to still work with the seeded gift card when Stripe keys aren't configured, so that I can finish an order without my own keys.

## Implementation Decisions

### Stack and project structure
- Python, Django, SQLite; uv for packages; Tailwind CSS + DaisyUI via django-tailwind-cli; HTMX + django-htmx for partial updates; Ruff for lint and format; pytest, pytest-django, and factory_boy for tests; Pillow for photos; Stripe (test mode) for card payments.
- A custom User model (subclassing Django's abstract user) is created before the first migration.
- Four Django apps, split by area of the business:
  - **accounts:** User, RewardsAccount, PointsTransaction; signup, phone verification, and linking.
  - **menu:** MenuCategory, MenuItem, Size, MenuItemSize, AddInCategory, AddIn, RewardItem; the menu query function; sold-out toggles; admin menu forms.
  - **orders:** Order, OrderItem, OrderItemAddIn, OrderStatusChange, StoreHours, SlotOverride, StoreSettings; cart, status changes, available slots, checkout services, the staff order query function.
  - **payments:** Payment, GiftCard, GiftCardTransaction; the Stripe gateway wrapper; gift card redeem, reload, claim, and release.
- Links between apps that would create circular imports use string model references.
- Settings live in a `config` project package next to the apps. Time zone is America/Chicago with timezone-aware datetimes.

### Code design
- Rules about one record are **model methods** (for example changing status, calculating totals, redeeming a gift card, spending points, validating add-ins, urgency).
- Workflows that touch several models are **service functions** (for example placing an online order, creating an in-store order, cancelling an order, verifying a phone, linking a rewards account), each wrapped in a single database transaction.
- Views stay thin: read the form, call the service, render the result.
- **Class-based generic views** for plain admin create/edit/archive pages. **Function-based views** for workflow and HTMX pages (menu, checkout, board, POS, status changes, account pages).
- A shared role-check helper backs both a role-required decorator and a matching mixin.
- Validation lives in model `clean()` methods and shared ModelForms, which Django admin reuses, so pages can later move from Django admin to custom pages without changing any rules.

### Roles and access control
- User has a `role` field: customer (default), employee, or admin. Only admins have Django's `is_staff`, so only admins can open Django admin.
- Three layers of enforcement:
  1. View decorators and mixins. Logged-out users are redirected to login; a user with the wrong role gets a 403.
  2. Ownership via a `visible_to(user)` queryset method on orders, gift cards, and points. Staff see everything, customers see only records linked to their rewards account, and anything else returns 404.
  3. Model methods and services take the acting user and raise PermissionDenied themselves (for example a customer changing status, or spending another account's points).
- Customers can't cancel orders. Only employees and admins can change status or cancel.

### Data model (20 models; key fields and rules)
- **User:** role; phone verification fields (verified-at timestamp, hashed code, code expiry, attempt count).
- **RewardsAccount:** unique phone number; optional walk-in name; optional one-to-one link to User (set to null if the user is deleted); saved points balance. Employees can create one with just a phone number (and optionally a name).
- **MenuCategory:** name, display order, active flag. Includes a "Build Your Own" category.
- **MenuItem:** category; description; photo; sold-out flag; active (archive) flag; popular flag; many-to-many to the add-in categories it allows.
- **Size:** a shared list with display order. **MenuItemSize:** a through model (item, size, price). Order lines point at a MenuItemSize.
- **AddInCategory:** name; minimum and maximum choices (Bases = exactly 1; others optional and unlimited). **AddIn:** category (one-to-many, PROTECT); price (flat across sizes); sold-out flag; active flag.
- **Order:** status (cart, placed, preparing, ready, picked_up, cancelled); order type (online or in-store); placed-by user; optional rewards account; customer name; pickup time (a plain field, null for in-store); snapshots of subtotal, discount total, tax, and total; while a cart, the gift card chosen at checkout (optional). Each user has at most one cart-status order, enforced by a database constraint. A custom manager hides carts from staff lists.
- **OrderItem:** order; MenuItemSize; quantity; unit price at purchase; optional reward item and points spent; optional note (up to 60 characters).
- **OrderItemAddIn:** a through model with quantity, price at purchase, name at purchase, and free quantity.
- **OrderStatusChange:** order; from and to status; changed-by user; timestamp; reason (required when cancelling).
- **StoreHours:** day of week, open time, close time, max orders per slot.
- **SlotOverride:** date, start and end time, max orders (0 = closed), reason, created-by user. Overlapping overrides are blocked on save. They can extend, reduce, or close hours.
- **Payment:** optional order (so online gift card sales can be added later); method (Stripe card, store card, cash, gift card); amount (refunds are negative rows); optional gift card; card last 4; processor ID; timestamp.
- **GiftCard:** unique code; balance; active flag (inactive at $0 and reactivated on reload or refund); optional owner rewards account; never expires.
- **GiftCardTransaction:** gift card; type (issue, reload, redeem, refund, release, claim; purchase reserved for later); amount; balance before and after; optional payment.
- **PointsTransaction:** rewards account; type (earn, redeem, adjust/refund); signed points; optional order; optional created-by user.
- **RewardItem:** name; points cost; many-to-many to eligible menu categories (includes Build Your Own); optional size (blank means any size); number of free add-ins (default 3); active flag.
- **StoreSettings:** a single-row model holding tax rate (8.25%), minimum lead time (15 minutes), upcoming window (30 minutes), and default slot capacity.
- **Delete behavior:** menu, size, add-in, and reward models use PROTECT plus archiving. Items that have been ordered can't be deleted, only archived, and archiving is separate from sold out. Lines under an order cascade when the order is deleted (removing abandoned carts). Links to User use PROTECT, and staff are deactivated rather than deleted.

### Business rules
- **Pricing:** line price = size price + add-ins (flat prices, quantities counted), times quantity. Tax is calculated on the subtotal minus discounts. All prices, names, and totals are snapshotted, so receipts never change.
- **Rewards:** a reward line's base price is $0. On a reward drink, the 3 cheapest add-in units are free, extra pumps count as separate units, and Bases don't count. A reward must match the eligible categories and, if set, the size. Editing a line re-checks eligibility and removes the reward if it no longer qualifies.
- **Points:** 1 point per dollar of the pre-tax amount after discounts, posted once per order at pickup. Redeemed points are deducted when the order is placed and refunded on cancel. Every change writes a PointsTransaction and updates the saved balance in the same transaction.
- **Gift cards:** a balance and ledger, updated together. A card owned by another account can't be claimed. Releasing a card clears its owner and shows the code once. $0 cards can't be released and are hidden from customers. Unclaimed cards can still be used at the counter by code.
- **Add-in validation:** only add-ins from the item's allowed categories, every category's min/max respected (a Build Your Own drink needs exactly one base), and sold-out add-ins rejected. Checked on the server.
- **Sold out:** sold-out items are visible to customers but can't be added. The server re-checks when adding to the cart and again at checkout. Sold out isn't tied to a day (the UI says "Sold out", not "sold out today"): an item stays sold out until staff mark it back in stock.
- **Status flow:** cart → placed → preparing → ready → picked_up, plus cancelled from any active status. Moves only go forward. In-store orders start at preparing. Every change goes through one status-change method that records an OrderStatusChange.
- **Pickup slots:** 15-minute slots for today and tomorrow, built from each day's StoreHours and adjusted by SlotOverrides. Nothing further ahead. Today's earliest slot is at least the minimum lead time from now, rounded up; tomorrow is bookable from opening. Only placed, preparing, and ready orders count toward capacity. Full slots are hidden. Checkout groups slots under "Today" and "Tomorrow" headings. If neither day has a slot left, checkout shows when ordering reopens; carts still work.
- **Urgency (board display):** amber when due within 10 minutes or a walk-in has waited more than 5 minutes; red when late, a walk-in has waited more than 10 minutes, or an order has sat in Ready for more than 10 minutes. Placed orders with pickup beyond the upcoming window show in the Upcoming lane.

### Online checkout and payment flow
- One single-column checkout page: pickup time → editable cart → rewards and gift card → totals → payment. Each section is an HTMX partial, and totals and the Pay button update as choices change.
- Every checkout choice is saved on the cart order as it's made: pickup time on the order, rewards on the order lines (reward item and points spent), and the chosen gift card on the order. Nothing is kept only in the session or the form. Completing payment needs only the order, so the same completion code works without the customer's browser session.
- Clicking Pay re-validates the cart and creates or updates a Stripe PaymentIntent for the amount left after rewards and the gift card. If nothing is left to pay, Stripe is skipped.
- The Stripe Payment Element runs in the page. Its return URL triggers server-side verification: the PaymentIntent succeeded, the amount matches, and it belongs to this cart. Only then does the place-online-order service run.
- That service re-checks sold-out items, slot capacity, the gift card balance, and the points balance inside one transaction. It then writes all ledger rows, Payments, and the status change together. If anything fails after the card was charged, the card is refunded automatically and the customer sees a message.
- Completion is idempotent and safe under concurrent requests (reload, double-click, or a later webhook). The place-online-order service locks the cart order row (`select_for_update()`) at the start of its transaction. If the order is no longer a cart, it does nothing and the completion page shows the existing order. An existing Payment with the same processor ID is a secondary check. There's no plain unique constraint on processor ID, because refund rows are negative Payments that reuse the same Stripe ID.
- All Stripe calls go through a small gateway module, which tests replace with a fake. If Stripe keys aren't configured, checkout shows a message and gift-card-only orders still work.
- The gateway's interface is processor-neutral. Functions take and return plain values: amounts in cents, the order ID, the processor's payment ID, and a small result object with status, processor ID, card last 4, and an error message. Stripe objects, IDs other than the payment ID, and Stripe exceptions never leave the gateway module. This keeps a later switch to another processor (such as Square) limited to the gateway and the checkout page's card form. See `research/square-vs-stripe-demo-payments.md`.
- A refund result's status is `succeeded`, `pending`, or `failed`. Callers handle all three, even though Stripe test mode rarely returns `pending`. A `pending` refund counts as accepted: cancellation goes ahead and writes the negative Payment row. Only `failed` stops the cancel.

### Cancellation
- The cancel service checks permission, an active status, and a required reason. It refunds through Stripe first if needed; if that fails, nothing changes. Then, in one transaction, it adds the spent points back, restores the gift card balance (reactivating the card), writes negative Payment rows for each payment (telling the employee what cash or terminal amount to return), and records the cancelled status with its reason. Afterward, the order's payments add up to $0.

### In-store (POS)
- The draft is an Order with status cart, type in-store, and placed-by the employee, with one draft per employee. It uses the same pricing, reward, and validation methods as online orders, and finishing calls the create-in-store-order service.
- Payment is recorded, not charged: an optional gift card is redeemed for real, then cash (with an amount received and change due; only the order's share is stored) or a store-terminal card covers the rest. A shared rule checks that payments add up to the order total.
- Rewards lookup is by phone, with "create account" when the number isn't found. Every redemption records the employee as created-by.

### Phone verification (simulated SMS)
- Every signup must verify its phone before checking out or linking to a rewards account. A 6-digit code is sent through a small SMS module whose development backend prints to the console. The code is stored hashed, expires in 10 minutes, allows 5 attempts, and can be resent after 60 seconds.
- Once verified, the account links to the existing rewards account for that phone (keeping its points and cards) or a new one is created.

### Pages and UI
- **Customer navbar:** Menu · Orders · Rewards (with the points count inside the button) · Account · Cart.
- **Menu:** category tabs with All and match counts; a card grid of 12 per page; compact search and sort on the heading row; the category badge on cards only on the All tab; sold-out cards faded.
- **Orders page:** live tracker (polls every 15 seconds and stops when finished) plus past orders with a status filter, pagination, and a receipt view. **Rewards page:** balance, reward items, points history. **Account page:** profile and gift cards (history, give away, add code).
- **Staff:** a live board (polls every 10 seconds and pauses while typing) with urgency colors and countdowns, an Upcoming lane, a Find order box, ready timers, and a detail drawer shared with the history page; the order history page is the staff "main list"; the POS screen (search, Popular tab, Build Your Own, tap-to-edit, notes, customer name, completion screen); sold-out toggles.
- **Admin:** custom management pages for menu items (photo, sizes formset, allowed add-in categories, popular, archive), add-ins, slot overrides (with "Pause online orders today"), and store settings. Django admin handles sizes, menu categories, add-in categories, reward items, store hours, and user roles.
- **Search, sort, filter, pagination:** both main lists (customer menu, staff order history) use a plain Django form, a dedicated query function with a whitelist of allowed sorts, and Django's Paginator. Choices live in URL query parameters, and the same view returns either the full page or just the results partial for HTMX requests.

### Testing and verification
- Tests first (red → green → refactor) for model methods, services, and query functions: pricing and free add-ins, add-in validation, status transitions, cancel refunds, slot capacity and overrides, lead time, points and gift card ledgers, gift card claim and release, phone verification and linking, menu and order query functions, and `visible_to`.
- View tests for access rules (redirect, 403, 404) and HTMX partial responses. Templates and styling are checked by hand in the browser against a browser-check checklist.
- Each plan phase is committed as one whole commit once its acceptance criteria are met, rather than separate failing-test and passing-feature commits.

### Demo and running locally
- A `seed_demo` management command, built on the test factories, creates the full menu (including Build Your Own and some sold-out items), rewards, store hours, settings, admin/employee/customer logins (the demo password comes from an environment variable), today's orders in every status, a walk-in-only rewards account, and an unclaimed gift card. It has a reset option.
- The app runs locally only. Secrets (secret key, debug, allowed hosts, Stripe keys, demo password) come from a `.env` file, and a committed `.env.example` lists the variable names. The README has a Demo section with the logins and the Stripe test card.

## Out of Scope

- Real SMS delivery (verification logic is real; delivery is simulated through the console).
- Stripe webhooks (stretch goal). If a customer closes the tab after paying but before the redirect, the order isn't placed. This is a known, documented gap, and a `payment_intent.succeeded` webhook is the fix. Saving checkout choices on the order and locking the order row during completion are in scope now, so a webhook can be added later without changing the checkout logic. See `research/stripe-demo-payments.md`, section 9.
- Selling gift cards online (the models are prepared: optional order on Payment, and a reserved purchase transaction type).
- Merging two existing rewards accounts.
- Customers changing their own phone number (removed 2026-12-10; see Further Notes).
- Booking pickups beyond tomorrow.
- Per-slot custom capacity beyond StoreHours defaults and SlotOverrides.
- Per-size sold-out flags, size-based add-in prices, and per-category tax rates.
- Linking menu items to the ingredients they use, so marking an ingredient sold out (for example the Root Beer base) also marks the items that need it (Root Beer Float). For now staff mark each one. Possible addition after Phase 23.
- Hosting or deployment. Local only.
- Automated browser tests (Playwright). Browser checks are manual.
- Drag-and-drop on the staff board, and undoing a status change.
- Parking tickets, splitting cash with card on one order, and re-ordering a customer's "usual" on the POS.
- Real-time push (WebSockets). Polling is used instead.
- Emailed receipts, printed tickets, and sound or tab-title alerts for new orders.

## Further Notes

- This PRD combines two planning sessions: the data model session (2026-11-28) and the workflow, UI, and architecture session (2026-11-30). The earlier PRD file was missing from the repository, so this document replaces it.
- UI directions were chosen from clickable prototypes kept in the prototypes folder (customer menu D1, staff board B2, POS B2, customer checkout C, customer account B). Each prototype file records the decision and why at the top. Prototypes are throwaway references, not code to reuse.
- The earlier session listed 11 open questions with proposed fixes that were never confirmed. Their content isn't recoverable, but the main risks they likely covered (rewards account takeover, cancel refunds, slot races, sold-out items during checkout, double placement on reload) are resolved by decisions in this PRD.
- Be upfront in the project write-up that SMS delivery is simulated and that webhooks are deliberately left out as a stretch goal (unless built), so graders read them as decisions rather than gaps.
- Admin screens split between custom pages and Django admin can move later without changing models or validation, because the rules live in model `clean()` methods and shared forms.
- Changed during Phase 7 (2026-12-09): pickup booking was widened from today only to today or tomorrow, so customers can order after hours for the next morning. Sold-out labels drop "today".
- Changed during Phase 18 (2026-12-10): RewardsAccount gained an optional walk-in name, so staff can confirm who they're redeeming points for. Staff can enter it when creating the account or edit it on the POS, and the first in-store order fills it in from the ticket's name if it's blank (an existing name is never overwritten automatically). Once the account links to an online account, that account's name is shown instead.
- Changed before Phase 19 (2026-12-10): customers can no longer change their own phone number. User stories 6 and 7 and plan Phase 20 were removed; a customer's phone stays fixed after signup verification. The reason is recorded under Phase 20 in `plans/soda-dream.md`.
