from datetime import UTC, datetime

from app.optimization import CategoryFact, GoalFact, limit_for_plan, local_today, month_status, recommend


def category(
    category_id: int,
    name: str,
    *,
    kind: str = "expense",
    discretionary: bool = False,
    spent: int = 0,
    budget: int | None = None,
) -> CategoryFact:
    return CategoryFact(
        category_id=category_id,
        name=name,
        kind=kind,
        is_discretionary=discretionary,
        spent_minor=spent,
        budget_minor=budget,
    )


def goal(goal_id: int, name: str, created_at: datetime) -> GoalFact:
    return GoalFact(goal_id=goal_id, name=name, created_at=created_at)


def ids(items: list[dict[str, object]]) -> list[str]:
    return [str(item["rule_id"]) for item in items]


def test_month_status_uses_the_profile_timezone() -> None:
    now = datetime(2026, 3, 31, 19, 0, tzinfo=UTC)
    colombo = local_today(now, "Asia/Colombo")
    utc = local_today(now, "UTC")
    assert colombo.isoformat() == "2026-04-01"
    assert utc.isoformat() == "2026-03-31"
    assert month_status(2026, 3, colombo) == "completed"
    assert month_status(2026, 3, utc) == "in_progress"
    assert month_status(2026, 4, utc) == "future"
    assert month_status(2026, 4, colombo) == "in_progress"


def test_future_months_have_no_recommendations() -> None:
    assert recommend(
        status="future",
        income_minor=0,
        expense_minor=500,
        currency_code="USD",
        target_percent=20,
        categories=[category(1, "Food", discretionary=True, spent=500)],
        goals=[],
    ) == []


def test_each_completed_rule_fires_and_stays_quiet() -> None:
    food = category(2, "Food", discretionary=True, spent=400, budget=100)
    housing = category(1, "Housing", spent=50, budget=40)
    transport = category(3, "Transport", discretionary=True, spent=30)
    quiet = recommend(
        status="completed",
        income_minor=1_000,
        expense_minor=100,
        currency_code="USD",
        target_percent=20,
        categories=[category(2, "Food", discretionary=True, spent=100, budget=200)],
        goals=[goal(1, "House", datetime(2026, 1, 1, tzinfo=UTC))],
    )
    assert ids(quiet) == []

    fired = recommend(
        status="completed",
        income_minor=100,
        expense_minor=480,
        currency_code="USD",
        target_percent=20,
        categories=[food, housing, transport],
        goals=[],
    )
    assert ids(fired) == [
        "deficit",
        "over_budget",
        "over_budget",
        "unbudgeted_spend",
        "savings_rate_below_target",
        "no_savings_goal",
    ]
    assert "deficit_pace" not in ids(fired)
    assert "savings_rate_pace" not in ids(fired)
    assert fired[0]["severity"] == "critical"
    named = fired[0]["categories"]
    assert [item["category_id"] for item in named] == [2, 1, 3]  # type: ignore[index]
    assert [item["category_id"] for item in fired[1]["categories"]] == [2]  # type: ignore[index]
    assert fired[3]["amount_minor"] == 30
    assert fired[5]["rule_id"] == "no_savings_goal"


def test_in_progress_rules_do_not_use_completed_ids() -> None:
    items = recommend(
        status="in_progress",
        income_minor=100,
        expense_minor=480,
        currency_code="USD",
        target_percent=20,
        categories=[
            category(2, "Food", discretionary=True, spent=400, budget=100),
            category(3, "Transport", discretionary=True, spent=30),
        ],
        goals=[],
    )
    assert ids(items) == ["deficit_pace", "over_budget", "unbudgeted_spend", "savings_rate_pace"]
    assert "deficit" not in ids(items)
    assert "savings_rate_below_target" not in ids(items)
    assert "no_savings_goal" not in ids(items)
    assert "reallocatable_surplus" not in ids(items)
    assert items[-1]["categories"] == []
    assert items[-1]["severity"] == "info"
    over = next(item for item in items if item["rule_id"] == "over_budget")
    assert over["explanation"] == "Food is over budget by USD 3.00. Cut USD 3.00 from Food."
    assert "Next month" not in str(over["explanation"])


def test_equal_rate_does_not_fire_savings_rules() -> None:
    items = recommend(
        status="completed",
        income_minor=100,
        expense_minor=80,
        currency_code="USD",
        target_percent=20,
        categories=[category(1, "Food", discretionary=True, spent=80, budget=80)],
        goals=[],
    )
    assert ids(items) == []
    pace = recommend(
        status="in_progress",
        income_minor=100,
        expense_minor=80,
        currency_code="USD",
        target_percent=20,
        categories=[category(1, "Food", discretionary=True, spent=80, budget=80)],
        goals=[],
    )
    assert ids(pace) == []


