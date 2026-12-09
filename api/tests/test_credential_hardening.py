import asyncio

import pytest
from httpx import ASGITransport, AsyncClient
from redis.exceptions import RedisError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.security import hash_password, verify_password
from app.db.base import Base
from app.db.session import get_session
from app.main import app
from app.models.security import WebAuthnCredential
from app.models.user import User


class MemoryRedis:
    """Just enough of Redis for the login lockout counters."""

    def __init__(self) -> None:
        self.values: dict[str, int] = {}
        self.expiries: dict[str, int] = {}

    async def get(self, key: str) -> str | None:
        value = self.values.get(key)
        return None if value is None else str(value)

    async def incr(self, key: str) -> int:
        self.values[key] = self.values.get(key, 0) + 1
        return self.values[key]

    async def expire(self, key: str, seconds: int, nx: bool = False) -> bool:
        if key not in self.values or (nx and key in self.expiries):
            return False
        self.expiries[key] = seconds
        return True

    async def delete(self, *keys: str) -> int:
        for key in keys:
            self.expiries.pop(key, None)
        return sum(self.values.pop(key, None) is not None for key in keys)

    def pipeline(self, transaction: bool = True) -> "MemoryPipeline":
        assert transaction, "the lockout counter must be updated in a transaction"
        return MemoryPipeline(self)

    async def scan_iter(self, match: str | None = None):
        prefix = (match or "").rstrip("*")
        for key in list(self.values):
            if key.startswith(prefix):
                yield key

    async def aclose(self) -> None:
        return None


class MemoryPipeline:
    def __init__(self, redis: MemoryRedis) -> None:
        self.redis = redis
        self.commands: list[tuple[str, tuple, dict]] = []

    async def __aenter__(self) -> "MemoryPipeline":
        return self

    async def __aexit__(self, *exc_info) -> None:
        self.commands.clear()

    def incr(self, key: str) -> "MemoryPipeline":
        self.commands.append(("incr", (key,), {}))
        return self

    def expire(self, key: str, seconds: int, nx: bool = False) -> "MemoryPipeline":
        self.commands.append(("expire", (key, seconds), {"nx": nx}))
        return self

    async def execute(self) -> list:
        results = [
            await getattr(self.redis, name)(*args, **kwargs) for name, args, kwargs in self.commands
        ]
        self.commands.clear()
        return results


@pytest.fixture
def memory_redis(monkeypatch):
    store = MemoryRedis()
    monkeypatch.setattr("app.core.login_lockout.get_redis_client", lambda: store)
    return store


@pytest.fixture
async def accounts():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with factory() as session:
        session.add_all(
            [
                User(
                    email="admin@example.com",
                    username="admin",
                    password_hash=hash_password("admin-password-123"),
                    role="admin",
                ),
                User(
                    email="operator@example.com",
                    username="operator",
                    password_hash=hash_password("operator-password-123"),
                    role="operator",
                ),
            ]
        )
        await session.commit()

    async def override_session():
        async with factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    yield factory
    app.dependency_overrides.clear()
    await engine.dispose()


def client_from(ip_address: str) -> AsyncClient:
    transport = ASGITransport(app=app, client=(ip_address, 50000))
    return AsyncClient(transport=transport, base_url="http://test")


async def login(client: AsyncClient, email: str, password: str):
    return await client.post("/api/auth/login", json={"email": email, "password": password})


async def add_passkey(factory, email: str) -> None:
    async with factory() as session:
        user = await session.scalar(select(User).where(User.email == email))
        session.add(
            WebAuthnCredential(
                user_id=user.id,
                credential_id=f"credential-{email}".encode(),
                public_key=b"public-key",
                sign_count=0,
                name="Laptop",
                transports="[]",
            )
        )
        await session.commit()


async def passkey_count(factory, email: str) -> int:
    async with factory() as session:
        user = await session.scalar(select(User).where(User.email == email))
        return await session.scalar(
            select(func.count(WebAuthnCredential.id)).where(WebAuthnCredential.user_id == user.id)
        )


