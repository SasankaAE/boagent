"""Recommendation rules. Same inputs always yield the same ordered list.

This module does not read a database and does not call a model.
"""

from datetime import date, datetime
from typing import Literal
from zoneinfo import ZoneInfo

from app.money import format_amount, savings_rate_bps, surplus_minimum_minor

MonthStatus = Literal["completed", "in_progress", "future"]

COMPLETED_RULES = (
    "deficit",
    "over_budget",
    "unbudgeted_spend",
    "savings_rate_below_target",
    "reallocatable_surplus",
    "no_savings_goal",
)
IN_PROGRESS_RULES = (
    "deficit_pace",
    "over_budget",
    "unbudgeted_spend",
    "savings_rate_pace",
)


class CategoryFact:
    def __init__(
        self,
        *,
        category_id: int,
        name: str,
        kind: str,
        is_discretionary: bool,
        spent_minor: int,
        budget_minor: int | None,
    ) -> None:
        self.category_id = category_id
        self.name = name
        self.kind = kind
        self.is_discretionary = is_discretionary
        self.spent_minor = spent_minor
        self.budget_minor = budget_minor


class GoalFact:
    def __init__(self, *, goal_id: int, name: str, created_at: datetime) -> None:
        self.goal_id = goal_id
        self.name = name
        self.created_at = created_at


def local_today(now: datetime, timezone_name: str) -> date:
    if now.tzinfo is None:
        now = now.replace(tzinfo=ZoneInfo("UTC"))
    return now.astimezone(ZoneInfo(timezone_name)).date()


def month_status(year: int, month: int, today: date) -> MonthStatus:
    start = date(year, month, 1)
    nxt = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    if today < start:
        return "future"
    if today >= nxt:
        return "completed"
    return "in_progress"


def rate_label(basis_points: int) -> str:
    sign = "-" if basis_points < 0 else ""
    absolute = abs(basis_points)
    whole, remainder = divmod(absolute, 100)
    return f"{sign}{whole}.{remainder // 10}%"


def savings_shortfall(balance_minor: int, income_minor: int, target_percent: int) -> int:
    if income_minor <= 0:
        return 0
    needed = (target_percent * 100 * income_minor + 9_999) // 10_000
    if balance_minor >= needed:
        return 0
    return needed - balance_minor