def test_tie_break_prefers_the_lower_category_id() -> None:
    items = recommend(
        status="completed",
        income_minor=0,
        expense_minor=100,
        currency_code="USD",
        target_percent=0,
        categories=[
            category(5, "Later", discretionary=True, spent=50),
            category(2, "Earlier", discretionary=True, spent=50),
        ],
        goals=[goal(1, "House", datetime(2026, 1, 1, tzinfo=UTC))],
    )
    deficit = items[0]
    assert [item["category_id"] for item in deficit["categories"]] == [2, 5]  # type: ignore[index]
    assert [item["category_id"] for item in items[1]["categories"]] == [2]  # type: ignore[index]


def test_cuts_skip_non_discretionary_categories_unless_over_budget() -> None:
    items = recommend(
        status="completed",
        income_minor=1_000,
        expense_minor=900,
        currency_code="USD",
        target_percent=80,
        categories=[
            category(1, "Housing", spent=400, budget=400),
            category(2, "Food", discretionary=True, spent=300, budget=100),
            category(3, "Transport", discretionary=True, spent=200, budget=200),
            category(9, "Salary", kind="income", spent=1_000),
        ],
        goals=[goal(1, "House", datetime(2026, 1, 1, tzinfo=UTC))],
    )
    savings = next(item for item in items if item["rule_id"] == "savings_rate_below_target")
    cuts = savings["categories"]
    assert [item["name"] for item in cuts] == ["Food", "Transport"]  # type: ignore[index]
    assert [item["amount_minor"] for item in cuts] == [300, 200]  # type: ignore[index]
    assert "Housing" not in [item["name"] for item in cuts]  # type: ignore[index]
    assert "Salary" not in [item["name"] for item in cuts]  # type: ignore[index]

    forced = recommend(
        status="completed",
        income_minor=1_000,
        expense_minor=900,
        currency_code="USD",
        target_percent=80,
        categories=[
            category(1, "Housing", spent=150, budget=100),
            category(2, "Food", discretionary=True, spent=50, budget=50),
            category(9, "Salary", kind="income", spent=1_000),
        ],
        goals=[goal(1, "House", datetime(2026, 1, 1, tzinfo=UTC))],
    )
    forced_cuts = next(item for item in forced if item["rule_id"] == "savings_rate_below_target")["categories"]
    assert [item["name"] for item in forced_cuts] == ["Housing", "Food"]  # type: ignore[index]


def test_surplus_thresholds_and_oldest_goal() -> None:
    def surplus(currency: str, budget: int, spent: int) -> list[str]:
        return ids(
            recommend(
                status="completed",
                income_minor=10_000_000,
                expense_minor=spent,
                currency_code=currency,
                target_percent=0,
                categories=[category(1, "Housing", spent=spent, budget=budget)],
                goals=[
                    goal(2, "Newer", datetime(2026, 2, 1, tzinfo=UTC)),
                    goal(1, "Older", datetime(2026, 1, 1, tzinfo=UTC)),
                ],
            )
        )

    assert surplus("LKR", 666_666, 566_666) == ["reallocatable_surplus"]
    assert surplus("LKR", 666_666, 566_667) == []
    assert surplus("LKR", 1_000_000, 850_000) == []
    assert surplus("USD", 6_666, 5_666) == ["reallocatable_surplus"]
    assert surplus("USD", 6_666, 5_667) == []
    assert surplus("USD", 10_000, 8_500) == []

    same_time = recommend(
        status="completed",
        income_minor=10_000_000,
        expense_minor=0,
        currency_code="USD",
        target_percent=0,
        categories=[category(1, "Housing", spent=0, budget=10_000)],
        goals=[
            goal(8, "Higher", datetime(2026, 1, 1, tzinfo=UTC)),
            goal(3, "Lower", datetime(2026, 1, 1, tzinfo=UTC)),
        ],
    )
    assert "Lower" in str(same_time[0]["explanation"])
    chosen = recommend(
        status="completed",
        income_minor=10_000_000,
        expense_minor=0,
        currency_code="USD",
        target_percent=0,
        categories=[category(1, "Housing", spent=0, budget=10_000)],
        goals=[
            goal(1, "Newer", datetime(2026, 6, 1, tzinfo=UTC)),
            goal(9, "Older", datetime(2026, 1, 1, tzinfo=UTC)),
        ],
    )
    assert "Older" in str(chosen[0]["explanation"])


