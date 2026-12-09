import asyncio

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.models  # noqa: F401
from app.core.config import settings
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import get_session
from app.main import app
from app.models.audit import AuditEvent
from app.models.user import User


@pytest.fixture()
async def auth_client():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    async with session_factory() as session:
        session.add(
            User(
                email="admin@example.com",
                username="admin",
                password_hash=hash_password("correct-password"),
                role="admin",
                must_change_password=True,
            )
        )
        await session.commit()

    async def override_session():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_session

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        yield client

    app.dependency_overrides.clear()
    await engine.dispose()


async def test_login_me_and_logout(auth_client: AsyncClient) -> None:
    login_response = await auth_client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": "correct-password"},
    )

    assert login_response.status_code == 200
    assert login_response.json()["user"]["email"] == "admin@example.com"
    assert login_response.json()["user"]["preferred_language"] == "en"
    assert login_response.json()["user"]["permissions"] == [
        "audit:read",
        "devices:create",
        "devices:delete",
        "devices:update",
        "inventory:export",
        "inventory:read",
        "ip_addresses:create",
        "ip_addresses:delete",
        "ip_addresses:update",
        "networks:create",
        "networks:delete",
        "networks:update",
        "services:create",
        "services:delete",
        "services:update",
        "settings:manage",
        "users:manage",
        "vlans:create",
        "vlans:delete",
        "vlans:update",
    ]
    csrf_token = login_response.json()["csrf_token"]
    assert "ae_netscope_session" in login_response.cookies

    me_response = await auth_client.get("/api/auth/me")
    assert me_response.status_code == 200
    assert me_response.json()["user"]["username"] == "admin"

    logout_response = await auth_client.post(
        "/api/auth/logout",
        headers={"X-CSRF-Token": csrf_token},
    )
    assert logout_response.status_code == 204

    me_after_logout = await auth_client.get("/api/auth/me")
    assert me_after_logout.status_code == 401

    relogin = await auth_client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": "correct-password"},
    )
    assert relogin.status_code == 200
    password_change = await auth_client.post(
        "/api/auth/password",
        headers={"X-CSRF-Token": relogin.json()["csrf_token"]},
        json={
            "current_password": "correct-password",
            "new_password": "new-correct-password",
        },
    )
    assert password_change.status_code == 200
    events = await auth_client.get("/api/audit/events?limit=20")
    assert "auth.logout" in [event["event_type"] for event in events.json()]


async def test_login_rejects_wrong_password(auth_client: AsyncClient) -> None:
    response = await auth_client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": "wrong-password"},
    )

    assert response.status_code == 401


async def test_single_wrong_password_does_not_lock_account(auth_client: AsyncClient) -> None:
    wrong_response = await auth_client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": "wrong-password"},
    )
    assert wrong_response.status_code == 401

    correct_response = await auth_client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": "correct-password"},
    )
    assert correct_response.status_code == 200


async def test_change_password_requires_csrf(auth_client: AsyncClient) -> None:
    login_response = await auth_client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": "correct-password"},
    )

    assert login_response.status_code == 200

    response = await auth_client.post(
        "/api/auth/password",
        json={"current_password": "correct-password", "new_password": "new-secure-password"},
    )

    assert response.status_code == 403


async def test_change_password_clears_required_flag(auth_client: AsyncClient) -> None:
    login_response = await auth_client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": "correct-password"},
    )
    csrf_token = login_response.json()["csrf_token"]

    response = await auth_client.post(
        "/api/auth/password",
        headers={"X-CSRF-Token": csrf_token},
        json={"current_password": "correct-password", "new_password": "new-secure-password"},
    )

    assert response.status_code == 200
    assert response.json()["user"]["must_change_password"] is False


async def test_temporary_password_user_cannot_use_privileged_apis(
    auth_client: AsyncClient,
) -> None:
    login_response = await auth_client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": "correct-password"},
    )

    assert login_response.status_code == 200

    response = await auth_client.get("/api/users")

    assert response.status_code == 403
    assert response.json()["detail"] == "Password change required."


