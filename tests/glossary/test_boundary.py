"""Contract ``glossary-independent`` lists every stats module except ``language``."""

from __future__ import annotations

import configparser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_glossary_contract_forbids_all_stats_modules_but_language() -> None:
    cfg = configparser.ConfigParser()
    cfg.read(ROOT / ".importlinter", encoding="utf-8")
    section = cfg["importlinter:contract:glossary-independent"]
    forbidden = set(section["forbidden_modules"].split())
    stats = {
        f"src.stats.{p.stem}"
        for p in (ROOT / "src" / "stats").glob("*.py")
        if p.stem not in {"__init__", "language"}
    }
    assert stats <= forbidden, sorted(stats - forbidden)
    assert "src.stats.language" not in forbidden
    assert "src.platform.bootstrap" in forbidden
    assert section["allow_indirect_imports"] == "False"
    assert "ignore_imports" not in section