def test_zero_budget_is_over_budget_not_missing() -> None:
    items = recommend(
        status="completed",
        income_minor=100,
        expense_minor=10,
        currency_code="USD",
        target_percent=0,
        categories=[category(1, "Food", discretionary=True, spent=10, budget=0)],
        goals=[goal(1, "House", datetime(2026, 1, 1, tzinfo=UTC))],
    )
    assert ids(items) == ["over_budget"]


def test_a_single_matching_rule_is_kept() -> None:
    pace = recommend(
        status="in_progress",
        income_minor=1_000,
        expense_minor=900,
        currency_code="USD",
        target_percent=20,
        categories=[category(1, "Food", discretionary=True, spent=900, budget=1_000)],
        goals=[],
    )
    assert ids(pace) == ["savings_rate_pace"]
    goal_only = recommend(
        status="completed",
        income_minor=0,
        expense_minor=0,
        currency_code="USD",
        target_percent=20,
        categories=[],
        goals=[],
    )
    assert ids(goal_only) == []


def test_surplus_moves_toward_the_largest_overrun() -> None:
    items = recommend(
        status="completed",
        income_minor=10_000,
        expense_minor=500,
        currency_code="USD",
        target_percent=0,
        categories=[
            category(1, "Housing", spent=0, budget=10_000),
            category(4, "Food", discretionary=True, spent=300, budget=100),
            category(2, "Transport", discretionary=True, spent=200, budget=100),
        ],
        goals=[goal(1, "House", datetime(2026, 1, 1, tzinfo=UTC))],
    )
    surplus = next(item for item in items if item["rule_id"] == "reallocatable_surplus")
    assert "Food" in str(surplus["explanation"])
    assert "House" not in str(surplus["explanation"])
    assert "USD 100.00" in str(surplus["explanation"])
    assert "10000" not in str(surplus["explanation"])


def test_november_example_lists_five_rules_and_omits_four_for_free() -> None:
    items = recommend(
        status="completed",
        income_minor=10_000,
        expense_minor=11_000,
        currency_code="USD",
        target_percent=20,
        categories=[
            category(2, "Food", discretionary=True, spent=8_000, budget=5_000),
            category(3, "Transport", discretionary=True, spent=3_000),
        ],
        goals=[],
    )
    assert ids(items) == [
        "deficit",
        "over_budget",
        "unbudgeted_spend",
        "savings_rate_below_target",
        "no_savings_goal",
    ]
    visible, omitted = limit_for_plan(items, "free")
    assert [item["rule_id"] for item in visible] == ["deficit"]
    assert omitted == 4
    assert limit_for_plan(items, "pro")[1] == 0
    text = " ".join(str(item["explanation"]) for item in items)
    assert "USD 10.00" in text
    assert "USD 30.00" in text
    assert "USD 90.00" in text
    assert "1000" not in text
    assert "3000" not in text
    assert "9000" not in text
    over = next(item for item in items if item["rule_id"] == "over_budget")
    assert over["explanation"] == (
        "Food is over budget by USD 30.00. Next month, aim to spend USD 30.00 less on Food."
    )


def test_explanations_format_lkr_and_usd_without_minor_units() -> None:
    def spoken(currency: str, spent: int, budget: int) -> str:
        items = recommend(
            status="completed",
            income_minor=spent + 1,
            expense_minor=spent,
            currency_code=currency,
            target_percent=0,
            categories=[category(1, "Food", discretionary=True, spent=spent, budget=budget)],
            goals=[goal(1, "House", datetime(2026, 1, 1, tzinfo=UTC))],
        )
        return str(next(item for item in items if item["rule_id"] == "over_budget")["explanation"])

    usd = spoken("USD", 8_000, 5_000)
    assert usd == "Food is over budget by USD 30.00. Next month, aim to spend USD 30.00 less on Food."
    assert "3000" not in usd
    lkr = spoken("LKR", 150_000, 50_000)
    assert lkr == "Food is over budget by LKR 1,000.00. Next month, aim to spend LKR 1,000.00 less on Food."
    assert "100000" not in lkr


def test_over_budget_offers_a_raise_only_when_surplus_covers_the_overrun() -> None:
    covered = recommend(
        status="completed",
        income_minor=20_000,
        expense_minor=8_000,
        currency_code="USD",
        target_percent=0,
        categories=[category(2, "Food", discretionary=True, spent=8_000, budget=5_000)],
        goals=[goal(1, "House", datetime(2026, 1, 1, tzinfo=UTC))],
    )
    assert covered[0]["explanation"] == (
        "Food is over budget by USD 30.00. Next month, aim to spend USD 30.00 less on Food. "
        "Next month, the surplus can cover raising the Food budget by USD 30.00."
    )
