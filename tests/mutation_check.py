"""Mutation check: break the simulator on purpose and make sure the tests notice.

A test suite that still passes when the code under test is broken is not testing anything.
Each mutant below removes one safety rule; the suite run against it must FAIL.

    python tests/mutation_check.py
"""
import sys
from contextlib import contextmanager
from pathlib import Path

import robot

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from plcsim import concentrator, network  # noqa: E402

ORIGINAL_ACCEPT = concentrator.DataConcentrator.accept
ORIGINAL_ROUTES = network.PlcNetwork.refresh_routes


def accept_without_crc(self, reading):
    history = self.store.setdefault(reading.meter_id, [])
    history.append(reading)                       # no CRC, no duplicate or decrease check
    return True


def routes_without_hop_limit(self):
    saved = self.max_hops
    self.max_hops = 99
    ORIGINAL_ROUTES(self)
    self.max_hops = saved


def report_drops_unreachable(self):
    result = ORIGINAL_RUN(self)
    result.requested -= len(result.unreachable)   # unreachable meters vanish from the report
    result.unreachable = []
    return result


ORIGINAL_RUN = concentrator.DataConcentrator.run_campaign

MUTANTS = {
    "no CRC / duplicate / decrease check": (concentrator.DataConcentrator, "accept", accept_without_crc),
    "hop limit ignored": (network.PlcNetwork, "refresh_routes", routes_without_hop_limit),
    "unreachable meters hidden": (concentrator.DataConcentrator, "run_campaign", report_drops_unreachable),
}


@contextmanager
def mutant(cls, name, replacement):
    original = getattr(cls, name)
    setattr(cls, name, replacement)
    try:
        yield
    finally:
        setattr(cls, name, original)


def main():
    survived = []
    for label, (cls, name, fn) in MUTANTS.items():
        with mutant(cls, name, fn):
            rc = robot.run(str(ROOT / "tests" / "acceptance"), pythonpath=[str(ROOT)],
                           outputdir=str(ROOT / "results" / "mutants"), output=None, log=None,
                           report=None, console="none")
        status = "KILLED (tests failed, good)" if rc else "SURVIVED (tests missed it!)"
        print(f"{label:<40} {status}  [{rc} failing test(s)]")
        if not rc:
            survived.append(label)
    sys.exit(1 if survived else 0)


if __name__ == "__main__":
    main()
