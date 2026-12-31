"""Our keys in a config file that the host and the person also write."""

from __future__ import annotations

import io
import json
from collections.abc import Mapping, MutableMapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap
from ruamel.yaml.constructor import DuplicateKeyError
from ruamel.yaml.error import YAMLError
from ruamel.yaml.scalarstring import DoubleQuotedScalarString

from lingo_loop.errors import TutorError

# A plain word of these is a truth value for a host that reads YAML 1.1.
_YAML_1_1_TRUTH = {"y", "n", "yes", "no", "on", "off"}


@dataclass(frozen=True)
class HostConfig:
    """The keys that we set in one file, where a key is a path with dots."""

    path: Path
    form: Literal["yaml", "json"]
    values: Mapping[str, object]
    """The exact value of each key."""
    members: Mapping[str, str]
    """One entry that the list of each key must have."""


def _unreadable(path: Path) -> TutorError:
    return TutorError(
        f"The file {path} cannot be read.", "Correct that file, then run `tutor init` again."
    )


def _yaml() -> YAML:
    yaml = YAML()
    yaml.preserve_quotes = True
    yaml.width = 4096
    return yaml


def _read(config: HostConfig) -> MutableMapping[str, object]:
    """Give the content of the file, which is empty for a file that is not there."""
    try:
        try:
            text = config.path.read_text(encoding="utf-8")
        except (FileNotFoundError, NotADirectoryError):
            return CommentedMap()
        if config.form == "json":
            found: object = json.loads(text)
        else:
            found = cast("object", _yaml().load(text))  # pyright: ignore[reportUnknownMemberType]
            found = CommentedMap() if found is None else found
    except (OSError, ValueError, YAMLError, DuplicateKeyError) as error:
        raise _unreadable(config.path) from error
    if not isinstance(found, MutableMapping):
        raise _unreadable(config.path)
    return cast("MutableMapping[str, object]", found)


def _group(
    config: HostConfig, data: MutableMapping[str, object], key: str
) -> tuple[MutableMapping[str, object], str]:
    """Give the mapping that holds the last part of the key, and make each group that is not there."""
    *groups, name = key.split(".")
    for part in groups:
        if data.get(part) is None:
            data[part] = CommentedMap()
        found = data[part]
        if not isinstance(found, MutableMapping):
            raise _unreadable(config.path)
        data = cast("MutableMapping[str, object]", found)
    return data, name


def _same(config: HostConfig, present: object, value: object) -> bool:
    # A quoted text is a subclass of `str`, so the exact type `str` is a plain word.
    if config.form == "yaml" and type(present) is str and present.lower() in _YAML_1_1_TRUTH:
        return False
    return isinstance(present, bool) == isinstance(value, bool) and present == value


def _entries(config: HostConfig, group: MutableMapping[str, object], name: str) -> list[object]:
    found = group.get(name)
    if found is None:
        return []
    if not isinstance(found, list):
        raise _unreadable(config.path)
    return cast("list[object]", found)


def _different(config: HostConfig, data: MutableMapping[str, object]) -> list[str]:
    """Give the different keys, and add to `data` only the empty groups that the keys need."""
    keys: list[str] = []
    for key, value in config.values.items():
        group, name = _group(config, data, key)
        if name not in group or not _same(config, group[name], value):
            keys.append(key)
    for key, member in config.members.items():
        group, name = _group(config, data, key)
        if member not in _entries(config, group, name):
            keys.append(key)
    return keys


def differences(config: HostConfig) -> list[str]:
    """Give the keys that are not as we set them."""
    return _different(config, _read(config))


def _quoted(value: object) -> object:
    """Give the value with each text in quotes, so that YAML 1.1 reads it as a text."""
    if isinstance(value, str):
        return DoubleQuotedScalarString(value)
    if isinstance(value, Mapping):
        return {k: _quoted(v) for k, v in cast("Mapping[str, object]", value).items()}
    if isinstance(value, list):
        return [_quoted(entry) for entry in cast("list[object]", value)]
    return value


def merged(config: HostConfig) -> str | None:
    """Give the present text with our keys, or nothing when there is no difference."""
    data = _read(config)
    keys = _different(config, data)
    if not keys:
        return None
    for key in keys:
        group, name = _group(config, data, key)
        if key in config.values:
            group[name] = _quoted(config.values[key])
        else:
            entries = _entries(config, group, name)
            entries.append(_quoted(config.members[key]))
            group[name] = entries
    if config.form == "json":
        return json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    stream = io.StringIO()
    _yaml().dump(data, stream)  # pyright: ignore[reportUnknownMemberType]
    return stream.getvalue()
