# Stripe and demo card payments for Soda Dream

Research date: 2026-11-30. Every claim below cites the primary source it came from (see [Sources](#sources)). Items I could not verify are listed in [Unverified / open items](#unverified--open-items).

Context: the PRD (`prd/soda-dream.md`) already picks **Stripe in test mode**. It uses the **Payment Element with a PaymentIntent**, checks the payment on the server from the `return_url`, and sends every Stripe call through a gateway module that tests replace with a fake. Webhooks are listed as a known gap. User story 91 requires gift-card-only checkout to still work when no Stripe keys are set.

---

## TL;DR

**1. Is Stripe a good platform for a demo/test payment method?** Yes. Every Stripe account comes with a sandbox (test mode) where "card networks and payment providers don't process payments" and API calls return simulated objects [S2]. Stripe publishes test cards for success, specific declines, and 3D Secure [S1], a CLI that forwards webhooks to localhost [S5], and an official Python library [S8]. Testing needs no business verification: "After creating a Stripe account, you can test Stripe services in a sandbox. To use a service in live mode, verify your business" [S3].

**2. Can it process real cards or only demos?** It can do both, but each happens in a separate mode with separate keys.
- **Sandbox/test mode** (`pk_test_`, `sk_test_`, `rk_test_` keys) accepts only test cards. "You can't accept real payment methods" [S2], and test transactions "don't move funds" [S1]. Using `4242 4242 4242 4242` with any future expiry and any CVC succeeds [S1].
- **Live mode** (`pk_live_`, `sk_live_` keys) processes real cards and real money [S2]. To turn it on, you verify your business through KYC: business details, product, and your relationship to the business. Customers see public details such as business name, support contact, and statement descriptor [S3].
- **Cost:** standard pricing is 2.9% + 30¢ per successful domestic card charge, with no setup or monthly fees [S4]. The pricing page doesn't mention test mode, but sandbox payments move no money [S1][S2], so no charge happens. I found no statement that says "test mode is free" outright; see Unverified.
- Stripe's terms also forbid testing live mode with real cards: "The Stripe Services Agreement prohibits testing in live mode using real payment method details" [S1].

**3. Best practice for Django?**
- Collect card data only through Stripe's UI: hosted Checkout, the embedded form, or Elements/Payment Element. Card data then "never touches your servers," which keeps you at the lightest PCI questionnaire, SAQ A [S12].
- Use the official `stripe` Python package and its `StripeClient` [S8].
- Always calculate the amount on the server [S10].
- Confirm payment on the server, and use webhooks with signature verification to drive fulfillment. Test them locally with `stripe listen` [S5][S9].
- Never build your own card-number form, even a fake one. See section 5.
- **For this class project:** keep the PRD's design (Payment Element + PaymentIntent in test mode, a gateway wrapper, and a fake in tests). If time allows, add the `payment_intent.succeeded` webhook to close the documented gap. Stripe now recommends Checkout Sessions over PaymentIntents for most new integrations [S7]. The PRD's custom totals (rewards, gift-card split, 8.25% tax) are exactly the case where PaymentIntents fit: you "calculate the final amount ... in your own code" [S7]. You don't need dj-stripe.

---

## 1. Stripe test mode vs live mode

| | Sandbox / test mode | Live mode |
|---|---|---|
| Keys | `pk_test_…`, `sk_test_…`, `rk_test_…` [S2] | `pk_live_…`, `sk_live_…`, `rk_live_…` [S2] |
| Card networks | "don't process payments"; API calls return simulated objects [S2] | "card networks and payment providers do process payments" [S2] |
| Cards accepted | Test cards only; "You can't accept real payment methods" [S2] | Real cards [S2] |
| Money movement | None: test transactions "don't move funds" [S1] | Real; 2.9% + 30¢ per domestic card charge [S4] |
| Requirement | A Stripe account [S3] | Business verification and activation (KYC) [S3] |

- Objects don't cross between modes. For example, a sandbox product "can't be part of a live mode payment" [S2].
- Stripe now encourages separate **general sandboxes** for new integrations, with separate ones for local development and CI [S6].
- The Stripe docs also say you can run `stripe sandbox create` to provision an anonymous sandbox with working API keys, and that this "doesn't require account registration" [S6][S7]. That statement is aimed at coding agents. I did not test it; a normal free account is the documented route for people.
- Mixing modes gives specific errors. The Payment Element shows built-in messages for `live_mode_test_card` and `test_mode_live_card` [S11].

### Key handling
- The publishable key is safe in front-end code. The secret key has unrestricted permissions, and Stripe recommends restricted keys (`rk_…`) for new uses [S2].
- "Don't put keys in source code or configuration files checked into version control." If you have no vault, use environment variables [S2]. This matches the PRD's `.env` and `.env.example` plan.
- The webhook signing secret (`whsec_…`) is separate from the API keys [S2].

## 2. Test cards (Stripe)

From the Stripe testing page [S1]:

- **Success:** `4242 4242 4242 4242` (Visa), any future expiry (for example `12/34`), any 3-digit CVC (4 digits for Amex). Stripe skips the CVC check if you leave it out.
- **Declines:**

  | Card | Result |
  |---|---|
  | `4000 0000 0000 0002` | generic_decline |
  | `4000 0000 0000 9995` | insufficient_funds |
  | `4000 0000 0000 9987` | lost_card |
  | `4000 0000 0000 9979` | stolen_card |
  | `4000 0000 0000 0069` | expired_card |
  | `4000 0000 0000 0127` | incorrect_cvc |
  | `4000 0000 0000 0119` | processing_error |
  | `4242 4242 4242 4241` | incorrect_number |

- **3D Secure:** `4000 0027 6000 3184` always requires authentication. `4000 0084 0000 0027` requires 3DS and succeeds (US-issued).
- **Server-side test code:** Stripe recommends PaymentMethod IDs such as `pm_card_visa` over raw numbers: "We don't recommend using card numbers directly in API calls or server-side code, even in testing environments."

Useful Soda Dream demo cases:
- `4242…` for the happy path.
- `4000 0000 0000 9995` to show that a declined card spends no points or gift-card balance (user story 37).
- `4000 0027 6000 3184` to exercise the `return_url` redirect path.

## 3. Integration options (Stripe)

Stripe lists these web payment UIs [S13]:
- Payment Links (no code)
- Checkout **full page** (recommended; redirect to or embed a prebuilt page)
- Checkout **embedded form**
- **Elements** (a custom page built with the Payment Element)

Two server APIs sit behind them [S7]:

| | Checkout Sessions API | Payment Intents API |
|---|---|---|
| Stripe's stance | "recommended API for most developers" | "lower-level ... requires significantly more code and ongoing maintenance" |
| UI | Hosted page, embedded form, or Elements | Elements only |
| Tax, discounts, line items | Built in | You calculate the final amount yourself |
| Webhooks | Full checkout lifecycle | Payment status events only |
| Expiry | Sessions expire after 24 h | No automatic expiration |

The Payment Element works with either API. Use Payment Intents "If you need to own your checkout flow end-to-end ... pass in a final amount and build all checkout logic yourself" [S11].

**Fit for Soda Dream:**
- The PRD computes subtotal, rewards discount, 8.25% tax, and gift-card split itself, then charges only the remainder. It also wants the card form inline on one HTMX checkout page (user story 35).
- That matches the PaymentIntents + Payment Element "own your checkout" profile [S7][S11].
- Hosted Checkout would be less code [S7]. It would take the customer off the site, which conflicts with user story 35, and it would duplicate the app's own totals logic.

### PaymentIntent flow (as Stripe documents it)
From the Payment Intents quickstart [S10]:
1. Calculate the order total on the server. "Never trust an amount supplied by the client."
2. Create the PaymentIntent server-side with `automatic_payment_methods`, and return only its `client_secret`.
3. The client mounts the Payment Element and calls `stripe.confirmPayment` with a `return_url`.
4. On the return page, Stripe.js appends a `payment_intent` query parameter. Use it to retrieve the status and decide what to show.
5. Run post-payment actions (order confirmation, logging the sale) from webhook events; Stripe recommends handling `payment_intent.succeeded`.

The PRD covers steps 1 through 4. Its server-side check (PaymentIntent succeeded, amount matches, belongs to this cart) is sound. Its idempotency rule was later tightened to lock the order row (see section 9).

## 4. Webhooks and the Stripe CLI

**Why webhooks.** Stripe's fulfillment guide says: "You can't rely on triggering fulfillment only from your checkout landing page, because it's not guaranteed customers visit that page. For example, a customer can pay successfully and then lose their internet connection before your landing page loads." The recommended pattern is to call one idempotent fulfillment function from *both* the webhook and the landing page. Stripe notes the function "might be called multiple times, possibly concurrently" [S9]. That guide is written for Checkout Sessions, but the same reasoning applies to the PRD's PaymentIntent gap. The Payment Intents quickstart also points to webhooks for post-payment work [S10].

**Handler requirements** [S5]:
- Accept POST.
- Verify the `Stripe-Signature` header against the `whsec_` secret using the **raw, unmodified body**.
- Return 2xx quickly.
- Handle duplicate events by tracking event IDs.
- Don't assume events arrive in order.

**Django-specific points:**
- Stripe notes that frameworks like Django check CSRF tokens on POST, so "you might need to exempt the webhooks route from CSRF protection" [S5].
- Django's decorator for this is `django.views.decorators.csrf.csrf_exempt`, which "marks a view as being exempt from the protection ensured by the middleware" [S14].
- Signature verification replaces CSRF as the endpoint's authentication [S5].
- Read `request.body` (the raw bytes) for verification, not parsed data. This follows from Stripe's raw-body requirement [S5].

**Local testing** [S5][S9]:
- Install on Windows: `winget install Stripe.StripeCLI`, or `scoop bucket add stripe https://github.com/stripe/scoop-stripe-cli.git` then `scoop install stripe` [S15].
- `stripe login`
- `stripe listen --all-snapshot --forward-to localhost:8000/payments/webhook/` (requires CLI v1.51.0+). It prints a `whsec_…` signing secret to put in `.env`.
- `stripe trigger payment_intent.succeeded` fires a test event.
- The Python SDK verifies signatures. Stripe's current Python example uses `client.parse_event_notification(body, sig_header, webhook_secret)` for thin events [S5]. The classic snapshot-event helper (`stripe.Webhook.construct_event`) appears in the docs' examples for other languages. I didn't confirm its exact Python signature in the current SDK; see Unverified.
- Sandbox webhook retries: Stripe retries sandbox deliveries "three times over the course of a few hours" (live mode: up to three days) [S5].

## 5. Why not a homemade card form, even a fake one (PCI DSS)

- PCI DSS applies to "all entities that store, process, or transmit cardholder or sensitive authentication data." Handling unredacted card numbers (PANs) yourself "might" require you "to meet more than 300 security controls" [S12].
- With **Checkout or Elements**, "your customers' card information never touches your servers." Stripe maps them to **SAQ A**. Using the API directly with raw card data maps to **SAQ D** [S16].
- The PCI SSC says SAQ A applies only when the payment page is fully outsourced. If "any element of a payment page" comes from the merchant's site, it doesn't qualify [S17]. (That FAQ dates from 2015 and PCI DSS v3; the principle is the same in later SAQ documents, but I didn't read the v4.x SAQ A text.)
- **CVC storage is forbidden after authorization**, "even if that data is encrypted," and customer consent "has no validity for PCI DSS" [S18].
- Stripe gates its raw-card-number APIs behind PCI validation and a review. Creating card tokens server-side requires enabling "raw card data APIs" [S19].
- Stripe also advises against using raw card numbers in server code "even in testing environments" [S1].

**Implication for a student project.** A Django form with card-number/CVC fields is a bad habit even when it only accepts fake numbers:
- It trains the wrong pattern.
- Real users will type real cards into anything that looks like a card form.
- Your database, logs, and error pages (Django's debug page shows POST data) then hold cardholder data.

If you want a "fake payment," fake the *outcome* (approve/decline buttons, or a fake gateway), not the *card entry*.

## 6. dj-stripe

- dj-stripe "implements all of the Stripe models, for Django." It syncs Stripe objects into the database through webhooks and supports PaymentMethods and PaymentIntents [S20].
- Its home page highlights webhook processing with "signature verification, idempotency, and automatic retries" and Django signals for events [S21].
- Requirements per the README: Django >= 5.2, Python >= 3.11. PostgreSQL is recommended, and SQLite is "not recommended for production" (needs >= 3.26) [S20].
- **Verdict for Soda Dream:** overkill. The app already has its own `Payment` and gift-card ledger models and only needs a handful of calls: create/retrieve PaymentIntent and create Refund. Mirroring Stripe's whole object model adds migrations and sync complexity without serving a user story. It's worth it mainly for subscriptions/billing-heavy apps.

## 7. Alternatives

| Provider | Sandbox | Test cards | Python server SDK | Notes |
|---|---|---|---|---|
| **PayPal** | "self-contained, virtual testing environment that simulates the live PayPal production environment"; creates "mock" transactions using sandbox personal/business accounts [S22] | Not covered on the page read | Not checked | Main flow is PayPal-account checkout, which fits a card-at-checkout story less directly |
| **Braintree** (a PayPal company) | Separate sandbox; "only accepts specific test credit card numbers"; nothing transfers to production [S23][S24] | `4111 1111 1111 1111` and others; declines via specific numbers or amounts [S24] | Yes: "Server SDKs for ... Python" [S23] | Solid, but less Django-community material; not verified here |
| **Square** | "a free, isolated server environment"; values "are never charged"; no processing fees; "doesn't accept valid credit cards" [S25][S26] | `4111 1111 1111 1111` (CVV 111), nonces like `cnon:card-nonce-ok` / `cnon:card-nonce-declined` [S26] | Not checked | Good fit for in-person/POS; card-present testing "currently not supported" in sandbox [S26] |
| **No provider (mock)** | n/a | n/a | n/a | See below |

### Pure mock approach (no provider)
No external source governs this; it is a design pattern, not a documented product.
- Define a `PaymentGateway` interface (`create_intent`, `retrieve`, `refund`) with a `FakeGateway` that returns "succeeded" or "declined" based on a demo control. That control should be buttons or a dropdown, never card inputs.
- Store only a fake processor ID and a fake "last 4".
- This is exactly what the PRD already uses for tests (the gateway module replaced by a fake). It could also serve as the no-keys fallback alongside gift-card-only checkout (user story 91).
- Downside: it shows nothing about a real payment integration (redirects, 3DS, declines from a real API), which is often what graders want to see.

## 8. Recommendation for the class project

1. **Stay with Stripe test mode and the PRD's design**: Payment Element + PaymentIntent, an amount the server calculates, server-side verification on the `return_url` page, and idempotent completion that locks the order row (section 9) [S10][S11]. It satisfies "pay on the checkout page without leaving the site" and keeps the app at the SAQ A pattern [S16].
2. **Use the official `stripe` package (`StripeClient`)** inside the existing gateway module. Keep a `FakeGateway` for pytest so tests never hit the network [S8].
3. **Keys in `.env`**, publishable key in the template, and secret/restricted key server-side only. Use a restricted key with PaymentIntents and Refunds permissions if you want to show best practice [S2].
4. **Stretch goal: add one webhook** (`payment_intent.succeeded`).
   - Make it `csrf_exempt` with signature verification [S5][S14].
   - Have it call the same idempotent place-online-order service the return page uses [S9].
   - Demo it with `stripe listen`.
   - This closes the PRD's documented "closed tab" gap.
5. **README demo section**:
   - `4242 4242 4242 4242`, any future date, any CVC.
   - `4000 0000 0000 9995` for a decline.
   - `4000 0027 6000 3184` for 3DS [S1].
6. **Don't** add dj-stripe, and **never** add card/CVC fields to a Django form or model, even for "fake" cards [S16][S18].
7. Alternatives are viable but give no advantage here. Stripe has the best-documented test cards, CLI, and Python SDK for this flow, and the PRD and stack already assume it.

## 9. Closing the "closed tab" gap with `payment_intent.succeeded` (stretch goal)

*Added 2026-11-30 after a follow-up discussion. This section applies sections 3 and 4 to Soda Dream's design. Items without a citation are design reasoning about this codebase, not claims from a source.*

**Status:** stretch goal. The webhook itself is out of scope. The two groundwork changes below were added to the PRD now, because they also make the return-URL path sturdier.

### 9.1 The gap

The PRD's flow (Online checkout and payment flow):

1. The customer clicks Pay, and the server creates or updates a PaymentIntent for the amount left to pay.
2. The Payment Element confirms the payment with Stripe, and Stripe charges the card.
3. Stripe.js sends the browser to the `return_url` [S10].
4. The return view checks the PaymentIntent (succeeded, amount matches, belongs to this cart), then runs `place_online_order`.

Everything after step 2 depends on the browser. If the customer closes the tab, loses signal, or the redirect fails, step 4 never runs. **The card has been charged, but no order exists**, and staff never see it on the board. Stripe warns about exactly this: "it's not guaranteed customers visit that page" [S9].

### 9.2 How a webhook closes it

When the payment succeeds, Stripe sends its own POST to a registered endpoint (e.g. `/payments/webhook/`) with a `payment_intent.succeeded` event that contains the PaymentIntent. It doesn't involve the browser. If the endpoint is down or returns an error, Stripe retries: three times over a few hours in a sandbox, and for up to three days in live mode [S5].

The result is **two ways into one idempotent function**, which is the pattern Stripe recommends [S9]:

```
browser redirect ──► return view ──┐
                                   ├──► complete_paid_order(payment_intent) ──► place_online_order
Stripe webhook ───► webhook view ──┘
```

Whichever arrives first places the order, and the second does nothing. The return view stays, because it gives the customer an instant confirmation page. The webhook is the safety net. Stripe says the function "might be called multiple times, possibly concurrently" [S9], so both paths must be safe to run at once.

### 9.3 What the webhook needs

1. **Order ID in PaymentIntent `metadata`.** The webhook request has no session or logged-in user, so the PaymentIntent has to say which cart it paid for:
   ```python
   client.v1.payment_intents.create(params={
       "amount": amount_cents,
       "currency": "usd",
       "automatic_payment_methods": {"enabled": True},
       "metadata": {"order_id": str(cart.id)},
   })
   ```
   The return view can use the same metadata for its "belongs to this cart" check.
2. **A webhook view.** It's `csrf_exempt` [S14], POST only, and checks the signature against the raw `request.body` [S5]:
   ```python
   @csrf_exempt
   @require_POST
   def stripe_webhook(request):
       if not settings.STRIPE_WEBHOOK_SECRET:          # story 91: no keys → do nothing
           return HttpResponse(status=404)
       try:
           event = gateway.parse_webhook(request.body, request.headers.get("Stripe-Signature", ""))
       except gateway.InvalidWebhook:
           return HttpResponse(status=400)
       if event["type"] == "payment_intent.succeeded":
           complete_paid_order(event["data"]["object"])
       return HttpResponse(status=200)
   ```
   `gateway.parse_webhook` wraps the SDK's verification call, so the test fake can replace it. Confirm the exact SDK function (`stripe.Webhook.construct_event` vs. `client.parse_event_notification`) against the installed stripe-python version; see Unverified.
3. **A shared `complete_paid_order(pi)`.** It moves the return view's checks (status succeeded, amount matches, order matches) into one function that both views call.
4. **Return 2xx quickly** and tolerate duplicate or out-of-order events [S5]. The idempotency in 9.4 covers duplicates. Only `payment_intent.succeeded` is handled, so order doesn't matter here.

### 9.4 Groundwork now in the PRD (in scope)

These were added to the PRD because the return view needs them anyway, and they make the webhook a small add-on later:

- **Race-safe completion.** `place_online_order` locks the cart order row with `select_for_update()` at the start of its transaction. If the order is no longer a cart, it does nothing. This handles reload, double-click, and return view vs. webhook. A plain unique constraint on `Payment.processor_id` was rejected, because refunds are negative Payment rows that reuse the Stripe ID. (A constraint limited to positive Stripe-card rows would also work.) Note: SQLite ignores `select_for_update()` but serializes writes anyway. PostgreSQL honors the row lock.
- **Checkout choices saved on the order.** Pickup time, rewards (on order lines), and the chosen gift card are all saved on the cart order, not in the session. Completion then needs only the order ID, which a webhook can get from metadata.

### 9.5 Edge cases for the webhook

- **Cart changed after paying** (edited in another tab). `complete_paid_order` finds an amount or item mismatch. It should refund through the gateway and log it rather than place a different order. This matches the PRD's existing "refund if anything fails after the card was charged" rule.
- **Slot filled or item sold out** between payment and webhook. This is the same as the return view: the service re-check fails and triggers the automatic refund. A customer who closed the tab won't see the message, so log it for staff.
- **No Stripe keys** (story 91). The endpoint returns 404 and does nothing, and gift-card-only checkout is unaffected.

### 9.6 Local-only caveat

The app runs locally only (PRD), and Stripe can't reach `localhost`. Webhooks arrive only while the Stripe CLI is forwarding them [S5]:

```
stripe listen --forward-to localhost:8000/payments/webhook/
```

It prints a `whsec_…` secret for `.env` as `STRIPE_WEBHOOK_SECRET` (add the name to `.env.example`). A grader running the app normally sees no difference. The webhook's value here is a **demo you run yourself**: pay with `4242 4242 4242 4242`, close the tab before the redirect, and the order still appears on the staff board.

### 9.7 Tests

- `complete_paid_order` with a fake PaymentIntent dict: places once. Calling it a second time does nothing.
- Amount mismatch leads to a refund through the fake gateway, and no order is placed.
- Webhook view: bad signature returns 400, no secret configured returns 404, and a valid `payment_intent.succeeded` places the order.
- Manual: `stripe trigger payment_intent.succeeded` (no matching order, so it should log and return 200) and the closed-tab demo above.

### 9.8 Impact on decided logic

No decided behavior changes. The checkout flow, service, gateway, models (other than the chosen-gift-card field on the cart order), cancel and refund all stay as designed. The webhook adds about one view, one URL, one gateway function, `metadata` on PaymentIntent creation, and tests.

---

## Unverified / open items

- **Test mode is free:** the pricing page doesn't mention test mode [S4]. Sandboxes move no money [S1][S2], so no fees apply in practice, but I found no explicit "test mode is free" sentence.
- **Account requirements for sandbox use:** the docs say you can use sandboxes after creating an account and need verification only for live mode [S3]. Whether signup itself asks for any business info wasn't checked.
- **`stripe sandbox create` (anonymous sandbox, no registration)** is stated in the Stripe docs [S6], but I didn't run it.
- **stripe-python version:** the GitHub README shows Python 3.9+ and mentions a v15 migration guide, but no exact current version [S8]. Check PyPI before pinning.
- **Python snapshot-webhook verification signature** (`stripe.Webhook.construct_event`) was not confirmed in the current Python SDK docs. The docs' Python sample shows `client.parse_event_notification` for thin events [S5].
- **dj-stripe settings** (e.g. `STRIPE_LIVE_MODE`) and current release number: the installation page didn't render for me.
- **PCI SAQ A v4.x wording**: I read the PCI SSC FAQ (v3-era) and Stripe's SAQ mapping, not the current v4.x SAQ A document.
- **PayPal and Square Python SDKs** were not checked.

## Sources

- [S1] Stripe, Testing: https://docs.stripe.com/testing
- [S2] Stripe, API keys: https://docs.stripe.com/keys
- [S3] Stripe, Set up your account (activation): https://docs.stripe.com/get-started/account/activate
- [S4] Stripe, Pricing: https://stripe.com/pricing
- [S5] Stripe, Receive Stripe events in your webhook endpoint: https://docs.stripe.com/webhooks
- [S6] Stripe, Sandboxes: https://docs.stripe.com/sandboxes
- [S7] Stripe, Compare the Checkout Sessions and Payment Intents APIs: https://docs.stripe.com/payments/checkout-sessions-and-payment-intents-comparison
- [S8] stripe-python README: https://github.com/stripe/stripe-python
- [S9] Stripe, Fulfill orders (full page): https://docs.stripe.com/checkout/fulfillment?ui=full-page
- [S10] Stripe, Payment Intents quickstart: https://docs.stripe.com/payments/quickstart-payment-intents
- [S11] Stripe, Payment Element: https://docs.stripe.com/payments/payment-element
- [S12] Stripe, Integration security guide: https://docs.stripe.com/security/guide
- [S13] Stripe, Online payments: https://docs.stripe.com/payments/online-payments
- [S14] Django, Cross Site Request Forgery protection (csrf_exempt): https://docs.djangoproject.com/en/5.2/ref/csrf/
- [S15] Stripe CLI README (installation): https://github.com/stripe/stripe-cli
- [S16] Stripe, Guide to PCI compliance: https://stripe.com/guides/pci-compliance
- [S17] PCI SSC FAQ 1292 (SAQ A for iframe/redirect): https://www.pcisecuritystandards.org/faqs/1292/
- [S18] PCI SSC FAQ, Can card verification codes be stored for card-on-file or recurring transactions?: https://www.pcisecuritystandards.org/faq/articles/Frequently_Asked_Question/can-card-verification-codes-values-be-stored-for-card-on-file-or-recurring-transactions/
- [S19] Stripe API reference, Create a card token: https://docs.stripe.com/api/tokens/create_card ; Stripe, Import 3D Secure results: https://docs.stripe.com/payments/payment-intents/three-d-secure-import
- [S20] dj-stripe README: https://github.com/dj-stripe/dj-stripe
- [S21] dj-stripe home page: https://dj-stripe.dev/
- [S22] PayPal Developer, Sandbox: https://developer.paypal.com/tools/sandbox/
- [S23] Braintree, Overview: https://developer.paypal.com/braintree/docs/start/overview
- [S24] Braintree, Testing (Python): https://developer.paypal.com/braintree/docs/reference/general/testing/python
- [S25] Square, Sandbox overview: https://developer.squareup.com/docs/devtools/sandbox/overview
- [S26] Square, Sandbox payments: https://developer.squareup.com/docs/devtools/sandbox/payments
