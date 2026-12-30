from __future__ import annotations

from pathlib import Path

from language_tutor.adapters.base import (
    is_supported_host,
    supported_host_targets,
)
from language_tutor.schemas import (
    APPROVED_HOST_SOURCES,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
EXPECTED_HOSTS = ("hermes", "openclaw", "claude", "codex")


# --- supported scope -------------------------------------------------


def test_only_four_hosts_supported() -> None:
    targets = supported_host_targets()
    assert {h.value for h in targets} == set(EXPECTED_HOSTS)


def test_antigravity_is_not_supported() -> None:
    assert is_supported_host("antigravity") is False
    for host in EXPECTED_HOSTS:
        assert is_supported_host(host) is True


def test_each_target_cites_one_approved_source() -> None:
    for host_id, target in supported_host_targets().items():
        assert target.official_source_url == APPROVED_HOST_SOURCES[host_id.value]


# --- no Antigravity artifacts ---------------------------------------


def _scan_dirs() -> list[Path]:
    dirs = [
        REPO_ROOT / "src",
        REPO_ROOT / "schemas",
    ]
    for extra in ("openclaw-plugin", "hermes-profile", "skills"):
        dirs.append(REPO_ROOT / extra)
    return [d for d in dirs if d.exists()]


def test_no_antigravity_artifacts() -> None:
    offenders: list[str] = []
    for base in _scan_dirs():
        for path in base.rglob("*"):
            if "__pycache__" in path.parts:
                continue
            if "antigravity" in path.name.lower():
                offenders.append(str(path.relative_to(REPO_ROOT)))
            text_suffixes = {".md", ".py", ".json", ".yaml", ".yml", ".ts"}
            if path.is_file() and path.suffix in text_suffixes:
                text = path.read_text(encoding="utf-8").lower()
                # An explicit exclusion note is allowed; an implementation artifact is not.
                mentions = "antigravity" in text
                exclusion_markers = (
                    "exclud",
                    "out of scope",
                    "out-of-scope",
                    "reject",
                    "forbidden",
                    "absent",
                    "no antigravity",
                    "not a valid",
                )
                excluded = any(marker in text for marker in exclusion_markers)
                if mentions and not excluded:
                    offenders.append(f"{path.relative_to(REPO_ROOT)} (mentions antigravity)")
    assert offenders == [], f"Antigravity artifacts found: {offenders}"
