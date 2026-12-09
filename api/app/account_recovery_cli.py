"""Recover an account from the server when no administrator can sign in.

Run inside the application container, for example after the only administrator lost
their authenticator:

    python -m app.account_recovery_cli --email admin@example.com

It asks twice for a new password (or reads it from standard input with
--password-stdin), sets it, turns off TOTP, removes passkeys, signs the account out
everywhere, revokes its integration tokens, clears the lockout and reactivates the
account. The password is never printed.
"""

import argparse
import asyncio
import getpass
import sys

from sqlalchemy import select

from app.core.login_lockout import clear_account_failures
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.user import User
from app.schemas.auth import require_meaningful_password
from app.services.audit import write_audit_event
from app.services.integrations import revoke_integration_tokens
from app.services.users import remove_user_passkeys, revoke_user_sessions

MAX_PASSWORD_LENGTH = 1024


def validate_new_password(password: str) -> str:
    if len(password) > MAX_PASSWORD_LENGTH:
        raise ValueError(f"Password must contain at most {MAX_PASSWORD_LENGTH} characters.")
    return require_meaningful_password(password)


async def recover_account(email: str, new_password: str) -> bool:
    """Reset the account's credentials to ``new_password``; False if no account matches."""
    validate_new_password(new_password)
    normalized_email = email.strip().lower()
    async with SessionLocal() as session:
        user = await session.scalar(select(User).where(User.email == normalized_email))
        if user is None:
            return False
        user.password_hash = hash_password(new_password)
        user.must_change_password = False
        user.locked_until = None
        user.failed_login_count = 0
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
    return True


def read_new_password(from_stdin: bool) -> str:
    if from_stdin:
        return sys.stdin.readline().rstrip("\r\n")
    password = getpass.getpass("New password: ")
    if getpass.getpass("Repeat the new password: ") != password:
        raise ValueError("The passwords do not match.")
    return password


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--email", required=True, help="Email of the account to recover.")
    parser.add_argument(
        "--password-stdin",
        action="store_true",
        help="Read the new password from the first line of standard input.",
    )
    args = parser.parse_args(argv)

    try:
        password = validate_new_password(read_new_password(args.password_stdin))
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    if not asyncio.run(recover_account(args.email, password)):
        print(f"No account uses the email {args.email.strip().lower()}.", file=sys.stderr)
        return 1
    print("Account recovered. Sign in with the new password.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
