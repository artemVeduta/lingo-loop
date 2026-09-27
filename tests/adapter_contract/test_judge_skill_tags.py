from __future__ import annotations

import re
from pathlib import Path

from language_tutor.schemas import ErrorTag

JUDGE_SKILL = Path(__file__).resolve().parents[2] / "skills/tutor-judge/SKILL.md"


def test_judge_skill_tag_table_matches_error_tag_enum() -> None:
    text = JUDGE_SKILL.read_text(encoding="utf-8")
    table_tags = set(re.findall(r"^\| `([a-z_]+)` \|", text, flags=re.MULTILINE))
    assert table_tags == {tag.value for tag in ErrorTag}
