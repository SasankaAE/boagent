"""SQLAlchemy session, pool, and transaction-local user binding."""

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.orm.session import SessionTransaction

from app.settings import database_url_for_use, get_settings, production_requested

_engine: Engine | None = None
_factory: sessionmaker[Session] | None = None


class AppSession(Session):
    """Session subclass so the user-binding hook does not apply to other sessions."""


def _bind_user(session: Session, _transaction: SessionTransaction, connection: Connection) -> None:
    raw_user = session.info.get("user_id")
    user_id = raw_user if isinstance(raw_user, str) else ""
    admin = "on" if session.info.get("admin_request") is True else ""
    # Session-level leftovers are cleared before the transaction-local value is set.
    connection.execute(text("select set_config('app.user_id', '', false)"))
    connection.execute(text("select set_config('app.admin_request', '', false)"))
    connection.execute(text("select set_config('app.user_id', :value, true)"), {"value": user_id})
    connection.execute(
        text("select set_config('app.admin_request', :value, true)"),
        {"value": admin},
    )


event.listen(AppSession, "after_begin", _bind_user)


def get_engine() -> Engine:
    global _engine, _factory
    if _engine is None:
        url = database_url_for_use(
            get_settings().database_url_app,
            production=production_requested(),
        )
        _engine = create_engine(url, pool_size=5, max_overflow=5, pool_pre_ping=True)
        _factory = sessionmaker(class_=AppSession, bind=_engine, expire_on_commit=False)
    return _engine


def session_factory() -> sessionmaker[Session]:
    get_engine()
    if _factory is None:
        raise RuntimeError("DATABASE_URL_APP is not configured")
    return _factory


@contextmanager
def user_session(user_id: UUID | None, *, admin_request: bool = False) -> Iterator[Session]:
    session = session_factory()()
    if user_id is not None:
        session.info["user_id"] = str(user_id)
    session.info["admin_request"] = admin_request
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
