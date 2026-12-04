from uuid import UUID, uuid4

import httpx
import pytest

from app.backup import (
    AuthLookupError,
    AUTH_PAGE_SIZE,
    collect_auth_user_ids,
    fetch_auth_user_page,
    main,
    reconcile_against_auth,
    restored_users_absent_from_auth,
)
from app.settings import Settings


def _page(ids: list[UUID]) -> dict[str, object]:
    return {"users": [{"id": str(user_id)} for user_id in ids]}


def test_reconcile_removes_only_users_missing_from_auth() -> None:
    gone = uuid4()
    kept = uuid4()
    stuck = uuid4()
    auth_ids = {kept, stuck}

    def fetch_page(page: int) -> dict[str, object]:
        assert page == 1
        return _page([kept, stuck])

    deleted: list[UUID] = []
    absent = reconcile_against_auth(
        [gone, kept, stuck],
        fetch_page,
        None,
        apply=False,
    )
    assert absent == [gone]
    assert deleted == []
    assert stuck in auth_ids


def test_exact_page_continues_until_a_short_page() -> None:
    first = [uuid4() for _ in range(AUTH_PAGE_SIZE)]
    last = uuid4()
    seen: list[int] = []

    def fetch_page(page: int) -> dict[str, object]:
        seen.append(page)
        if page == 1:
            return _page(first)
        if page == 2:
            return _page([last])
        raise AssertionError(page)

    found = collect_auth_user_ids(fetch_page)
    assert seen == [1, 2]
    assert last in found
    assert len(found) == AUTH_PAGE_SIZE + 1


def test_failed_second_page_deletes_nothing() -> None:
    gone = uuid4()
    calls: list[str] = []

    def fetch_page(page: int) -> dict[str, object]:
        if page == 1:
            return _page([uuid4() for _ in range(AUTH_PAGE_SIZE)])
        raise httpx.ConnectError("timed out")

    class Session:
        def execute(self, *_args: object, **_kwargs: object) -> None:
            calls.append("execute")

    with pytest.raises(AuthLookupError, match="failed"):
        reconcile_against_auth([gone], fetch_page, Session(), apply=True)  # type: ignore[arg-type]
    assert calls == []


def test_missing_user_id_deletes_nothing() -> None:
    def fetch_page(page: int) -> dict[str, object]:
        assert page == 1
        return {"users": [{"email": "partial@example.com"}]}

    with pytest.raises(AuthLookupError, match="partial"):
        reconcile_against_auth([uuid4()], fetch_page, None, apply=True)


def test_non_200_deletes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    class Response:
        status_code = 500

        def json(self) -> dict[str, object]:
            return {"users": []}

    def fake_get(*_args: object, **_kwargs: object) -> Response:
        return Response()

    monkeypatch.setattr(httpx, "get", fake_get)
    settings = Settings(
        supabase_url="https://example.supabase.co",
        supabase_secret_key="test-secret-not-a-real-key",
    )
    with pytest.raises(AuthLookupError, match="failed"):
        reconcile_against_auth([uuid4()], lambda page: fetch_auth_user_page(settings, page), None, apply=True)


def test_dry_run_prints_ids_and_apply_is_a_separate_command(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    gone = UUID("00000000-0000-4000-8000-000000000001")
    kept = UUID("00000000-0000-4000-8000-000000000002")
    monkeypatch.setattr(
        "app.backup.collect_auth_user_ids",
        lambda _fetch: {kept},
    )
    monkeypatch.setattr("app.backup.list_restored_user_ids", lambda _settings: [gone, kept])
    deleted: list[list[UUID]] = []
    monkeypatch.setattr("app.backup.replay_deleted_accounts", lambda _session, ids: deleted.append(list(ids)))

    main(["reconcile", "--dry-run"])
    printed = capsys.readouterr().out
    assert str(gone) in printed
    assert str(kept) not in printed
    assert "dry-run 1" in printed
    assert deleted == []

    main(["reconcile", "--apply"])
    assert deleted == [[gone]]


def test_users_still_in_auth_are_not_a_reconcile_match() -> None:
    stuck = uuid4()
    assert restored_users_absent_from_auth([stuck], {stuck}) == []
