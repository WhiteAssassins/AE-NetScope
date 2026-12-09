"""Print the initial setup token, for example from a shell inside the container."""

import sys

from app.core.config import settings


def main() -> int:
    token = settings.effective_initial_setup_token
    if token is None:
        print(
            "No initial setup token is configured. Set INITIAL_SETUP_TOKEN, or a "
            "SESSION_SECRET of at least 32 random characters.",
            file=sys.stderr,
        )
        return 1
    print(token)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