async def test_change_password_revokes_other_sessions(auth_client: AsyncClient) -> None:
    first_login = await auth_client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": "correct-password"},
    )
    csrf_token = first_login.json()["csrf_token"]

    second_client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
    second_login = await second_client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": "correct-password"},
    )
    assert second_login.status_code == 200
    assert (await second_client.get("/api/auth/me")).status_code == 200

    response = await auth_client.post(
        "/api/auth/password",
        headers={"X-CSRF-Token": csrf_token},
        json={"current_password": "correct-password", "new_password": "new-secure-password"},
    )

    assert response.status_code == 200
    assert (await auth_client.get("/api/auth/me")).status_code == 200
    assert (await second_client.get("/api/auth/me")).status_code == 401
    await second_client.aclose()


async def test_change_email_requires_csrf(auth_client: AsyncClient) -> None:
    login_response = await auth_client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": "correct-password"},
    )
    assert login_response.status_code == 200

    response = await auth_client.post(
        "/api/auth/email",
        json={"current_password": "correct-password", "new_email": "admin@aewhitedevs.com"},
    )

    assert response.status_code == 403


async def test_user_can_change_own_email(auth_client: AsyncClient) -> None:
    login_response = await auth_client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": "correct-password"},
    )
    csrf_token = login_response.json()["csrf_token"]

    second_client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
    second_login = await second_client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": "correct-password"},
    )
    assert second_login.status_code == 200

    response = await auth_client.post(
        "/api/auth/email",
        headers={"X-CSRF-Token": csrf_token},
        json={"current_password": "correct-password", "new_email": "admin@aewhitedevs.com"},
    )

    assert response.status_code == 200
    assert response.json()["user"]["email"] == "admin@aewhitedevs.com"
    assert (await second_client.get("/api/auth/me")).status_code == 401

    login_with_new_email = await auth_client.post(
        "/api/auth/login",
        json={"email": "admin@aewhitedevs.com", "password": "correct-password"},
    )
    assert login_with_new_email.status_code == 200
    await second_client.aclose()


async def test_change_email_rejects_wrong_password(auth_client: AsyncClient) -> None:
    login_response = await auth_client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": "correct-password"},
    )
    csrf_token = login_response.json()["csrf_token"]

    response = await auth_client.post(
        "/api/auth/email",
        headers={"X-CSRF-Token": csrf_token},
        json={"current_password": "wrong-password", "new_email": "admin@aewhitedevs.com"},
    )

    assert response.status_code == 400


async def test_change_email_rejects_duplicate_email(auth_client: AsyncClient) -> None:
    login_response = await auth_client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": "correct-password"},
    )
    csrf_token = login_response.json()["csrf_token"]
    password_response = await auth_client.post(
        "/api/auth/password",
        headers={"X-CSRF-Token": csrf_token},
        json={"current_password": "correct-password", "new_password": "new-secure-password"},
    )
    assert password_response.status_code == 200

    created_user = await auth_client.post(
        "/api/users",
        headers={"X-CSRF-Token": csrf_token},
        json={"email": "operator@example.com", "username": "operator", "role": "operator"},
    )
    assert created_user.status_code == 201

    response = await auth_client.post(
        "/api/auth/email",
        headers={"X-CSRF-Token": csrf_token},
        json={"current_password": "new-secure-password", "new_email": "operator@example.com"},
    )

    assert response.status_code == 409


async def test_user_can_persist_preferred_language(auth_client: AsyncClient) -> None:
    login_response = await auth_client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": "correct-password"},
    )
    csrf_token = login_response.json()["csrf_token"]

    response = await auth_client.patch(
        "/api/auth/preferences/language",
        headers={"X-CSRF-Token": csrf_token},
        json={"language": "es"},
    )

    assert response.status_code == 200
    assert response.json()["user"]["preferred_language"] == "es"
    me_response = await auth_client.get("/api/auth/me")
    assert me_response.json()["user"]["preferred_language"] == "es"

    extended_locale = "en-abcdef12-abcdef12"
    extended_response = await auth_client.patch(
        "/api/auth/preferences/language",
        headers={"X-CSRF-Token": csrf_token},
        json={"language": extended_locale},
    )
    assert extended_response.status_code == 200
    assert extended_response.json()["user"]["preferred_language"] == extended_locale


