"""Shared helpers for the repository upkeep scripts."""

import json
import subprocess
from pathlib import Path
from typing import Any, Optional

HERE = Path(__file__).parent
SURVEY = HERE / "survey.json"
OWNERS = ["MarkHazleton", "MakeBoldSolutions"]


def gh(*args: str) -> Optional[str]:
    """Run the GitHub CLI and return stdout, or None when the command fails."""
    result = subprocess.run(
        ["gh", *args], capture_output=True, text=True, encoding="utf-8"
    )
    return result.stdout if result.returncode == 0 else None


def gh_json(*args: str, default: Any = None) -> Any:
    out = gh(*args)
    return json.loads(out) if out else default


def load_survey() -> list:
    return json.loads(SURVEY.read_text(encoding="utf-8"))


def save_survey(rows: list) -> None:
    SURVEY.write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8")
