import os
import subprocess
import sys

from sqlalchemy.engine import make_url

from shared.infrastructure.settings import get_settings


def _alembic(database_url: str, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "alembic", *arguments],
        env={**os.environ, "DATABASE_URL": database_url},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def _url_with_encoded_password() -> str:
    url = get_settings().test_database_url
    password = make_url(url).password
    assert password
    encoded = "".join(f"%{byte:02X}" for byte in password.encode())
    return url.replace(f":{password}@", f":{encoded}@")


def test_online_mode_connects_with_a_percent_encoded_password() -> None:
    result = _alembic(_url_with_encoded_password(), "current")

    assert result.returncode == 0, result.stderr
    assert "(head)" in result.stdout


def test_offline_mode_accepts_a_percent_encoded_password_without_printing_it() -> None:
    result = _alembic(
        "postgresql+asyncpg://user:leaked%40password@db:5432/catalog", "upgrade", "head", "--sql"
    )

    assert "leaked" not in result.stdout + result.stderr
    assert result.returncode == 0
    assert "CREATE TABLE products" in result.stdout
