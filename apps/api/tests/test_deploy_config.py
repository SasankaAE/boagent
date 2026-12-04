from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_deploy_files_do_not_contain_local_passwords() -> None:
    dockerfile = (REPO_ROOT / "apps" / "api" / "Dockerfile").read_text(encoding="utf-8")
    ignored = (REPO_ROOT / "apps" / "api" / ".dockerignore").read_text(encoding="utf-8")
    blueprint = (REPO_ROOT / "render.yaml").read_text(encoding="utf-8")
    for text in (dockerfile, blueprint):
        assert "boagent_owner:boagent_owner" not in text
        assert "boagent_app:boagent_app" not in text
        assert "postgres:postgres" not in text
    assert ".env" in ignored
    assert blueprint.count("plan: free") == 2
    assert "0.5c-512mb" not in blueprint
    assert "0.1c-256mb" not in blueprint
    assert "postgresMajorVersion: \"16\"" in blueprint
    assert "healthCheckPath: /health" in blueprint
    assert "DATABASE_URL_APP" in blueprint
    assert "sync: false" in blueprint
    assert "BOOTSTRAP_DATABASE_URL" not in blueprint
    assert "BOAGENT_OWNER_PASSWORD" not in blueprint
    assert "ADMIN_API_TOKEN" not in blueprint
    assert "preDeployCommand" not in blueprint
    assert "0.0.0.0" in dockerfile
    assert "${PORT:-8000}" in dockerfile
