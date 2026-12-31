"""A stop signal to a real `python` process, with a fake `claude` that never ends."""

import os
import signal
import subprocess
import sys
import time
from contextlib import suppress
from pathlib import Path

import pytest

from evals.__main__ import main
from evals.ledger import Ledger
from evals.settings import EVALS, JUDGE_USD
from tests.evals.test_claude_code import fake_claude
from tests.evals.test_harness import StubProduct, labels

MAIN = "import sys; from pathlib import Path; from evals.__main__ import main; "
JUDGE_CHECK = MAIN + "sys.exit(main(['judge-check'], evals=Path(sys.argv[1])))"


def pid_in(path: Path) -> int:
    """Wait for the process number that the fake `claude` writes."""
    end = time.monotonic() + 10
    while time.monotonic() < end:
        if path.exists() and (text := path.read_text(encoding="utf-8")).endswith("\n"):
            return int(text)
        time.sleep(0.02)
    raise AssertionError("the fake claude did not start")


@pytest.mark.parametrize("sent", [signal.SIGTERM, signal.SIGHUP])
def test_stop_signal_kills_the_paid_run_and_leaves_its_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sent: signal.Signals
):
    labels(tmp_path, 1, 0)
    pid_file = tmp_path / "pid"
    fake_claude(tmp_path, monkeypatch, f"echo $$ > '{pid_file}'\nexec sleep 30")
    process = subprocess.Popen([sys.executable, "-c", JUDGE_CHECK, tmp_path], cwd=EVALS.parent)
    claude = pid_in(pid_file)
    try:
        process.send_signal(sent)
        assert process.wait(timeout=10) == 128 + sent
        with pytest.raises(ProcessLookupError):
            os.kill(claude, 0)
    finally:
        process.kill()
        process.wait()
        with suppress(ProcessLookupError):
            os.kill(claude, signal.SIGKILL)
    (line,) = Ledger(tmp_path / "ledger.jsonl").lines()
    assert (line.result, line.usd, line.note) == ("stopped", JUDGE_USD, "SystemExit")


def test_signal_that_the_caller_ignores_stays_ignored(tmp_path: Path):
    before = signal.signal(signal.SIGHUP, signal.SIG_IGN)
    try:
        assert main(["report"], evals=tmp_path, products={"old": StubProduct()}) == 0  # type: ignore[dict-item]
        assert signal.getsignal(signal.SIGHUP) == signal.SIG_IGN
    finally:
        signal.signal(signal.SIGHUP, before)
