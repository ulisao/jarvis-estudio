"""Contenedores con lo mínimo: usuario sin privilegios, sin capacidades y redes separadas
(blindaje 2026-10-28). Se lee el YAML; `docker compose config` se prueba a mano."""

from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent.parent


def compose() -> dict:
    return yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))


def builder() -> dict:
    data = yaml.safe_load((ROOT / "apps/factory/compose.builder.yml").read_text(encoding="utf-8"))
    return data["services"]["builder"]


def test_dockerfile_corre_sin_root_con_uid_1000():
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "--uid 1000" in dockerfile
    lines = [line.strip() for line in dockerfile.splitlines() if line.strip()]
    assert any(line.startswith("USER ") and "root" not in line for line in lines)
    user_at = lines.index(next(line for line in lines if line.startswith("USER ")))
    assert user_at > lines.index(next(line for line in lines if line.startswith("RUN") and "pip install" in line))


def test_dependencias_de_tests_aparte():
    runtime = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    dev = (ROOT / "requirements-dev.txt").read_text(encoding="utf-8")
    assert "pytest" not in runtime and "-r requirements.txt" in dev and "pytest==" in dev
    assert "djangorestframework" not in runtime  # no hay ninguna vista de DRF


@pytest.mark.parametrize("name", ["web", "worker", "beat"])
def test_app_sin_capacidades_ni_escalada(name):
    svc = compose()["services"][name]
    assert svc["cap_drop"] == ["ALL"]
    assert "no-new-privileges:true" in svc["security_opt"]


def test_redis_y_cloudflared_sin_capacidades():
    services = compose()["services"]
    for name in ("redis", "cloudflared"):
        assert services[name]["cap_drop"] == ["ALL"], name
        assert "no-new-privileges:true" in services[name]["security_opt"], name
    assert services["redis"]["user"] == "redis"  # el entrypoint no necesita root para bajar


def test_redis_pide_contraseña_y_la_app_la_usa():
    data = compose()
    redis = data["services"]["redis"]
    assert "--requirepass" in redis["command"]
    assert redis["environment"]["REDISCLI_AUTH"].startswith("${REDIS_PASSWORD")  # healthcheck
    app_env = data["services"]["web"]["environment"]
    assert "${REDIS_PASSWORD" in app_env["REDIS_URL"]


def test_migrate_corre_una_vez_antes_que_web_worker_y_beat():
    services = compose()["services"]
    migrate = services["migrate"]
    assert "manage.py migrate" in migrate["command"] and migrate["restart"] == "no"
    for name in ("web", "worker", "beat"):
        assert services[name]["depends_on"]["migrate"] == {"condition": "service_completed_successfully"}, name


def test_el_estado_de_beat_vive_en_un_volumen():
    beat = compose()["services"]["beat"]
    assert "/tmp/" not in beat["command"]
    assert "--schedule /var/lib/celerybeat/schedule" in beat["command"]
    assert "beatdata:/var/lib/celerybeat" in beat["volumes"]
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "/var/lib/celerybeat" in dockerfile  # dueño jarvis: el volumen nuevo lo hereda


def test_gunicorn_espera_60_segundos():
    assert "--timeout 60" in compose()["services"]["web"]["command"]


def test_worker_termina_lo_que_estaba_haciendo_antes_de_cortar():
    # docker compose stop/up --build: el worker tiene 5 minutos para el apagado tibio.
    assert compose()["services"]["worker"]["stop_grace_period"] == "5m"


def test_postgres_sin_escalada():
    # Postgres arranca como root para ajustar permisos y baja con gosu: sin cap_drop.
    assert "no-new-privileges:true" in compose()["services"]["postgres"]["security_opt"]


def test_redes_separadas():
    data = compose()
    services = data["services"]
    assert data["networks"]["backend"]["internal"] is True
    assert set(services["postgres"]["networks"]) == {"backend"}
    assert set(services["redis"]["networks"]) == {"backend"}
    assert set(services["beat"]["networks"]) == {"backend"}
    assert set(services["cloudflared"]["networks"]) == {"edge"}
    assert set(services["web"]["networks"]) == {"edge", "backend", "default"}
    assert set(services["worker"]["networks"]) == {"backend", "default"}


def test_builder_apagado_sin_root_y_sin_el_repo():
    svc = builder()
    assert svc["profiles"] == ["fabrica"]
    assert svc["user"] == "node"
    assert svc["cap_drop"] == ["ALL"] and "no-new-privileges:true" in svc["security_opt"]
    volumes = svc["volumes"]
    assert "../..:/app" not in volumes  # el repo entero (con el .env) ya no se monta
    assert "../../builds:/app/builds" in volumes
    assert all(v.endswith(":ro") for v in volumes if "node_builder" in v)
    assert svc["environment"]["BUILDER_TOKEN"].startswith("${BUILDER_TOKEN")
    assert "ports" not in svc
