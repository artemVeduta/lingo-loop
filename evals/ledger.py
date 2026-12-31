"""The cost ledger: one JSON line for each paid result."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from evals import EvalError
from evals.settings import LIMIT_USD, RESERVE_USD

Result = Literal["green", "red", "invalid", "stopped"]
DECIDED: tuple[Result, ...] = ("green", "red")
Kind = Literal["case", "flow", "judge"]

# Part of the work, price key, number of runs and assumed price of one run.
_PARTS: tuple[tuple[str, str | None, int, float], ...] = (
    ("red baseline", "old case", 12, 0.13),
    ("judge", "judge", 40, 0.025),
    ("work on the text", "new case", 60, 0.05),
    ("work on the flows", "flow", 6, 1.00),
    ("final check, cases", "new case", 36, 0.05),
    ("final check, flows", "flow", 3, 1.00),
    ("Hermes and OpenClaw", None, 2, 0.50),
)


class LedgerLine(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: AwareDatetime
    kind: Kind
    name: str
    product: str
    text_hash: str
    case_hash: str
    models: list[str]
    host_version: str
    runs: int = Field(ge=0)
    result: Result
    usd: float = Field(ge=0, allow_inf_nan=False)
    guard: bool = False
    note: str = ""


@dataclass(frozen=True)
class EstimateRow:
    part: str
    runs: int
    price_usd: float
    usd: float


def _price_key(kind: Kind, product: str) -> str:
    return f"{product} case" if kind == "case" else kind


def _measured(lines: list[LedgerLine]) -> list[LedgerLine]:
    """Leave out each stopped line, because its cost can be a reserve and not a measured price."""
    return [line for line in lines if line.result != "stopped"]


class Ledger:
    """The append-only ledger file and the money that it leaves open."""

    def __init__(self, path: Path, limit_usd: float = LIMIT_USD) -> None:
        self._path = path
        self._limit_usd = limit_usd

    def lines(self) -> list[LedgerLine]:
        if not self._path.exists():
            return []
        lines: list[LedgerLine] = []
        for number, text in enumerate(self._path.read_text(encoding="utf-8").splitlines(), 1):
            try:
                lines.append(LedgerLine.model_validate_json(text))
            except ValueError as error:
                raise EvalError(f"{self._path.name}, line {number}: {error}") from error
        return lines

    def spent(self) -> float:
        return sum(line.usd for line in self.lines())

    def left(self) -> float:
        return self._limit_usd - self.spent()

    def append(self, line: LedgerLine) -> None:
        text = json.dumps(line.model_dump(mode="json"), sort_keys=True)
        with self._path.open("a", encoding="utf-8") as file:
            file.write(text + "\n")
            file.flush()

    def reserve(self, kind: Kind, product: str) -> float:
        """Give the money to keep open for the next run of this kind and product."""
        costs = [
            line.usd
            for line in _measured(self.lines())
            if (line.kind, line.product) == (kind, product)
        ]
        return max(RESERVE_USD[_price_key(kind, product)], 2 * max(costs, default=0.0))

    def newest(self, kind: Kind, name: str, product: str) -> LedgerLine | None:
        wanted = (kind, name, product)
        return next(
            (x for x in reversed(self.lines()) if (x.kind, x.name, x.product) == wanted), None
        )


def is_stale(line: LedgerLine, *, text_hash: str, case_hash: str) -> bool:
    return (line.text_hash, line.case_hash) != (text_hash, case_hash)


def estimate(lines: list[LedgerLine]) -> list[EstimateRow]:
    """Price each part of the work with the mean real price, else the assumed price."""
    rows: list[EstimateRow] = []
    for part, key, runs, assumed in _PARTS:
        prices = [
            line.usd / line.runs
            for line in _measured(lines)
            if line.runs > 0 and _price_key(line.kind, line.product) == key
        ]
        price = sum(prices) / len(prices) if prices else assumed
        rows.append(EstimateRow(part, runs, price, runs * price))
    return rows