async def test_language_preference_requires_csrf_and_valid_locale(auth_client: AsyncClient) -> None:
    login_response = await auth_client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": "correct-password"},
    )
    csrf_token = login_response.json()["csrf_token"]

    missing_csrf = await auth_client.patch(
        "/api/auth/preferences/language",
        json={"language": "es"},
    )
    invalid_locale = await auth_client.patch(
        "/api/auth/preferences/language",
        headers={"X-CSRF-Token": csrf_token},
        json={"language": "not a locale"},
    )

    assert missing_csrf.status_code == 403
    assert invalid_locale.status_code == 422


async def test_initial_setup_creates_first_admin_only_once() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    async def override_session():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_session

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        status_response = await client.get("/api/auth/setup")
        assert status_response.status_code == 200
        assert status_response.json()["setup_required"] is True
        assert status_response.json()["token_required"] is False

        setup_response = await client.post(
            "/api/auth/setup",
            json={
                "email": "owner@example.com",
                "username": "owner",
                "password": "first-secure-password",
            },
        )
        assert setup_response.status_code == 200
        assert setup_response.json()["user"]["role"] == "admin"
        assert setup_response.json()["user"]["must_change_password"] is False
        assert "ae_netscope_session" in setup_response.cookies

        repeated_setup = await client.post(
            "/api/auth/setup",
            json={
                "email": "other@example.com",
                "username": "other",
                "password": "second-secure-password",
            },
        )
        assert repeated_setup.status_code == 409

        final_status = await client.get("/api/auth/setup")
        assert final_status.json()["setup_required"] is False

        async with session_factory() as session:
            setup_event = await session.scalar(
                select(AuditEvent).where(AuditEvent.event_type == "auth.initial_setup")
            )
            assert setup_event is not None
            await session.execute(delete(User))
            await session.commit()

        tampered_status = await client.get("/api/auth/setup")
        assert tampered_status.json()["setup_required"] is False

    app.dependency_overrides.clear()
    await engine.dispose()


async def test_initial_setup_rejects_invalid_installation_token(monkeypatch) -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    async def override_session():
        async with session_factory() as session:
            yield session

    monkeypatch.setattr(settings, "initial_setup_token", "correct-install-token")
    app.dependency_overrides[get_session] = override_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        status_response = await client.get("/api/auth/setup")
        assert status_response.json()["token_required"] is True

        rejected = await client.post(
            "/api/auth/setup",
            json={
                "email": "owner@example.com",
                "username": "owner",
                "password": "first-secure-password",
                "setup_token": "wrong-install-token",
            },
        )
        accepted = await client.post(
            "/api/auth/setup",
            json={
                "email": "owner@example.com",
                "username": "owner",
                "password": "first-secure-password",
                "setup_token": "correct-install-token",
            },
        )

    assert rejected.status_code == 403
    assert accepted.status_code == 200
    async with session_factory() as session:
        failures = (
            await session.scalars(
                select(AuditEvent).where(AuditEvent.event_type == "auth.initial_setup_failed")
            )
        ).all()
    assert len(failures) == 1
    app.dependency_overrides.clear()
    await engine.dispose()


async def test_managed_setup_uses_token_derived_from_session_secret(monkeypatch) -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    async def override_session():
        async with session_factory() as session:
            yield session

    setup_secret = "managed-installation-secret-at-least-32-bytes"
    monkeypatch.setattr(settings, "app_env", "truenas")
    monkeypatch.setattr(settings, "initial_setup_token", None)
    monkeypatch.setattr(settings, "session_secret", setup_secret)
    app.dependency_overrides[get_session] = override_session

    derived_token = settings.effective_initial_setup_token
    assert derived_token is not None
    assert derived_token.startswith("setup-")
    assert setup_secret not in derived_token

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        setup_status = await client.get("/api/auth/setup")
        raw_secret_response = await client.post(
            "/api/auth/setup",
            json={
                "email": "owner@example.com",
                "username": "owner",
                "password": "first-secure-password",
                "setup_token": setup_secret,
            },
        )
        setup_response = await client.post(
            "/api/auth/setup",
            json={
                "email": "owner@example.com",
                "username": "owner",
                "password": "first-secure-password",
                "setup_token": derived_token,
            },
        )

    assert setup_status.json()["token_required"] is True
    # The session secret itself must never work as the setup token.
    assert raw_secret_response.status_code == 403
    assert setup_response.status_code == 200
    app.dependency_overrides.clear()
    await engine.dispose()


