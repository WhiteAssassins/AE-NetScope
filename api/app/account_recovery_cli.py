"""Recover an account from the server when no administrator can sign in.

Run inside the application container, for example after the only administrator lost
their authenticator:

    python -m app.account_recovery_cli --email admin@example.com

It sets a temporary password that must be changed at the next sign-in, turns off TOTP,
removes passkeys, signs the account out everywhere, revokes its integration tokens,
clears the lockout and reactivates the account. The temporary password is printed once.
"""

import argparse
import asyncio
import sys

from sqlalchemy import select

from app.core.login_lockout import clear_account_failures
from app.db.session import SessionLocal
from app.models.user import User
from app.services.audit import write_audit_event
from app.services.integrations import revoke_integration_tokens
from app.services.users import (
    remove_user_passkeys,
    reset_managed_user_password,
    revoke_user_sessions,
)


async def recover_account(email: str) -> str | None:
    """Reset the account's credentials and return its temporary password."""
    normalized_email = email.strip().lower()
    async with SessionLocal() as session:
        user = await session.scalar(select(User).where(User.email == normalized_email))
        if user is None:
            return None
        user, temporary_password = await reset_managed_user_password(session, user)
        user.is_active = True
        user.totp_enabled = False
        user.totp_secret_encrypted = None
        user.last_totp_counter = None
        await remove_user_passkeys(session, user)
        await revoke_user_sessions(session, user)
        await revoke_integration_tokens(session, user)
        # Same event types and messages as the administrator actions, so the audit
        # history shows them; no actor, because nobody was signed in.
        await write_audit_event(
            session, "users.password_reset", f"Password reset for: {user.email}"
        )
        await write_audit_event(
            session,
            "users.mfa_reset",
            f"Multi-factor authentication reset for: {user.email}",
        )
        await session.commit()
    await clear_account_failures(normalized_email)
    return temporary_password


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--email", required=True, help="Email of the account to recover.")
    args = parser.parse_args(argv)

    temporary_password = asyncio.run(recover_account(args.email))
    if temporary_password is None:
        print(f"No account uses the email {args.email.strip().lower()}.", file=sys.stderr)
        return 1
    print(
        "Account recovered. Sign in with this temporary password and choose a new one:",
        file=sys.stderr,
    )
    print(temporary_password)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
