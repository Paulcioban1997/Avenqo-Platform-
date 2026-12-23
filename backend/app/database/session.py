"""Moteur et sessions SQLAlchemy de Avenqo."""

from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.config.settings import get_settings
from backend.app.models import Base

PROJECT_ROOT = Path(__file__).resolve().parents[3]


def _postgres_connect_args(settings) -> dict[str, str]:
    """Server-side timeouts so a stuck transaction cannot occupy a pooled connection."""

    parts: list[str] = []
    if settings.db_statement_timeout_ms > 0:
        parts.append(f"-c statement_timeout={int(settings.db_statement_timeout_ms)}")
    if settings.db_idle_in_transaction_timeout_ms > 0:
        parts.append(
            f"-c idle_in_transaction_session_timeout={int(settings.db_idle_in_transaction_timeout_ms)}"
        )
    return {"options": " ".join(parts)} if parts else {}


def _build_engine():
    settings = get_settings()
    database_url = settings.database_url
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql://", 1)
    if database_url.startswith("sqlite:///"):
        database_path = Path(database_url.removeprefix("sqlite:///"))
        if not database_path.is_absolute():
            database_path = PROJECT_ROOT / database_path
        database_path.parent.mkdir(parents=True, exist_ok=True)
        database_url = f"sqlite:///{database_path.as_posix()}"
    connect_args = (
        {"check_same_thread": False}
        if database_url.startswith("sqlite")
        else _postgres_connect_args(settings)
    )
    engine_kwargs: dict[str, object] = {
        "connect_args": connect_args,
        "pool_pre_ping": True,
    }
    if not database_url.startswith("sqlite"):
        engine_kwargs["pool_size"] = settings.db_pool_size
        engine_kwargs["max_overflow"] = settings.db_max_overflow
        engine_kwargs["pool_timeout"] = settings.db_pool_timeout
        engine_kwargs["pool_recycle"] = 300
        engine_kwargs["pool_reset_on_return"] = "rollback"
        engine_kwargs["pool_use_lifo"] = True

    return create_engine(database_url, **engine_kwargs)


engine = _build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def create_database_tables() -> None:
    """Crée les tables en développement avant l'arrivée des migrations."""

    Base.metadata.create_all(bind=engine)


def get_db() -> Generator[Session, None, None]:
    """Fournit une session courte à une requête FastAPI.

    Bypass RLS n'est pas activé par défaut. Les routes authentifiées
    appliquent le tenant via ``apply_tenant_rls``. Les webhooks non
    authentifiés peuvent activer le bypass seulement jusqu'à la
    résolution de ``company_id``, puis doivent lier le tenant.
    """

    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        info = getattr(session, "info", None)
        if isinstance(info, dict):
            info.pop("avenqo_rls", None)
            info.pop("avenqo_platform_operator", None)
        session.close()


def get_session_factory() -> sessionmaker:
    """Expose la sessionmaker elle-mÃªme pour les tÃ¢ches de fond (hors requÃªte FastAPI).

    Les tÃ¢ches de fond (`BackgroundTasks`) ne passent pas par l'injection de
    dÃ©pendances FastAPI : elles doivent ouvrir leur propre session Ã  l'appel.
    Cette dÃ©pendance est surchargeable dans les tests comme `get_db`.
    """

    return SessionLocal