async def test_managed_setup_refuses_unsafe_placeholder_secret(monkeypatch) -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    async def override_session():
        async with session_factory() as session:
            yield session

    monkeypatch.setattr(settings, "app_env", "docker")
    monkeypatch.setattr(settings, "initial_setup_token", None)
    monkeypatch.setattr(
        settings,
        "session_secret",
        "change-me-at-least-32-random-bytes-local-only",
    )
    app.dependency_overrides[get_session] = override_session

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/api/auth/setup",
            json={
                "email": "owner@example.com",
                "username": "owner",
                "password": "first-secure-password",
            },
        )

    assert response.status_code == 503
    assert response.json()["detail"] == "Initial setup token is not configured."
    app.dependency_overrides.clear()
    await engine.dispose()


async def test_concurrent_initial_setup_creates_exactly_one_admin(tmp_path, monkeypatch) -> None:
    database_path = tmp_path / "concurrent-setup.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{database_path.as_posix()}")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    async def override_session():
        async with session_factory() as session:
            yield session

    monkeypatch.setattr(settings, "app_env", "local")
    monkeypatch.setattr(settings, "initial_setup_token", None)
    app.dependency_overrides[get_session] = override_session
    first_client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
    second_client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
    try:
        first_response, second_response = await asyncio.gather(
            first_client.post(
                "/api/auth/setup",
                json={
                    "email": "first@example.com",
                    "username": "first",
                    "password": "first-secure-password",
                },
            ),
            second_client.post(
                "/api/auth/setup",
                json={
                    "email": "second@example.com",
                    "username": "second",
                    "password": "second-secure-password",
                },
            ),
        )
    finally:
        await first_client.aclose()
        await second_client.aclose()

    async with session_factory() as session:
        user_count = await session.scalar(select(func.count(User.id)))

    assert sorted([first_response.status_code, second_response.status_code]) == [200, 409]
    assert user_count == 1
    app.dependency_overrides.clear()
    await engine.dispose()


async def test_expired_lockout_resets_the_failure_count(integration_api) -> None:
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import select

    from app.core.config import settings
    from app.models.user import User

    client, _, factory = integration_api
    async with factory() as session:
        user = await session.scalar(select(User))
        user.failed_login_count = settings.auth_failed_login_limit
        user.locked_until = datetime.now(UTC) - timedelta(minutes=1)
        await session.commit()

    response = await client.post(
        "/api/auth/login",
        json={"email": "integration@example.com", "password": "wrong-password"},
    )
    assert response.status_code == 401

    async with factory() as session:
        user = await session.scalar(select(User))
        assert user.failed_login_count == 1
        assert user.locked_until is None

    correct = await client.post(
        "/api/auth/login",
        json={"email": "integration@example.com", "password": "integration-test-password"},
    )
    assert correct.status_code == 200


async def test_password_change_rejects_reusing_the_current_password(integration_api) -> None:
    from sqlalchemy import select, update

    from app.models.user import User

    client, csrf, factory = integration_api
    async with factory() as session:
        await session.execute(update(User).values(must_change_password=True))
        await session.commit()

    response = await client.post(
        "/api/auth/password",
        headers={"X-CSRF-Token": csrf},
        json={
            "current_password": "integration-test-password",
            "new_password": "integration-test-password",
        },
    )
    assert response.status_code == 400

    async with factory() as session:
        assert (await session.scalar(select(User))).must_change_password is True


