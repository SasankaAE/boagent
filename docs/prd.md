# Boagent product requirements

Boagent is a personal budget app for one adult. The interface is English. Each user picks `LKR` or `USD` and the app never converts between them. Sri Lankan users are the primary audience, and anyone else can use USD.

## Jobs

- Confirm email, sign in, reset a password, and delete the account.
- Record income and expenses, set a monthly budget per expense category, and keep savings goals.
- See income, expenses, balance, and savings rate for a month.
- Read deterministic recommendations and a monthly report.
- Export transactions, budgets, and goals as CSV.
- Read the privacy policy before signup.

## Plans

Free users can read every month they already stored. They receive only the first recommendation from the ordered list. Pro users receive the full list. The API applies that cut. A query flag cannot expand a Free response.

Free writes are limited to the current month: 80 transactions, 10 categories, current-month budgets, and 1 active goal. Deletes of the caller's own rows are allowed in any month. Pro can write the current month and the previous 24 months, up to 2,000 transactions in a month, 50 categories, and 20 active goals.

`plan` is `free` or `pro`. During validation only `admin_set_plan` changes it. No billing provider is integrated. A later provider must support a Sri Lankan seller, subscriptions, and charges in both LKR and USD. The ledger currency and the subscription currency stay separate.

## Money

Amounts are integer minor units. Both currencies use two decimal places. The surplus minimum is 100000 minor units for LKR (1,000.00) and 1000 minor units for USD (10.00).

Onboarding suggests LKR when the browser timezone is `Asia/Colombo`, and USD otherwise. The user confirms both timezone and currency. Currency locks after any transaction, budget, or goal.

The savings rate is `trunc_toward_zero(balance * 10000 / income)` when income is positive, and 0 when income is 0. Negative balances truncate toward zero, not toward negative infinity.

## Recommendations

Completed months, in order: `deficit`, `over_budget`, `unbudgeted_spend`, `savings_rate_below_target`, `reallocatable_surplus`, `no_savings_goal`.

The current month uses `deficit_pace`, `over_budget`, `unbudgeted_spend`, and `savings_rate_pace`. Future months return no recommendations. A Free user can still receive the single top item for the current month.

Discretionary means `categories.is_discretionary`. Equal impacts sort by lower `category_id`. There is no frozen category name. Reports show the current name.

## Out of scope for this MVP

Bank sync, more than one currency per user, FX, Sinhala and Tamil, shared budgets, transfers, and any model call inside the calculations.
