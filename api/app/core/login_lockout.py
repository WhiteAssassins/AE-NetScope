"""Failed sign-in counters per account and source address.

Counting failures per (email, source IP) means a stranger who keeps entering wrong
passwords only locks themselves out, instead of locking the account for its owner.
Unknown emails are counted the same way, so a lockout does not reveal whether an
account exists. The account-wide counter on the user row stays as a higher backstop
against guessing from many addresses.
"""

import logging
from dataclasses import dataclass

from redis.exceptions import RedisError

from app.core.config import settings
from app.core.redis import get_redis_client
from app.core.security import hash_rate_limit_identifier

logger = logging.getLogger(__name__)

KEY_PREFIX = "ae_netscope:login-fail"


class LoginLockoutUnavailableError(Exception):
    """Redis is unreachable and the deployment does not allow failing open."""


@dataclass(frozen=True)
class SourceLockout:
    available: bool
    locked: bool


def _account_prefix(email: str) -> str:
    return f"{KEY_PREFIX}:{hash_rate_limit_identifier(email.strip().lower())}"


def _source_key(email: str, ip_address: str | None) -> str:
    return f"{_account_prefix(email)}:{hash_rate_limit_identifier(ip_address or 'unknown')}"


def _unavailable(exc: RedisError) -> SourceLockout:
    if settings.redis_rate_limit_fail_open:
        return SourceLockout(available=False, locked=False)
    raise LoginLockoutUnavailableError("Login lockout service unavailable.") from exc


async def source_lockout(email: str, ip_address: str | None) -> SourceLockout:
    redis = get_redis_client()
    try:
        current = await redis.get(_source_key(email, ip_address))
    except RedisError as exc:
        return _unavailable(exc)
    finally:
        await redis.aclose()
    return SourceLockout(
        available=True,
        locked=int(current or 0) >= settings.auth_failed_login_limit,
    )


async def record_source_failure(email: str, ip_address: str | None) -> None:
    key = _source_key(email, ip_address)
    redis = get_redis_client()
    try:
        # One MULTI transaction: the counter never exists without an expiry, so a
        # dropped connection cannot leave a source locked out for good. NX also gives
        # an expiry to a counter left without one (Redis 7+ / Valkey).
        async with redis.pipeline(transaction=True) as pipe:
            pipe.incr(key)
            pipe.expire(key, settings.auth_lockout_minutes * 60, nx=True)
            await pipe.execute()
    except RedisError as exc:
        _unavailable(exc)
    finally:
        await redis.aclose()


async def clear_source_failure(email: str, ip_address: str | None) -> None:
    redis = get_redis_client()
    try:
        await redis.delete(_source_key(email, ip_address))
    except RedisError:
        logger.warning("Could not clear the failed sign-in counter for a source.")
    finally:
        await redis.aclose()


async def clear_account_failures(email: str) -> None:
    """Remove every source counter of an account, when an administrator unlocks it."""
    redis = get_redis_client()
    try:
        keys = [key async for key in redis.scan_iter(match=f"{_account_prefix(email)}:*")]
        if keys:
            await redis.delete(*keys)
    except RedisError:
        logger.warning("Could not clear the failed sign-in counters for an account.")
    finally:
        await redis.aclose()
