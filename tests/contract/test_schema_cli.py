from __future__ import annotations

import json
import re
from pathlib import Path

from language_tutor.cli import main
from language_tutor.schemas import SCHEMA_REGISTRY, export_json_schemas
from tests.conftest import invoke_json

SKILLS_DIR = Path(__file__).resolve().parents[2] / "skills"


def test_schema_emits_exported_file_content(runner, tmp_path) -> None:  # type: ignore[no-untyped-def]
    export_json_schemas(tmp_path)
    expected = json.loads((tmp_path / "attempt_save.schema.json").read_text(encoding="utf-8"))
    assert invoke_json(runner, ["schema", "attempt_save"]) == expected
    assert invoke_json(runner, ["schema", "attempt_save", "--json"]) == expected


def test_schema_unknown_name_fails_with_remedy(runner) -> None:  # type: ignore[no-untyped-def]
    result = runner.invoke(main, ["schema", "nope"])
    assert result.exit_code != 0, result.output
    error = json.loads(result.output)["error"]
    assert error["code"] == "unknown_schema"
    assert "attempt_save" in error["repair_hint"]


def test_skill_schema_pointers_are_registered() -> None:
    pattern = re.compile(r"tutor schema ([a-z_]+)")
    mentioned = {
        (path, name)
        for path in SKILLS_DIR.rglob("*.md")
        for name in pattern.findall(path.read_text(encoding="utf-8"))
    }
    assert mentioned
    assert [(p, n) for p, n in mentioned if n not in SCHEMA_REGISTRY] == []


def test_skills_do_not_point_at_schema_files() -> None:
    offenders = [
        str(path)
        for path in SKILLS_DIR.rglob("*.md")
        if "schemas/" in path.read_text(encoding="utf-8")
    ]
    assert offenders == []
