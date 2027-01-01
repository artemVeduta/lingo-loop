"""The hosts that `tutor init` can set up."""

from __future__ import annotations

from lingo_loop.hosts.base import Check, HostSetup, MadeFile
from lingo_loop.hosts.claude_code.setup import ClaudeCodeSetup
from lingo_loop.hosts.codex.setup import CodexSetup
from lingo_loop.hosts.hermes.setup import HermesSetup
from lingo_loop.hosts.openclaw.setup import OpenClawSetup
from lingo_loop.hosts.orca.setup import OrcaSetup

__all__ = ["HOSTS", "Check", "HostSetup", "MadeFile"]

HOSTS: dict[str, HostSetup] = {
    host.name: host
    for host in (ClaudeCodeSetup(), CodexSetup(), HermesSetup(), OpenClawSetup(), OrcaSetup())
}
