# Square sandbox vs Stripe test mode for Soda Dream

Research date: 2026-11-30. Every claim below cites the primary source it came from (see [Sources](#sources)). Square sources are numbered `[Q#]`. Stripe sources keep the `[S#]` numbers used in `research/stripe-demo-payments.md`, and I reused that file's Stripe facts instead of researching Stripe again. Items I could not verify are listed in [Unverified / open items](#unverified--open-items). Statements without a citation are design reasoning about this codebase, not claims from a source.

Context: the PRD (`prd/soda-dream.md`) uses **Stripe in test mode**, with the **Payment Element and a PaymentIntent** shown inline on one HTMX checkout page (user story 35). The server calculates the amount, then checks the PaymentIntent on the `return_url` page before running `place_online_order`. Completion is idempotent and locks the order row. All payment calls go through a gateway module that tests replace with a fake. Cancelling refunds the card automatically (story 61), and gift-card-only checkout must work with no keys set (story 91). Webhooks are a stretch goal (`stripe-demo-payments.md`, section 9). The stack is Python, Django, SQLite, uv, HTMX, and pytest, and the app runs locally only.

---

## TL;DR

- **Both are free, test-only sandboxes that reject real cards.**
  - Square: the Sandbox is "a free, isolated server environment" [Q1], "Use of the Sandbox environment is free of charge" [Q1], and it "doesn't accept valid credit cards" [Q2].
  - Stripe: test mode "can't accept real payment methods" and test transactions "don't move funds" [S1][S2].
- **Both have an inline card form and an official Python SDK.**
  - Square has the Web Payments SDK, which turns card details into a single-use token [Q4], and the `squareup` package (Python 3.8+) [Q16][Q17].
  - Stripe has the Payment Element and the `stripe` package [S8][S11].
- **Square's real advantage for this PRD is a simpler payment flow.** Your server calls `CreatePayment` with the token and gets `COMPLETED` or `FAILED` back in the same response [Q8]. There's no `return_url` redirect.
- **Square is weaker for local webhooks and refunds.**
  - No official tool forwards webhooks to localhost. The beta Square CLI doesn't mention webhooks [Q19]. You need a public HTTPS tunnel [Q12], and the URL is part of the signature [Q18].
  - Sandbox refunds are asynchronous (`PENDING` first) [Q21][Q22]. In September 2026, Square staff confirmed a Sandbox bug that left refunds stuck in `PENDING` [Q23].
  - The Sandbox dashboard can't issue refunds [Q1].
- **Recommendation: stay with Stripe test mode.** Square would work, but it doesn't fix anything the PRD needs fixed. It would make refunds (story 61) and local webhook demos harder, and it would mean rewriting decided checkout logic, the research, and the README. See [section 9](#9-recommendation).

---

## 1. Square Sandbox basics

| | Square Sandbox | Square production |
|---|---|---|
| Base URL | `https://connect.squareupsandbox.com` [Q1] | `https://connect.squareup.com` [Q1] |
| Web SDK script | `https://sandbox.web.squarecdn.com/v1/square.js` [Q5] | `https://web.squarecdn.com/v1/square.js` [Q6] |
| Cards | Test values only; "doesn't accept valid credit cards" [Q2] | Real cards; "Square actually charges payment cards in production" [Q6] |
| Fees | "free of charge"; "no payment processing fees for Sandbox payments because cards aren't actually charged" [Q1] | "All production payment processing through Square APIs have a processing fee" [Q1] |
| Credentials | Sandbox access token and application ID [Q3][Q5] | Production values; the token "comes from a seller authorizing your backend" [Q6] |

- **How to get it:** "You need a Square account and an application." Square "provisions a Sandbox environment for each application you register in the Developer Console" [Q1].
- **Test accounts:** "When you sign up for a Square developer account, Square creates the default test account," and you can add "up to 10 Sandbox test accounts in addition to the default test account" [Q1].
- **Sandbox Square Dashboard:** in the Developer Console, "choose Sandbox test accounts, and then choose Square Dashboard next to the account name." It "provides only a limited subset of the features available in the production" dashboard [Q1].
- **Credentials:** choose **Credentials** and set the console to Sandbox to get the Sandbox application ID. The Sandbox location ID is under **Locations** [Q5]. A **Sandbox/Production** toggle sits at the top of the application page [Q3]. Sandbox and production "credentials and resources ... cannot be used with or accessed from the other" [Q1].
- **Account requirements:** I found no primary source that says whether signing up asks for real business details, an SSN, or a bank account. Stripe documents this clearly: you can use a sandbox after creating an account, and verification is needed only for live mode [S3]. See Unverified.
- **Geography:** Square payment processing is supported in Australia, Canada, France, Ireland, Japan, Spain, the United Kingdom, and the United States. "The Square Sandbox is only available in regions where payment processing is supported" [Q25]. A US student is fine.

### Sandbox limitations (from [Q1] unless noted)
- "Square hardware, such as a POS terminal, cannot be used in the Sandbox."
- "The Point of Sale API, Snippets API, Sites API, and Reader SDK aren't supported."
- "Testing card-present scenarios is currently not supported" [Q2].
- "Receipts aren't generated." "Sending emails isn't supported."
- "Refunds can be viewed but not issued." This applies to the **Sandbox Square Dashboard UI**, not the Refunds API (the bullet appears in the dashboard's limitations list) [Q1]. See section 5 for the API.

**Implication:** Square's main strength is in-person POS, and none of it can be tested in the Sandbox. Soda Dream's POS records store-terminal payments rather than charging them (PRD, In-store), so that strength wouldn't show up in this project either way.

## 2. Square test cards and nonces

From the Sandbox payments page [Q2]:

- **Success:** Visa `4111 1111 1111 1111`, CVV `111`. Any future expiration works. "USD, CAD, and GBP payments require a valid postal code."
- **Errors entered in the card form:**

  | Input | Result |
  |---|---|
  | CVV `911` | incorrect CVV |
  | Postal code `99999` | incorrect postal code |
  | Expiration `01/40` | incorrect expiration date |
  | Card `4000 0000 0000 0002` | declined |

- **3DS/SCA (Web Payments SDK):** `4310 0000 0020 1019` (Visa EU) shows a challenge modal (code `123456`). `4800 0000 0000 0004` passes with no challenge. `4811 1100 0000 0008` fails verification. In the Sandbox, a buyer challenge appears in every region. In production it appears only where it's mandated.
- **Server-side nonces for `CreatePayment` (`source_id`):** `cnon:card-nonce-ok`, `cnon:card-nonce-declined`, `cnon:card-nonce-rejected-cvv`, `cnon:card-nonce-rejected-postalcode`, `cnon:card-nonce-rejected-expiration`, and `cnon:card-nonce-already-used`. These let tests call the real Sandbox API without card numbers.
- **Amount-based risk triggers:** amount `2222` returns MODERATE risk and `3333` returns HIGH.

**Compared with Stripe:** Stripe has named decline cards for `insufficient_funds`, `lost_card`, `stolen_card`, `expired_card`, `processing_error`, and more [S1]. Square's card-level declines are one generic decline plus CVV, postal code, and expiration errors. Its only insufficient-funds value is for gift cards (`cnon:gift-card-nonce-insufficient-funds`) [Q2]. For story 37 (a declined card costs nothing), either platform's generic decline is enough.

**Soda Dream note:** Square's test gift card (`7783 3200 0000 0000`) is a *Square* gift card [Q2]. It has nothing to do with the app's own GiftCard ledger. The README would need to say so, so that graders don't type a Square gift card number into the app's gift-card field.

## 3. Integration options for this stack

| Option | What it is | Fit for Soda Dream |
|---|---|---|
| **Web Payments SDK + Payments API** | "a JavaScript browser-client SDK that provides a secure payment-card entry method" [Q4]. `Card.tokenize()` returns "a secure single-use payment token that your application web client sends to your backend," and the backend calls `CreatePayment` [Q4][Q7] | **Best Square fit.** The form renders in your page [Q4], so it meets story 35, and your server sets the amount |
| **Checkout API / Payment Links** | Square-hosted checkout pages; "the quickest way for you to integrate Square." Supports quick pay (ad hoc name and price) or a Square `Order`, plus an optional redirect URL [Q10] | Takes the customer off the site, which conflicts with story 35. That's the same objection the Stripe research made to hosted Checkout |
| **Orders / Catalog / Customers APIs** | Square-side itemization, taxes, and fulfillment when an `Order` is attached [Q10] | Not needed. The app already owns its menu, 8.25% tax, rewards, and gift-card math. Mirroring them in Square would duplicate logic, like the dj-stripe concern in the Stripe research |

### The Square card flow (as documented)
1. Load `https://sandbox.web.squarecdn.com/v1/square.js` and call `Square.payments(appId, locationId)` [Q5]. Then call `payments.card()` [Q7].
2. Call `card.tokenize(verificationDetails)`. The SDK runs SCA/3DS here, in the page. Square is retiring the separate `verifyBuyer()` step and moving that verification into `tokenize()` [Q7].
3. Send the token to your server. The server calls `CreatePayment` with `source_id` = token, `idempotency_key` (required, maximum 45 characters), and `amount_money` [Q9].
4. `autocomplete` defaults to true, so the payment "will be completed when possible" [Q9]. The response status is `COMPLETED` (or `APPROVED` for authorization only), and a declined payment is `FAILED` [Q8].
5. Store the Soda Dream order ID in `reference_id` ("A user-defined ID to associate with the payment," maximum 40 characters) [Q9].

**PCI:** "You cannot use the payment card details provided by a buyer in the `CreatePayment` endpoint." Card data is collected by the SDK, which returns a token [Q8]. Square says it "takes care of maintaining PCI compliance" [Q8], and its marketing page says its APIs "facilitate your PCI-DSS compliance" [Q28]. I found no Square page that names an SAQ type, while Stripe maps Elements to SAQ A [S16]. The "no homemade card form" rule in the Stripe research (section 5) applies equally to Square.

### Effect on the PRD's flow (design reasoning)
With Stripe, the browser confirms the payment and then gets redirected to `return_url`. If the customer closes the tab before the redirect, `place_online_order` never runs. That's the "closed tab" gap [S9][S10].

With Square, the browser POSTs the token to Django, and Django charges the card **and** places the order in the same request. Once the POST reaches the server, Django runs it to completion whether or not the tab stays open. That removes most of the closed-tab gap, so a webhook becomes optional rather than the fix. A small window remains (the server crashes between `CreatePayment` and committing the order). The existing "refund if anything fails after the card was charged" rule covers failures, but not a crash.

Stripe's Payment Element might also avoid redirecting non-3DS cards (`redirect: 'if_required'`). I did not verify that option in this pass; see Unverified.

### Python SDK
- PyPI package `squareup`: `pip install squareup` (or `uv add squareup`). Requires "Python 3.8+", MIT license [Q16][Q17].
- Sandbox client: `Square(environment=SquareEnvironment.SANDBOX, token=os.environ['SQUARE_TOKEN'])` [Q17].
- An `AsyncSquare` client exists. The old SDK is published separately as `squareup_legacy` / `square_legacy`, so tutorials using the old API won't match [Q16].
- Neither SDK README mentions Django [Q16][S8]. There is no Square equivalent of dj-stripe in the official repos, and the Stripe research already judged dj-stripe overkill.

## 4. Webhooks in the Sandbox

**Setup:** Developer Console → app → **Webhooks → Subscriptions**. "At the top of the page, choose Sandbox or Production. Square recommends using the Sandbox environment for testing" [Q14]. Then choose **Add subscription**, enter the URL, choose an API version, choose events, and choose **Save**. Copy the **Signature Key** from Endpoint Details [Q12].

**Events for this app:**
- `payment.created` and `payment.updated`. The second "is generated when any field in a Payment is updated" [Q15].
- `refund.updated` fires on each refund status change [Q21].

**Signature verification** [Q13][Q18]:
- Header: `x-square-hmacsha256-signature`, HMAC-SHA-256.
- The signed payload is **`notification_url + request_body`**, keyed with the subscription's signature key and base64-encoded. The official Python helper compares with `hmac.compare_digest` [Q18].
- Helper: `from square.utils.webhooks_helper import verify_signature`, called as `verify_signature(request_body=..., signature_header=..., signature_key=..., notification_url=...)`, keyword-only, with `str` arguments [Q13][Q18]. In Django, pass `request.body.decode("utf-8")`.
- Return 200 for a valid signature and 403 for an invalid one [Q13].
- The same `csrf_exempt` + raw-body points from the Stripe research apply [S14].

**Delivery:**
- Respond with 2xx "as soon as possible." The endpoint "has 10 seconds to respond."
- Non-2xx responses are retried with exponential backoff for up to 24 hours.
- Notifications can arrive more than once, so deduplicate on `event_id` [Q11].
- Sandbox notifications come from different IPs than production [Q11].
- (Stripe sandbox: three retries over a few hours [S5].)

**Local testing: there is no `stripe listen` equivalent.**
- The **Square CLI** "gives you and your AI agents command-line access to the public Square API" and "is in Beta." Its README covers API calls and auth, and doesn't mention webhooks, forwarding, or event triggering [Q19].
- The notification URL "must be formatted correctly, use the HTTPS protocol, and be reachable" [Q12]. `localhost` can't be used, so you need a public HTTPS tunnel. Square's own blog recommended ngrok as "especially useful for developing integrations with webhooks," but that post is from **2017** [Q20]. I found no current Square doc page that names a tunnel.
- **Gotcha:** the notification URL is part of the signed payload [Q18]. A free tunnel URL that changes on each restart means updating the Square subscription *and* the app's configured URL every time. Build the URL from settings, not `request.build_absolute_uri()`, because behind a tunnel Django sees the local host.
- **Send test event:** in Endpoint details, choose **More → Send test event**. The window shows "the response code and notification body" [Q14]. The **Webhook logs** page shows deliveries "in real time" [Q14][Q15].
- **API Explorer** can create and complete a Sandbox payment to fire real `payment.created` and `payment.updated` events [Q15][Q24].

**Compared with Stripe:** Stripe has one command (`stripe listen --forward-to localhost:8000/...`) that prints a signing secret, plus `stripe trigger payment_intent.succeeded` [S5]. That's a much easier local demo than a tunnel plus re-registering the subscription.

## 5. Refunds (story 61: cancel refunds the card automatically)

- `RefundPayment` (`POST /v2/refunds`): "You can refund the entire payment amount or a portion of it." It requires `idempotency_key` (maximum 45 characters) and `amount_money`, plus `payment_id` for a linked refund [Q22].
- Refunds are **asynchronous**. The status is `PENDING`, `COMPLETED`, `REJECTED`, or `FAILED`. "Most refunds are completed within a few hours." For cards, "the maximum `PENDING` time is 14 days." A `refund.updated` webhook fires on each change [Q21]. The API's example response returns `"status": "PENDING"` [Q22].
- Other limits: payments older than one year can't be refunded, and each payment ID allows at most 20 refunds [Q21].
- **Sandbox reliability:** on 2026-09-24, a Square staff member answered a forum report of Sandbox refunds stuck in `PENDING`: "There seems to be an issue with the sandbox refund mechanism, and the team is looking into a fix now." They suggested testing refunds in a free *production* account with `CASH` or `EXTERNAL` tenders [Q23]. I found no confirmation that the fix shipped. This is a forum thread, not documentation.
- The Sandbox **dashboard** can't issue refunds [Q1], so a grader couldn't refund manually there either.

**Effect on the PRD:** the cancel service "refunds through Stripe first if needed; if that fails, nothing changes." With Square, the gateway would have to treat `PENDING` as accepted, and a later `REJECTED` or `FAILED` could only be detected by polling or a `refund.updated` webhook. That adds a state the PRD doesn't model. The PRD's design assumes the refund call either succeeds or fails right away. Stripe's refund behavior in test mode wasn't re-researched here (the Stripe research only covers creating refunds through the gateway); see Unverified.

## 6. Pricing and availability (demo relevance only)

- **Sandbox:** free, no processing fees [Q1]. Square says this explicitly. Stripe's pricing page doesn't mention test mode, though no money moves [S1][S2][S4].
- **Production (for reference only):** Square's online API rate is 2.9% + 30¢ in the US [Q26][Q27], the same as Stripe's 2.9% + 30¢ [S4]. Square's US fee page also lists plan tiers ($0, $49, or $149 per month per location) and a 3.3% + 30¢ online rate on the Free plan for non-API online payments [Q27]. "Square APIs and SDKs are free for developers to use" [Q28].
- **Countries:** Square has 8 [Q25]. Stripe's country list wasn't checked here. Neither matters for a local US demo.

## 7. Developer experience

| Area | Square | Stripe |
|---|---|---|
| Interactive tooling | **API Explorer**: build and send requests against Sandbox or Production, generate SDK code, "test payment tokens," and an idempotency key generator [Q24] | Not researched in this pass (Dashboard and Workbench exist, but I didn't verify them) |
| CLI | Square CLI, **beta**; API access only; no webhook features mentioned [Q19] | Stripe CLI with `listen` and `trigger`; Windows install via winget or scoop [S5][S15] |
| Webhook testing | Console "Send test event" + Webhook logs + tunnel [Q14] | `stripe listen` / `stripe trigger` [S5] |
| Python SDK | `squareup`, Python 3.8+, async client, a legacy package alongside [Q16] | `stripe`, `StripeClient`, Python 3.9+ [S8] |
| Test values | Card numbers, nonces, 3DS cards, and amount-based risk triggers on one page [Q2] | Card numbers and PaymentMethod IDs for many specific decline codes and 3DS [S1] |
| Docs found in this pass | Clear on the Sandbox and webhooks. Two Refunds doc URLs returned 404 while I researched, and the main webhooks overview links out for its key details | Already covered in the Stripe research |

## 8. Pros and cons for Soda Dream

| Requirement (PRD) | Square Sandbox | Stripe test mode |
|---|---|---|
| Inline card form, stay on site (story 35) | ✅ Web Payments SDK renders in the page [Q4] | ✅ Payment Element [S11] |
| Server calculates the amount | ✅ `amount_money` set by the server in `CreatePayment` [Q9] | ✅ PaymentIntent amount set by the server [S10] |
| "Closed tab" gap | ✅ **Better.** The server charges and places the order in one request (design reasoning, section 3) | ⚠️ Depends on the `return_url` redirect; the webhook is a stretch goal [S9] |
| Declined card costs nothing (story 37) | ✅ `4000 0000 0000 0002`, `cnon:card-nonce-declined` [Q2] | ✅ Many specific decline cards [S1] |
| 3DS demo | ✅ In-page challenge (`4310 0000 0020 1019`, code `123456`) [Q2] | ✅ `4000 0027 6000 3184` [S1] |
| Automatic cancel refunds (story 61) | ⚠️ Async `PENDING`; Sandbox refunds reported stuck in Sept 2026 [Q21][Q23] | ✅ Refund via gateway (the existing design) |
| Local webhook demo | ❌ No forwarding CLI; HTTPS tunnel needed; the signed URL changes with the tunnel [Q12][Q18][Q19] | ✅ `stripe listen` + `stripe trigger` [S5] |
| Webhook signature in Python | ✅ `verify_signature` with constant-time comparison [Q18] | ✅ SDK helper [S5] (exact Python function still unverified) |
| Official Python SDK | ✅ `squareup` [Q16] | ✅ `stripe` [S8] |
| Sandbox signup clarity | ⚠️ "Square account and an application" [Q1]; business-detail requirements unverified | ✅ Sandbox right after creating an account; verification only for live [S3] |
| Free sandbox | ✅ Stated explicitly [Q1] | ✅ No money moves [S1][S2] |
| No-keys fallback (story 91) | ✅ Same gateway pattern | ✅ Already designed |
| In-store POS | ❌ Hardware and card-present testing not supported in the Sandbox [Q1][Q2] | n/a (the PRD records terminal payments; it doesn't charge them) |
| Switching cost | ❌ Rewrite the gateway, checkout JS, return view → token POST, research, README, `.env.example` | ✅ Already decided and documented |

## 9. Recommendation

**Stay with Stripe test mode.**

1. **Square has no blocking problems.** It's free, test-only, has an inline form, an official Python SDK, good test values, and HMAC webhooks [Q1][Q2][Q4][Q16][Q18].
2. **Its one real advantage is the synchronous server-side charge.** That removes the redirect and most of the "closed tab" gap (section 3). The PRD already has groundwork for a webhook (order-row lock, choices saved on the order), and a webhook would close that gap on Stripe as a stretch goal [S9].
3. **Square is weaker where this project still has work to do:**
   - Automatic cancel refunds (story 61): async `PENDING` refunds, and a recent Sandbox refund bug [Q21][Q23].
   - The webhook stretch goal: tunnel plus re-registering the URL, versus `stripe listen` [Q12][Q19][S5].
4. **Switching changes decided logic.** The PRD, the Stripe research, PROMPTS.md, and the README plan all assume Stripe. Switching gains a feature graders won't notice and costs time on a class schedule.

**If you do choose Square** (for example, an instructor requires it):
- Use the Web Payments SDK + Payments API, not Payment Links.
- Keep the same gateway interface: `create_payment(token, amount_cents, order_id, idempotency_key)`, `refund(...)`, `parse_webhook(...)`.
- Put the order ID in `reference_id` [Q9]. Use the order ID plus an attempt number as the idempotency key (45 characters or fewer) [Q9].
- Treat a refund that comes back `PENDING` as accepted [Q21].
- Document test card `4111 1111 1111 1111`, CVV `111`, any future date, and a valid US ZIP [Q2].

## Unverified / open items

- **Square signup requirements:** whether a new Square account asks for business details, an SSN, or a bank account before you can use the Developer Console and Sandbox. The docs say only "You need a Square account and an application" [Q1][Q3].
- **Sandbox refund bug status:** confirmed by Square staff on 2026-09-24 [Q23]. I found no fix announcement. Test with `RefundPayment` before relying on it.
- **Square PCI SAQ type:** no Square page I read names an SAQ level for the Web Payments SDK. Square says only that it "takes care of maintaining PCI compliance" [Q8][Q28].
- **Web Payments SDK over plain HTTP:** Square's quickstart serves the page at `http://localhost:3000/` [Q7], so `http://localhost:8000` should work. I didn't test it, and HTTPS needs for non-localhost hosts weren't checked.
- **Official Square tunneling guidance:** the only Square-authored recommendation I found is a 2017 blog post about ngrok [Q20].
- **`squareup` current version:** neither the README nor the quickstart states one [Q16][Q17]. Check PyPI before pinning.
- **Stripe `redirect: 'if_required'`** (confirming without a redirect for non-3DS cards) and **Stripe test-mode refund timing** weren't verified in this pass. Neither is in `stripe-demo-payments.md`.
- **Square refund webhook names other than `refund.updated`:** only `refund.updated` is confirmed [Q21].

## Sources

Square (primary):
- [Q1] Square, Sandbox overview: https://developer.squareup.com/docs/devtools/sandbox/overview
- [Q2] Square, Sandbox payments (test values): https://developer.squareup.com/docs/devtools/sandbox/payments
- [Q3] Square, Developer Console: https://developer.squareup.com/docs/devtools/developer-dashboard
- [Q4] Square, Web Payments SDK overview: https://developer.squareup.com/docs/web-payments/overview
- [Q5] Square, Web Payments quickstart, Add the SDK to the web client: https://developer.squareup.com/docs/web-payments/quickstart/add-sdk-to-web-client
- [Q6] Square, Web Payments quickstart, Deploy the application: https://developer.squareup.com/docs/web-payments/quickstart/deploy-app
- [Q7] Square, Take a card payment (Web Payments SDK): https://developer.squareup.com/docs/web-payments/take-card-payment
- [Q8] Square, Card payments (Payments API): https://developer.squareup.com/docs/payments-api/take-payments/card-payments
- [Q9] Square API reference, CreatePayment: https://developer.squareup.com/reference/square/payments-api/create-payment
- [Q10] Square, Checkout API: https://developer.squareup.com/docs/checkout-api
- [Q11] Square, Webhooks overview: https://developer.squareup.com/docs/webhooks/overview
- [Q12] Square, Subscribe to event notifications: https://developer.squareup.com/docs/webhooks/step2subscribe
- [Q13] Square, Verify and validate an event notification: https://developer.squareup.com/docs/webhooks/step3validate
- [Q14] Square, Customer webhooks (Sandbox/Production choice, Send test event): https://developer.squareup.com/docs/customers-api/use-the-api/customer-webhooks
- [Q15] Square, Payments API webhooks: https://developer.squareup.com/docs/payments-api/webhooks
- [Q16] square-python-sdk README: https://github.com/square/square-python-sdk
- [Q17] Square, Python SDK quickstart: https://developer.squareup.com/docs/sdks/python/quick-start
- [Q18] square-python-sdk source, `webhooks_helper.py`: https://github.com/square/square-python-sdk/blob/master/src/square/utils/webhooks_helper.py
- [Q19] Square CLI README: https://github.com/square/cli
- [Q20] Square Developer Blog, Easing your development with ngrok (2017-08-21): https://developer.squareup.com/blog/easing-your-development-with-ngrok/
- [Q21] Square, Refund payments: https://developer.squareup.com/docs/payments-api/refund-payments
- [Q22] Square API reference, RefundPayment: https://developer.squareup.com/reference/square/refunds-api/refund-payment
- [Q23] Square Developer Forums, Refund transactions stuck in PENDING status in Sandbox (2026-09-24, Square staff reply): https://developer.squareup.com/forums/t/refund-transactions-stuck-in-pending-status-in-sandbox-since-yesterday/27975
- [Q24] Square, API Explorer: https://developer.squareup.com/docs/devtools/api-explorer
- [Q25] Square, International development: https://developer.squareup.com/docs/build-basics/international-development
- [Q26] Square, Payments pricing with Square APIs and SDKs: https://developer.squareup.com/docs/payments-pricing
- [Q27] Square, Our fees (US): https://squareup.com/us/en/payments/our-fees
- [Q28] Square, Online payment APIs: https://developer.squareup.com/us/en/online-payment-apis

Stripe (reused from `research/stripe-demo-payments.md`, same numbering):
- [S1] Stripe, Testing: https://docs.stripe.com/testing
- [S2] Stripe, API keys: https://docs.stripe.com/keys
- [S3] Stripe, Set up your account (activation): https://docs.stripe.com/get-started/account/activate
- [S4] Stripe, Pricing: https://stripe.com/pricing
- [S5] Stripe, Receive Stripe events in your webhook endpoint: https://docs.stripe.com/webhooks
- [S8] stripe-python README: https://github.com/stripe/stripe-python
- [S9] Stripe, Fulfill orders (full page): https://docs.stripe.com/checkout/fulfillment?ui=full-page
- [S10] Stripe, Payment Intents quickstart: https://docs.stripe.com/payments/quickstart-payment-intents
- [S11] Stripe, Payment Element: https://docs.stripe.com/payments/payment-element
- [S14] Django, Cross Site Request Forgery protection (csrf_exempt): https://docs.djangoproject.com/en/5.2/ref/csrf/
- [S15] Stripe CLI README (installation): https://github.com/stripe/stripe-cli
- [S16] Stripe, Guide to PCI compliance: https://stripe.com/guides/pci-compliance