async def test_deactivating_with_patch_revokes_integration_tokens(accounts) -> None:
    async with client_from("10.0.0.2") as operator, client_from("10.0.0.1") as admin:
        operator_csrf = (
            await login(operator, "operator@example.com", "operator-password-123")
        ).json()["csrf_token"]
        issued = await operator.post(
            "/api/integrations/tokens",
            headers={"X-CSRF-Token": operator_csrf},
            json={"name": "Tools", "password": "operator-password-123", "allow_write": True},
        )
        assert issued.status_code == 201
        bearer = {"Authorization": f"Bearer {issued.json()['token']}"}

        admin_csrf = (await login(admin, "admin@example.com", "admin-password-123")).json()[
            "csrf_token"
        ]
        users = (await admin.get("/api/users")).json()
        operator_id = next(item["id"] for item in users if item["email"] == "operator@example.com")
        headers = {"X-CSRF-Token": admin_csrf}
        deactivated = await admin.patch(
            f"/api/users/{operator_id}", headers=headers, json={"is_active": False}
        )
        assert deactivated.status_code == 200
        reactivated = await admin.patch(
            f"/api/users/{operator_id}", headers=headers, json={"is_active": True}
        )
        assert reactivated.status_code == 200

        async with client_from("10.0.0.3") as tool:
            assert (await tool.get("/api/inventory/devices", headers=bearer)).status_code == 401


async def test_password_change_removes_passkeys(accounts) -> None:
    await add_passkey(accounts, "operator@example.com")
    async with client_from("10.0.0.2") as operator:
        csrf = (await login(operator, "operator@example.com", "operator-password-123")).json()[
            "csrf_token"
        ]
        changed = await operator.post(
            "/api/auth/password",
            headers={"X-CSRF-Token": csrf},
            json={
                "current_password": "operator-password-123",
                "new_password": "operator-password-456",
            },
        )
        assert changed.status_code in {200, 204}
    assert await passkey_count(accounts, "operator@example.com") == 0


async def test_admin_password_reset_removes_passkeys(accounts) -> None:
    await add_passkey(accounts, "operator@example.com")
    async with client_from("10.0.0.1") as admin:
        csrf = (await login(admin, "admin@example.com", "admin-password-123")).json()["csrf_token"]
        users = (await admin.get("/api/users")).json()
        operator_id = next(item["id"] for item in users if item["email"] == "operator@example.com")
        reset = await admin.post(
            f"/api/users/{operator_id}/reset-password", headers={"X-CSRF-Token": csrf}
        )
        assert reset.status_code == 200
    assert await passkey_count(accounts, "operator@example.com") == 0


async def test_failures_from_one_address_do_not_lock_the_owner_out(
    accounts, memory_redis, monkeypatch
) -> None:
    monkeypatch.setattr(settings, "auth_failed_login_limit", 3)
    async with client_from("203.0.113.9") as attacker, client_from("192.168.1.20") as owner:
        for _ in range(3):
            response = await login(attacker, "admin@example.com", "wrong-password")
            assert response.status_code == 401
        # The attacker's address is locked out, even with the right password.
        locked = await login(attacker, "admin@example.com", "admin-password-123")
        assert locked.status_code == 423
        # The owner, from another address, still signs in.
        assert (await login(owner, "admin@example.com", "admin-password-123")).status_code == 200


async def test_lockout_does_not_reveal_whether_an_account_exists(
    accounts, memory_redis, monkeypatch
) -> None:
    monkeypatch.setattr(settings, "auth_failed_login_limit", 2)
    async with client_from("203.0.113.9") as attacker:
        statuses = {}
        for email in ("admin@example.com", "nobody@example.com"):
            for _ in range(2):
                await login(attacker, email, "wrong-password")
            statuses[email] = (await login(attacker, email, "wrong-password")).status_code
    assert statuses == {"admin@example.com": 423, "nobody@example.com": 423}


async def test_account_backstop_locks_after_failures_from_many_addresses(
    accounts, memory_redis, monkeypatch
) -> None:
    monkeypatch.setattr(settings, "auth_failed_login_limit", 10)
    monkeypatch.setattr(settings, "auth_account_failed_login_limit", 4)
    for index in range(4):
        async with client_from(f"198.51.100.{index + 1}") as attacker:
            assert (await login(attacker, "admin@example.com", "wrong")).status_code == 401
    async with client_from("192.168.1.20") as owner:
        assert (await login(owner, "admin@example.com", "admin-password-123")).status_code == 423