def _item(
    rule_id: str,
    severity: str,
    title: str,
    explanation: str,
    amount_minor: int,
    categories: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    return {
        "rule_id": rule_id,
        "severity": severity,
        "title": title,
        "explanation": explanation,
        "amount_minor": amount_minor,
        "categories": categories or [],
    }


def _category_amount(row: CategoryFact, amount_minor: int) -> dict[str, object]:
    return {"category_id": row.category_id, "name": row.name, "amount_minor": amount_minor}


def _by_impact(rows: list[tuple[CategoryFact, int]]) -> list[tuple[CategoryFact, int]]:
    return sorted(rows, key=lambda item: (-item[1], item[0].category_id))


def _expense(categories: list[CategoryFact]) -> list[CategoryFact]:
    return [row for row in categories if row.kind == "expense"]


def _named_spend(categories: list[CategoryFact], limit: int) -> list[dict[str, object]]:
    ranked = _by_impact([(row, row.spent_minor) for row in _expense(categories) if row.spent_minor > 0])
    return [_category_amount(row, spend) for row, spend in ranked[:limit]]


def _money(amount_minor: int, currency_code: str) -> str:
    return format_amount(amount_minor, currency_code)


def _stored_amount(item: dict[str, object]) -> int:
    amount = item["amount_minor"]
    if isinstance(amount, bool) or not isinstance(amount, int):
        raise TypeError("amount must be an int")
    return amount


def _deficit_item(
    rule_id: str,
    income_minor: int,
    expense_minor: int,
    categories: list[CategoryFact],
    currency_code: str,
    *,
    completed: bool,
) -> dict[str, object] | None:
    if expense_minor <= income_minor:
        return None
    named = _named_spend(categories, 3)
    names = ", ".join(str(item["name"]) for item in named)
    gap = expense_minor - income_minor
    gap_text = _money(gap, currency_code)
    if rule_id == "deficit_pace":
        title = "Expenses are already above income"
        explanation = f"Expenses are already {gap_text} above income. Largest categories: {names}."
    else:
        title = "Expenses exceeded income"
        explanation = (
            f"Expenses exceeded income by {gap_text}. Largest categories: {names}. "
            f"Next month, aim to spend {gap_text} less."
        )
        if not completed:
            explanation = f"Expenses exceeded income by {gap_text}. Largest categories: {names}."
    return _item(rule_id, "critical", title, explanation, gap, named)


def _over_budget_items(
    categories: list[CategoryFact],
    balance_minor: int,
    currency_code: str,
    *,
    completed: bool,
) -> list[dict[str, object]]:
    ranked = _by_impact(
        [
            (row, row.spent_minor - int(row.budget_minor))
            for row in _expense(categories)
            if row.budget_minor is not None and row.spent_minor > row.budget_minor
        ]
    )
    items: list[dict[str, object]] = []
    for row, overrun in ranked:
        overrun_text = _money(overrun, currency_code)
        if completed:
            action = (
                f"{row.name} is over budget by {overrun_text}. "
                f"Next month, aim to spend {overrun_text} less on {row.name}."
            )
            if balance_minor >= overrun:
                action = (
                    f"{action} Next month, the surplus can cover raising the {row.name} budget by {overrun_text}."
                )
        else:
            action = f"{row.name} is over budget by {overrun_text}. Cut {overrun_text} from {row.name}."
            if balance_minor >= overrun:
                action = f"{action} The surplus can cover raising the {row.name} budget by {overrun_text}."
        items.append(
            _item(
                "over_budget",
                "warning",
                f"{row.name} is over budget",
                action,
                overrun,
                [_category_amount(row, overrun)],
            )
        )
    return items


def _unbudgeted_items(
    categories: list[CategoryFact],
    currency_code: str,
    *,
    completed: bool,
) -> list[dict[str, object]]:
    ranked = _by_impact(
        [(row, row.spent_minor) for row in _expense(categories) if row.budget_minor is None and row.spent_minor > 0]
    )
    return [
        _item(
            "unbudgeted_spend",
            "warning",
            f"{row.name} has no budget",
            (
                f"Next month, set a {row.name} budget of {_money(spend, currency_code)}."
                if completed
                else f"Set a {row.name} budget of {_money(spend, currency_code)}."
            ),
            spend,
            [_category_amount(row, spend)],
        )
        for row, spend in ranked
    ]


def _cut_plan(categories: list[CategoryFact], shortfall: int) -> list[dict[str, object]]:
    remaining = shortfall
    chosen: list[CategoryFact] = []
    amounts: dict[int, int] = {}
    taken: dict[int, int] = {}
    over = _by_impact(
        [
            (row, row.spent_minor - int(row.budget_minor))
            for row in _expense(categories)
            if row.budget_minor is not None and row.spent_minor > row.budget_minor
        ]
    )
    for row, overrun in over:
        if remaining <= 0:
            break
        amount = min(remaining, overrun)
        taken[row.category_id] = amount
        chosen.append(row)
        amounts[row.category_id] = amount
        remaining -= amount
    discretionary = _by_impact(
        [
            (row, row.spent_minor - taken.get(row.category_id, 0))
            for row in _expense(categories)
            if row.is_discretionary and row.spent_minor - taken.get(row.category_id, 0) > 0
        ]
    )
    for row, available in discretionary:
        if remaining <= 0:
            break
        amount = min(remaining, available)
        if row.category_id not in amounts:
            chosen.append(row)
            amounts[row.category_id] = amount
        else:
            amounts[row.category_id] += amount
        remaining -= amount
    return [_category_amount(row, amounts[row.category_id]) for row in chosen]


def _savings_item(
    rule_id: str,
    *,
    income_minor: int,
    balance_minor: int,
    target_percent: int,
    categories: list[CategoryFact],
    currency_code: str,
    completed: bool,
    list_cuts: bool,
) -> dict[str, object] | None:
    if income_minor <= 0:
        return None
    rate = savings_rate_bps(balance_minor, income_minor)
    target_bps = target_percent * 100
    if rate >= target_bps:
        return None
    shortfall = savings_shortfall(balance_minor, income_minor, target_percent)
    if list_cuts:
        cuts = _cut_plan(categories, shortfall)
        if not cuts:
            advice = "Next month, there are no categories left to cut."
        elif len(cuts) == 1:
            only = cuts[0]
            advice = (
                f"Next month, aim to spend {_money(_stored_amount(only), currency_code)} "
                f"less on {only['name']}."
            )
        else:
            pieces = [
                f"{_money(_stored_amount(item), currency_code)} less on {item['name']}" for item in cuts
            ]
            advice = "Next month, aim to spend " + " and ".join(pieces) + "."
        if not completed:
            names = ", ".join(
                f"{item['name']} {_money(_stored_amount(item), currency_code)}" for item in cuts
            ) or "no cut candidates"
            advice = f"Cover {_money(shortfall, currency_code)} with cuts: {names}."
        explanation = (
            f"The savings rate is {rate_label(rate)}, under the {target_percent}% target. {advice}"
        )
        return _item(rule_id, "warning", "Savings rate is below target", explanation, shortfall, cuts)
    explanation = f"The savings rate is {rate_label(rate)}. The target is {target_percent}%."
    return _item(rule_id, "info", "Savings rate is behind the target", explanation, shortfall, [])


def _largest_overrun(categories: list[CategoryFact]) -> CategoryFact | None:
    ranked = _by_impact(
        [
            (row, row.spent_minor - int(row.budget_minor))
            for row in _expense(categories)
            if row.budget_minor is not None and row.spent_minor > row.budget_minor
        ]
    )
    if not ranked:
        return None
    return ranked[0][0]


def _oldest_goal(goals: list[GoalFact]) -> GoalFact | None:
    if not goals:
        return None
    return sorted(goals, key=lambda goal: (goal.created_at, goal.goal_id))[0]


def _surplus_items(
    categories: list[CategoryFact],
    currency_code: str,
    goals: list[GoalFact],
) -> list[dict[str, object]]:
    minimum = surplus_minimum_minor(currency_code)
    ranked = _by_impact(
        [
            (row, int(row.budget_minor) - row.spent_minor)
            for row in _expense(categories)
            if row.budget_minor is not None
            and int(row.budget_minor) > 0
            and (int(row.budget_minor) - row.spent_minor) * 100 > int(row.budget_minor) * 15
            and int(row.budget_minor) - row.spent_minor >= minimum
        ]
    )
    destination = _largest_overrun(categories)
    goal = None if destination is not None else _oldest_goal(goals)
    if destination is None and goal is None:
        return []
    items: list[dict[str, object]] = []
    for row, unused in ranked:
        unused_text = _money(unused, currency_code)
        if destination is not None:
            explanation = f"Next month, move {unused_text} from {row.name} toward {destination.name}."
        else:
            assert goal is not None
            explanation = f"Next month, move {unused_text} from {row.name} toward {goal.name}."
        items.append(
            _item(
                "reallocatable_surplus",
                "info",
                f"{row.name} has unused budget",
                explanation,
                unused,
                [_category_amount(row, unused)],
            )
        )
    return items


def _goal_item(
    *,
    income_minor: int,
    balance_minor: int,
    target_percent: int,
    goals: list[GoalFact],
    currency_code: str,
) -> dict[str, object] | None:
    if goals or income_minor <= 0:
        return None
    shortfall = savings_shortfall(balance_minor, income_minor, target_percent)
    if shortfall <= 0:
        return None
    rate = savings_rate_bps(balance_minor, income_minor)
    amount = shortfall * 3
    return _item(
        "no_savings_goal",
        "info",
        "No savings goal",
        (
            f"The savings rate is {rate_label(rate)}, under the {target_percent}% target. "
            f"Next month, start a goal of {_money(amount, currency_code)} to cover three months of the shortfall."
        ),
        amount,
        [],
    )


def recommend(
    *,
    status: MonthStatus,
    income_minor: int,
    expense_minor: int,
    currency_code: str,
    target_percent: int,
    categories: list[CategoryFact],
    goals: list[GoalFact],
) -> list[dict[str, object]]:
    if status == "future":
        return []
    balance = income_minor - expense_minor
    builders: list[dict[str, object] | None] = []
    if status == "completed":
        builders.append(
            _deficit_item("deficit", income_minor, expense_minor, categories, currency_code, completed=True)
        )
        builders.extend(_over_budget_items(categories, balance, currency_code, completed=True))
        builders.extend(_unbudgeted_items(categories, currency_code, completed=True))
        builders.append(
            _savings_item(
                "savings_rate_below_target",
                income_minor=income_minor,
                balance_minor=balance,
                target_percent=target_percent,
                categories=categories,
                currency_code=currency_code,
                completed=True,
                list_cuts=True,
            )
        )
        builders.extend(_surplus_items(categories, currency_code, goals))
        builders.append(
            _goal_item(
                income_minor=income_minor,
                balance_minor=balance,
                target_percent=target_percent,
                goals=goals,
                currency_code=currency_code,
            )
        )
    else:
        builders.append(
            _deficit_item(
                "deficit_pace",
                income_minor,
                expense_minor,
                categories,
                currency_code,
                completed=False,
            )
        )
        builders.extend(_over_budget_items(categories, balance, currency_code, completed=False))
        builders.extend(_unbudgeted_items(categories, currency_code, completed=False))
        builders.append(
            _savings_item(
                "savings_rate_pace",
                income_minor=income_minor,
                balance_minor=balance,
                target_percent=target_percent,
                categories=categories,
                currency_code=currency_code,
                completed=False,
                list_cuts=False,
            )
        )
    return [item for item in builders if item is not None]


def limit_for_plan(items: list[dict[str, object]], plan: str) -> tuple[list[dict[str, object]], int]:
    if plan == "pro":
        return items, 0
    if len(items) <= 1:
        return items, 0
    return items[:1], len(items) - 1
