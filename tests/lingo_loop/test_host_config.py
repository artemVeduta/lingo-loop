from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

import pytest
from ruamel.yaml import YAML

from lingo_loop.errors import TutorError
from lingo_loop.host_config import HostConfig, differences, merged

Form = Literal["yaml", "json"]
FORMS: tuple[Form, ...] = ("yaml", "json")
VALUES: dict[str, object] = {"plugins.lingo.enabled": True, "approvals.mode": "off"}
MEMBERS = {"plugins.allow": "lingo-loop"}
KEYS = [*VALUES, *MEMBERS]


def _config(path: Path, form: Form = "yaml") -> HostConfig:
    return HostConfig(path, form, VALUES, MEMBERS)


def _written(config: HostConfig) -> str:
    text = merged(config)
    assert text is not None
    config.path.write_text(text, encoding="utf-8")
    return text


@pytest.mark.parametrize("form", FORMS)
def test_only_our_keys_change(tmp_path: Path, form: Form) -> None:
    mine = {"my_key": 1, "plugins": {"allow": ["mine"]}, "approvals": {"mode": "ask"}}
    text = (
        json.dumps(mine)
        if form == "json"
        else "# my comment\nmy_key: 1\nplugins:\n  allow:\n  - mine\napprovals:\n  mode: ask\n"
    )
    config = _config(tmp_path / "config", form)
    config.path.write_text(text, encoding="utf-8")
    assert differences(config) == KEYS

    new = _written(config)

    assert differences(config) == [] and merged(config) is None
    found = YAML(typ="safe", pure=True).load(new)
    assert found["my_key"] == 1
    assert found["plugins"]["allow"] == ["mine", "lingo-loop"]
    assert ("# my comment" in new) is (form == "yaml")


@pytest.mark.parametrize("form", FORMS)
def test_a_file_that_is_not_there(tmp_path: Path, form: Form) -> None:
    config = _config(tmp_path / "deep" / "config", form)
    assert differences(config) == KEYS
    config.path.parent.mkdir()
    _written(config)
    assert differences(config) == []


@pytest.mark.parametrize(
    "form, text",
    [
        ("yaml", "plugins: 3\n"),
        ("json", '{"plugins": 3}'),
        ("yaml", "plugins:\n  allow: mine\n"),
    ],
)
def test_a_group_that_is_no_mapping(tmp_path: Path, form: Form, text: str) -> None:
    config = _config(tmp_path / "config", form)
    config.path.write_text(text, encoding="utf-8")
    for read in (differences, merged):
        with pytest.raises(TutorError):
            read(config)


@pytest.mark.parametrize(
    "form, text",
    [
        ("yaml", "a: ["),
        ("yaml", "a: 1\na: 2\n"),
        ("yaml", "- a\n"),
        ("json", '{"a": 1} // mine'),
        ("json", "[]"),
    ],
)
def test_a_damaged_config(tmp_path: Path, form: Form, text: str) -> None:
    config = _config(tmp_path / "config", form)
    config.path.write_text(text, encoding="utf-8")
    for read in (differences, merged):
        with pytest.raises(TutorError) as found:
            read(config)
        assert found.value.summary == f"The file {config.path} cannot be read."
        assert found.value.action == "Correct that file, then run `tutor init` again."


def test_a_text_that_yaml_reads_as_false(tmp_path: Path) -> None:
    config = _config(tmp_path / "config")
    assert 'mode: "off"' in _written(config)
    config.path.write_text(
        config.path.read_text(encoding="utf-8").replace('"off"', "off"), encoding="utf-8"
    )
    assert differences(config) == ["approvals.mode"]
    assert 'mode: "off"' in _written(config)


def test_a_number_is_no_truth_value(tmp_path: Path) -> None:
    config = HostConfig(tmp_path / "config", "json", {"enabled": True}, {})
    config.path.write_text('{"enabled": 1}', encoding="utf-8")
    assert differences(config) == ["enabled"]
