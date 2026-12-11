"""Database connections.

Two engines, on purpose:

* get_engine()        the APP engine (API and workers). Every connection it opens
                      switches to the limited role APP_DB_ROLE (prisma_application)
                      before any query, so row-level security always applies, even
                      for code that does not go through a Session.
* get_admin_engine()  migrations and setup scripts only (create tables, partitions).
                      Uses the admin login and never switches role.

Why: the Prisma login is a superuser, and Postgres never applies row-level
security to superusers. If the app forgot to switch, it could read every
organization. Switching on connect makes the safe behaviour the default, and an
unset organization then shows zero rows, never all rows.
"""

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


def _new_engine(url: str) -> Engine:
    # pool_pre_ping is off on purpose: every ping is a billed Prisma operation.
    # pool_recycle drops idle connections before the server closes them.
    return create_engine(url, pool_size=5, max_overflow=5, pool_recycle=300)


@lru_cache
def get_engine() -> Engine:
    """App engine: every connection runs as the limited role."""
    settings = get_settings()
    engine = _new_engine(settings.database_url)
    role = settings.app_db_role  # validated: letters, digits, underscores only

    if engine.dialect.name == "postgresql":

        @event.listens_for(engine, "connect")
        def _switch_to_app_role(dbapi_connection, connection_record) -> None:
            # Once per physical connection (pooled connections keep it), so it costs
            # one statement per new connection, not per request.
            with dbapi_connection.cursor() as cur:
                cur.execute(f'SET SESSION ROLE "{role}"')
            dbapi_connection.commit()

    return engine


@lru_cache
def get_admin_engine() -> Engine:
    """Admin engine for migrations and setup scripts. Never used by the API or workers."""
    return _new_engine(get_settings().migration_database_url)


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


@event.listens_for(Session, "after_begin")
def _scope_transaction_to_tenant(session: Session, transaction, connection) -> None:
    """Row-level security shows only the organization in app.tenant_id.

    Set at the start of every transaction; `true` makes it end with the transaction,
    so a pooled connection never carries one organization into another request.
    """
    tenant_id = session.info.get("tenant_id")
    if tenant_id and connection.dialect.name == "postgresql":
        connection.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": tenant_id})


def open_session(tenant_id: str) -> Session:
    """A session whose transactions are scoped to one organization."""
    session = get_session_factory()()
    session.info["tenant_id"] = tenant_id
    return session


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request, for the configured organization."""
    session = open_session(get_settings().default_tenant_id)
    try:
        yield session
    finally:
        session.close()
