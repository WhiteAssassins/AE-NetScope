import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from app.core.config import Settings


@pytest.mark.parametrize("https_mode", [False, True])
def test_catalog_runtime_requires_no_integration_configuration(https_mode):
    settings = Settings(
        _env_file=None,
        app_env="production",
        app_name="AE NetScope",
        app_web_dist_dir="/app/web",
        session_secret="catalog-session-secret-with-at-least-32-characters",
        postgres_host="postgres",
        postgres_password="catalog-database-password",
        redis_host="redis",
        redis_password="catalog-redis-password",
        session_cookie_secure=https_mode,
        security_hsts_enabled=https_mode,
    )
    assert settings.runtime_security_errors() == []
    assert settings.database_url.startswith("postgresql+asyncpg://")
    assert settings.effective_session_cookie_secure is https_mode
    assert settings.effective_hsts_enabled is https_mode
    assert settings.redis_rate_limit_fail_open is False
    assert settings.auto_update_enabled is False


def test_api_import_and_health_routes_do_not_require_gateway_sdk():
    program = """
import importlib.abc
import json
import sys

class RejectGatewaySDK(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "mcp" or fullname.startswith("mcp."):
            raise ImportError("Gateway SDK is not installed in the application image")
        return None

sys.meta_path.insert(0, RejectGatewaySDK())
from app.main import app
print(json.dumps(list(app.openapi()["paths"])))
"""
    environment = {
        key: value
        for key, value in os.environ.items()
        if key not in {"NETSCOPE_API_URL", "NETSCOPE_API_TOKEN", "DATABASE_URL"}
    }
    environment.update(
        {
            "APP_ENV": "production",
            "APP_WEB_DIST_DIR": "",
            "SESSION_SECRET": "catalog-session-secret-with-at-least-32-characters",
            "POSTGRES_PASSWORD": "catalog-database-password",
            "REDIS_PASSWORD": "catalog-redis-password",
        }
    )
    result = subprocess.run(
        [sys.executable, "-c", program],
        env=environment,
        capture_output=True,
        text=True,
        check=True,
        timeout=20,
    )
    routes = json.loads(result.stdout)
    assert "/api/health/live" in routes
    assert "/api/health/ready" in routes
    assert "/api/integrations/tokens" in routes
    assert "/mcp" not in routes


REPO_ROOT = Path(__file__).resolve().parents[2]
TRUENAS_APP = REPO_ROOT / "truenas" / "ix-dev" / "community" / "ae-netscope"


def _load_yaml(path: Path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _question_paths(attrs, prefix=()):
    """Return every value path the TrueNAS install form can produce."""
    paths = {}
    for item in attrs:
        path = (*prefix, item["variable"])
        paths[path] = item.get("schema", {})
        schema = item.get("schema", {})
        if schema.get("type") == "dict":
            paths.update(_question_paths(schema.get("attrs", []), path))
    return paths


def _value_paths(values, prefix=()):
    paths = set()
    if isinstance(values, dict):
        for key, value in values.items():
            path = (*prefix, key)
            paths.add(path)
            paths.update(_value_paths(value, path))
    return paths


def test_truenas_template_only_reads_values_the_install_form_defines():
    template = (TRUENAS_APP / "templates" / "docker-compose.yaml").read_text(encoding="utf-8")
    questions = _question_paths(_load_yaml(TRUENAS_APP / "questions.yaml")["questions"])
    ix_values = _value_paths(_load_yaml(TRUENAS_APP / "ix_values.yaml"))
    defined = set(questions) | ix_values

    used = set()
    for match in re.finditer(r"values\.([a-z_][a-z0-9_]*(?:\.[a-z_][a-z0-9_]*)*)(\()?", template):
        path = tuple(match.group(1).split("."))
        # A trailing call such as `.rstrip(` is a string method, not a value.
        used.add(path[:-1] if match.group(2) else path)
    # Values the library resolves itself, or that the template only walks into.
    library_paths = {("consts",), ("images",)}
    missing = sorted(
        ".".join(path)
        for path in used
        if path not in defined and path[:1] not in {p[:1] for p in library_paths}
    )
    assert missing == []


@pytest.mark.parametrize(
    ("question", "field"),
    [
        ("session_ttl_seconds", "session_ttl_seconds"),
        ("max_import_json_bytes", "max_import_json_bytes"),
    ],
)
def test_truenas_question_ranges_fit_backend_limits(question, field):
    questions = _question_paths(_load_yaml(TRUENAS_APP / "questions.yaml")["questions"])
    schema = questions[("ae_netscope", question)]
    metadata = Settings.model_fields[field].metadata
    lower = next(item.ge for item in metadata if hasattr(item, "ge"))
    upper = next(item.le for item in metadata if hasattr(item, "le"))
    assert lower <= schema["min"] <= schema["default"] <= schema["max"] <= upper


def test_truenas_form_offers_no_option_that_blocks_startup():
    questions = _question_paths(_load_yaml(TRUENAS_APP / "questions.yaml")["questions"])
    # Fail-open rate limiting is refused outside local development.
    assert ("ae_netscope", "redis_rate_limit_fail_open") not in questions


def test_truenas_package_targets_current_release():
    version = (REPO_ROOT / "VERSION").read_text(encoding="utf-8").strip()
    app = _load_yaml(TRUENAS_APP / "app.yaml")
    image_tag = _load_yaml(TRUENAS_APP / "ix_values.yaml")["images"]["image"]["tag"]
    assert app["app_version"] == version
    assert image_tag.split("@", 1)[0] == f"v{version}"
