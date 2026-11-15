"""Golden-file helper for characterization tests.

Characterization tests pin the *current* output of calculations that the refactor
moves around (baserate, indicators, P&L, margin, basis, plan lights, board rows).
They must stay byte-for-byte identical through refactor PRs; a change here means a
behaviour change that needs explicit product sign-off (see docs/refactor-plan).

* Floats are stored as JSON numbers. ``json`` writes ``repr(float)``, which
  round-trips exactly, so comparison is exact (no tolerance) by design.
* Regenerate deliberately with ``UPDATE_GOLDEN=1 pytest tests/characterization``
  and review the diff. A missing golden file fails the test (CI never writes).
"""

from __future__ import annotations

import dataclasses
import enum
import json
import math
import os
from datetime import date, datetime
from pathlib import Path
from typing import Any

GOLDEN_DIR = Path(__file__).parent / "golden"


def to_jsonable(obj: Any) -> Any:
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return {f.name: to_jsonable(getattr(obj, f.name)) for f in dataclasses.fields(obj)}
    if isinstance(obj, enum.Enum):
        return to_jsonable(obj.value)
    if isinstance(obj, dict):
        return {str(k): to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_jsonable(v) for v in obj]
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, float) and (math.isnan(obj) or math.isinf(obj)):
        return f"float:{obj!r}"
    if hasattr(obj, "__dict__") and not isinstance(obj, (str, int, float, bool)):
        return {k: to_jsonable(v) for k, v in vars(obj).items() if not k.startswith("_")}
    return obj


def assert_golden(name: str, value: Any) -> None:
    path = GOLDEN_DIR / f"{name}.json"
    actual = json.loads(json.dumps(to_jsonable(value), ensure_ascii=False, sort_keys=True))
    if os.environ.get("UPDATE_GOLDEN") == "1":
        path.write_text(
            json.dumps(actual, ensure_ascii=False, sort_keys=True, indent=1) + "\n",
            encoding="utf-8",
        )
        return
    assert path.exists(), f"golden file missing: {path} (run with UPDATE_GOLDEN=1 once)"
    expected = json.loads(path.read_text(encoding="utf-8"))
    assert actual == expected, f"characterization drift in {name}"
