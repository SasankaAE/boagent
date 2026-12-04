# Boagent agent guide

Personal budget app. English UI. One user, one currency, no FX. Follow the approved plan in `.cursor/plans` before writing code. Do not implement the next slice until the current slice's tests pass.

## Money

- Store amounts as `bigint` minor units. LKR and USD both use scale 2. No floats, and no `numeric` for money math.
- Enabled currencies are `LKR` and `USD` only. Never convert between them.
- Suggest `LKR` when the browser timezone is `Asia/Colombo`; otherwise suggest `USD`. The user confirms. The API does not infer currency from timezone.
- Detect timezone with `Intl.DateTimeFormat().resolvedOptions().timeZone`. The user can change it. Invalid IANA names are rejected.
- Lock `users.currency_code` once any transaction, budget, or goal exists. Return 409 `currency_locked` on a later change.
- Surplus minimum is per currency: LKR `100000` minor units (1,000.00), USD `1000` minor units (10.00). Put absolute money thresholds in that map.
- Savings rate uses truncation toward zero: `sign * (abs(balance * 10000) // income)` when income is positive, else 0. Do not use Python `//` on a negative numerator.

## Recommendations

- Rules are pure and ordered. Completed months: `deficit`, `over_budget`, `unbudgeted_spend`, `savings_rate_below_target`, `reallocatable_surplus`, `no_savings_goal`.
- In-progress months: `deficit_pace`, `over_budget`, `unbudgeted_spend`, `savings_rate_pace`. Future months: none.
- Discretionary means `categories.is_discretionary`. Tie-break: larger minor-unit impact, then lower `category_id`.
- The API returns the full ordered list to Pro and only the first item to Free. Do not enforce that only in the UI. No query flag may expand a Free list.
- Free users can read every month and can receive that one recommendation for the current month and for older months.

## Data and auth

- Set `app.user_id` in SQLAlchemy `after_begin` on every transaction. Clear session-level leftovers first. RLS uses `nullif(current_setting('app.user_id', true), '')::uuid`.
- Transactions and budgets use a composite foreign key on `(user_id, category_id, kind)` with `ON DELETE NO ACTION`. Budget `kind` is only `expense`. Do not use `ON DELETE RESTRICT` on those keys.
- Deleting a user who has transactions and budgets must succeed. Deleting a category that is still referenced must fail.
- Verify Supabase JWTs for issuer, audience, and expiry. Accept asymmetric JWKS algorithms only.
- `users.plan` is written only by `admin_set_plan`, owned by non-superuser `boagent_owner`. The function raises when the update count is not 1. `EXECUTE` is revoked from `PUBLIC`. Database tests use `boagent_owner` and `boagent_app`, not a superuser.
- No billing provider is selected. A later provider must support a Sri Lankan seller, LKR, USD, and subscriptions.
- There is no frozen category-name column. Reports use the current name.

## Tests

- Cover pooled-connection reuse and a query after commit.
- Cover negative savings rates, both surplus minimums, composite keys, and Free vs Pro recommendation length in the API.
