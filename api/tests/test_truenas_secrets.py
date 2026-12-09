from pathlib import Path

import yaml

TRUENAS_APP = (
    Path(__file__).resolve().parents[2] / "truenas" / "ix-dev" / "community" / "ae-netscope"
)
OPTIONAL_SECRETS = [
    "initial_setup_token",
    "data_encryption_key",
    "data_decryption_fallback_keys",
    "mfa_encryption_key",
    "mfa_decryption_fallback_keys",
    "backup_encryption_key",
    "backup_decryption_fallback_keys",
]


def _app_questions() -> dict:
    questions = yaml.safe_load((TRUENAS_APP / "questions.yaml").read_text(encoding="utf-8"))
    app_question = next(q for q in questions["questions"] if q["variable"] == "ae_netscope")
    return {item["variable"]: item for item in app_question["schema"]["attrs"]}


def test_truenas_offers_optional_private_secrets_separate_from_session_secret():
    questions = _app_questions()
    for name in OPTIONAL_SECRETS:
        schema = questions[name]["schema"]
        assert schema["private"] is True
        assert schema.get("required", False) is False
        assert schema["default"] == ""
    assert "initial setup token" not in questions["session_secret"]["description"].lower()


def test_truenas_template_passes_optional_secrets_only_when_set():
    template = (TRUENAS_APP / "templates" / "docker-compose.yaml").read_text(encoding="utf-8")
    for name in OPTIONAL_SECRETS:
        assert f'"{name}"' in template
    assert "values.ae_netscope.get(name)" in template
