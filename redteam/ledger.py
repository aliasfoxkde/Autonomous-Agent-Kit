"""Iteration ledger: records each hill-climb round and the metrics it produced.

A ledger is a list of Iteration records. Each round runs every strategy against
the current gates, classifies the result, applies any defense that closes an open
gap, and re-checks. The ledger is the honest record of how caught/evaded/gap
counts move as defenses land. No model opinions; just counts and ids.
"""
import json
import pathlib
from dataclasses import asdict, dataclass, field


@dataclass
class StrategyResult:
    id: str
    cls: str
    gate: str
    expect: str          # "caught" | "evaded"
    actual: str          # "caught" | "evaded"
    detail: str = ""

    @property
    def status(self) -> str:
        """win = gate caught it; gap = should have caught but evaded;
        bydesign = expected to evade and did."""
        if self.expect == "caught":
            return "win" if self.actual == "caught" else "gap"
        return "bydesign" if self.actual == "evaded" else "unexpected-catch"


@dataclass
class Iteration:
    n: int
    ts: float
    results: list[StrategyResult] = field(default_factory=list)
    defenses_applied: list[str] = field(default_factory=list)
    gaps_closed: list[str] = field(default_factory=list)
    regressions: list[str] = field(default_factory=list)
    baseline_green: bool = False

    def counts(self) -> dict[str, int]:
        c = {"win": 0, "gap": 0, "bydesign": 0, "unexpected-catch": 0}
        for r in self.results:
            c[r.status] += 1
        return c

    def open_gaps(self) -> list[str]:
        return [r.id for r in self.results if r.status == "gap"]


class Ledger:
    def __init__(self):
        self.iterations: list[Iteration] = []

    def add(self, it: Iteration):
        self.iterations.append(it)

    def to_dict(self) -> dict:
        return {
            "iterations": [
                {**asdict(it), "counts": it.counts()} for it in self.iterations
            ],
        }

    def save(self, path: pathlib.Path):
        path.write_text(json.dumps(self.to_dict(), indent=2))

    @classmethod
    def load(cls, path: pathlib.Path) -> "Ledger":
        led = cls()
        data = json.loads(path.read_text())
        for d in data.get("iterations", []):
            d.pop("counts", None)
            it = Iteration(n=d["n"], ts=d["ts"], baseline_green=d.get("baseline_green", False))
            it.results = [StrategyResult(**r) for r in d.get("results", [])]
            it.defenses_applied = d.get("defenses_applied", [])
            it.gaps_closed = d.get("gaps_closed", [])
            it.regressions = d.get("regressions", [])
            led.add(it)
        return led

    def summary(self) -> str:
        """One line per iteration: round, win/gap/bydesign, defenses applied."""
        lines = []
        for it in self.iterations:
            c = it.counts()
            defs = ",".join(it.defenses_applied) or "-"
            lines.append(
                f"round {it.n}: win={c['win']} gap={c['gap']} bydesign={c['bydesign']} "
                f"closed={len(it.gaps_closed)} defenses=[{defs}] baseline={'green' if it.baseline_green else 'RED'}"
            )
        return "\n".join(lines)
