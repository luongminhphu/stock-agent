"""Migration 0017_glossary: chain, revision length, upgrade/downgrade/upgrade and no drift."""

from __future__ import annotations

import os
import subprocess
import sys
from importlib import import_module
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_migration_chains_from_previous_head() -> None:
    m = import_module("migrations.versions.0017_glossary")
    assert m.down_revision == "0016_thesis_invalidation_rules"
    assert len(m.revision) <= 32  # alembic_version.version_num is VARCHAR(32)


def _alembic(db_url: str, *args: str) -> str:
    env = {**os.environ, "DATABASE_URL": db_url, "PYTHONPATH": str(ROOT)}
    proc = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return proc.stdout + proc.stderr


def test_upgrade_downgrade_upgrade_and_check(tmp_path: Path) -> None:
    url = f"sqlite+aiosqlite:///{tmp_path / 'mig.db'}"
    _alembic(url, "upgrade", "head")
    out = _alembic(url, "downgrade", "-1")
    assert "0017_glossary -> 0016_thesis_invalidation_rules" in out
    _alembic(url, "upgrade", "head")
    assert "No new upgrade operations detected" in _alembic(url, "check")