async def test_concurrent_failures_are_all_counted(tmp_path, monkeypatch) -> None:
    database = tmp_path / "lockout.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{database.as_posix()}")
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with factory() as session:
        session.add(
            User(
                email="admin@example.com",
                username="admin",
                password_hash=hash_password("admin-password-123"),
                role="admin",
            )
        )
        await session.commit()

    async def override_session():
        async with factory() as session:
            yield session

    monkeypatch.setattr(settings, "auth_failed_login_limit", 100)
    app.dependency_overrides[get_session] = override_session
    clients = [client_from(f"198.51.100.{index}") for index in range(1, 7)]
    try:
        responses = await asyncio.gather(
            *(login(client, "admin@example.com", "wrong-password") for client in clients)
        )
    finally:
        for client in clients:
            await client.aclose()
        app.dependency_overrides.clear()
    assert [response.status_code for response in responses] == [401] * 6
    async with factory() as session:
        user = await session.scalar(select(User))
        assert user.failed_login_count == 6
    await engine.dispose()


async def test_login_fails_closed_when_lockout_store_is_down(accounts, monkeypatch) -> None:
    class DownRedis(MemoryRedis):
        async def get(self, key: str) -> str | None:
            raise RedisError("down")

    monkeypatch.setattr("app.core.login_lockout.get_redis_client", lambda: DownRedis())
    monkeypatch.setattr(settings, "redis_rate_limit_fail_open", False)
    monkeypatch.setattr("app.core.rate_limit.get_redis_client", lambda: MemoryRedis())
    async with client_from("192.168.1.20") as owner:
        response = await login(owner, "admin@example.com", "admin-password-123")
    assert response.status_code == 503


async def test_recovery_command_restores_access_without_mfa(accounts, memory_redis, monkeypatch):
    from app import account_recovery_cli

    async with accounts() as session:
        admin = await session.scalar(select(User).where(User.email == "admin@example.com"))
        admin.totp_enabled = True
        admin.totp_secret_encrypted = "lost-authenticator"
        admin.is_active = False
        await session.commit()
    await add_passkey(accounts, "admin@example.com")
    monkeypatch.setattr(account_recovery_cli, "SessionLocal", accounts)

    new_password = "recovered-admin-passphrase"
    assert await account_recovery_cli.recover_account(" ADMIN@example.com ", new_password)
    assert not await account_recovery_cli.recover_account("nobody@example.com", new_password)
    with pytest.raises(ValueError):
        await account_recovery_cli.recover_account("admin@example.com", "   short    ")

    async with accounts() as session:
        admin = await session.scalar(select(User).where(User.email == "admin@example.com"))
        assert admin.is_active is True
        assert admin.totp_enabled is False
        assert admin.totp_secret_encrypted is None
        assert admin.must_change_password is False
        assert verify_password(new_password, admin.password_hash)
    assert await passkey_count(accounts, "admin@example.com") == 0
    async with client_from("192.168.1.20") as owner:
        assert (await login(owner, "admin@example.com", new_password)).status_code == 200


def test_recovery_command_reads_the_password_without_printing_it(monkeypatch, capsys):
    import io

    from app import account_recovery_cli

    received = {}

    async def fake_recover(email: str, password: str) -> bool:
        received.update(email=email, password=password)
        return True

    monkeypatch.setattr(account_recovery_cli, "recover_account", fake_recover)
    monkeypatch.setattr("sys.stdin", io.StringIO("recovered-admin-passphrase\n"))

    assert account_recovery_cli.main(["--email", "admin@example.com", "--password-stdin"]) == 0
    assert received == {"email": "admin@example.com", "password": "recovered-admin-passphrase"}
    output = capsys.readouterr()
    assert "recovered-admin-passphrase" not in output.out + output.err

    monkeypatch.setattr("sys.stdin", io.StringIO("short\n"))
    assert account_recovery_cli.main(["--email", "admin@example.com", "--password-stdin"]) == 2

    answers = iter(["recovered-admin-passphrase", "something-else-entirely"])
    monkeypatch.setattr(account_recovery_cli.getpass, "getpass", lambda prompt: next(answers))
    assert account_recovery_cli.main(["--email", "admin@example.com"]) == 2


async def test_every_source_counter_expires(memory_redis):
    from app.core import login_lockout

    # A counter left without an expiry, e.g. by an interrupted older write.
    stale_key = login_lockout._source_key("admin@example.com", "203.0.113.9")
    memory_redis.values[stale_key] = 3

    await login_lockout.record_source_failure("admin@example.com", "203.0.113.9")
    await login_lockout.record_source_failure("viewer@example.com", "203.0.113.9")

    assert memory_redis.values[stale_key] == 4
    assert set(memory_redis.expiries) == set(memory_redis.values)
    assert all(
        seconds == settings.auth_lockout_minutes * 60 for seconds in memory_redis.expiries.values()
    )