def test_initial_setup_requires_a_real_username() -> None:
    from pydantic import ValidationError

    from app.schemas.auth import InitialSetupRequest

    with pytest.raises(ValidationError):
        InitialSetupRequest(email="admin@example.com", username="   ", password="x" * 12)
    assert (
        InitialSetupRequest(email="admin@example.com", username=" admin ", password="x" * 12)
        .username
        == "admin"
    )


@pytest.mark.parametrize(
    ("email", "token_suffix"),
    [("admin@truenas.local", ""), ("admin@example.com", " \n")],
)
async def test_truenas_style_initial_setup(monkeypatch, email, token_suffix) -> None:
    from httpx import ASGITransport, AsyncClient
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.core.config import settings
    from app.db.base import Base
    from app.db.session import get_session
    from app.main import app
    from app.services.setup import ensure_app_state

    secret = "truenas-session-secret-with-more-than-32-chars"
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "session_secret", secret)
    monkeypatch.setattr(settings, "initial_setup_token", None)
    settings.__dict__.pop("effective_initial_setup_token", None)
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with factory() as session:
        await ensure_app_state(session)
        await session.commit()

    async def override_session():
        async with factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            setup = await client.post(
                "/api/auth/setup",
                json={
                    "email": email,
                    "username": "admin",
                    "password": "a-long-password-123",
                    "setup_token": settings.effective_initial_setup_token + token_suffix,
                },
            )
            assert setup.status_code == 200, setup.text
            assert setup.json()["user"]["email"] == email

            csrf = setup.json()["csrf_token"]
            await client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})
            login = await client.post(
                "/api/auth/login",
                json={"email": email.upper(), "password": "a-long-password-123"},
            )
            assert login.status_code == 200, login.text
    finally:
        app.dependency_overrides.clear()
        settings.__dict__.pop("effective_initial_setup_token", None)
        await engine.dispose()


@pytest.mark.parametrize(
    ("email", "valid"),
    [
        ("admin@truenas.local", True),
        ("admin@nas.home.arpa", True),
        ("admin@home.lan", True),
        ("admin@lab.test", False),
        ("admin@localhost", False),
        ("@truenas.local", False),
    ],
)
def test_account_emails_accept_local_network_domains(email, valid) -> None:
    from pydantic import ValidationError

    from app.schemas.auth import LoginRequest

    if valid:
        assert LoginRequest(email=email, password="x").email == email
    else:
        with pytest.raises(ValidationError):
            LoginRequest(email=email, password="x")


async def test_startup_prints_derived_setup_token_only_while_setup_is_pending(
    monkeypatch, capsys
) -> None:
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app import main as main_module
    from app.core.config import settings
    from app.db.base import Base

    monkeypatch.setattr(settings, "app_env", "truenas")
    monkeypatch.setattr(settings, "initial_setup_token", None)
    monkeypatch.setattr(settings, "session_secret", "managed-installation-secret-at-least-32-bytes")
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    monkeypatch.setattr(main_module, "SessionLocal", factory)
    try:
        await main_module.announce_pending_initial_setup()
        pending_output = capsys.readouterr().err
        assert settings.effective_initial_setup_token in pending_output
        assert settings.session_secret not in pending_output

        async with factory() as session:
            session.add(
                User(
                    email="owner@example.com",
                    username="owner",
                    password_hash="unused",
                    role="admin",
                )
            )
            await session.commit()
        await main_module.announce_pending_initial_setup()
        assert capsys.readouterr().err == ""
    finally:
        await engine.dispose()


def test_setup_token_cli_prints_the_effective_token(monkeypatch, capsys) -> None:
    from app import setup_token_cli
    from app.core.config import settings

    monkeypatch.setattr(settings, "app_env", "truenas")
    monkeypatch.setattr(settings, "initial_setup_token", None)
    monkeypatch.setattr(settings, "session_secret", "managed-installation-secret-at-least-32-bytes")
    assert setup_token_cli.main() == 0
    assert capsys.readouterr().out.strip() == settings.effective_initial_setup_token

    monkeypatch.setattr(settings, "session_secret", "change-me-placeholder")
    assert setup_token_cli.main() == 1
