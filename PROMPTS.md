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

