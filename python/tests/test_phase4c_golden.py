"""The analysis reads files written by the C++ runner's own writers (ADR-011 s8).

``data/phase4c_golden`` was made by ``tests/apps/phase4c_golden_gen.cpp`` (its header gives the
command), linked against the gcc-release runner libraries built at 7a4a20f (``core/``, ``io/`` and
``apps/`` are the same at d0446a0): a learning run of 3
episodes, an evaluate run of one seed and frozen and joint deviations runs of one seed, on
``configs/phase4c/N2.json`` cut to 40 steps, on plumbing seed 1,600 (learning 1,600-1,602). It
is the C++ tests' way (``learnRun`` and ``runMode`` with an injected seed manifest and a stand-in
thresholds file): ``runner --mode learn`` writes a final.json only from seed 60,000, and
evaluate and deviations outside ``--plumbing`` need the thresholds file and the reserved block.
The git commit in the files is a placeholder.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from equilibrium_analysis import phase4c_load as ld

GOLDEN = Path(__file__).parent / "data" / "phase4c_golden"
SEATS = [4, 5]
SETTINGS = ld.Settings(steps=40, window=(11, 40))


def test_the_runners_files_load_and_tie():
    final = json.loads((GOLDEN / "learn" / "final.json").read_text(encoding="utf-8"))
    hashes = final["config_hash"], final["learn_hash"]
    run = ld.load_learning(GOLDEN / "learn", "n2", *hashes, 3)
    assert run.problems == [] and run.seats == SEATS and run.estimator == "pnl_fund"
    assert run.profiles.shape == (3, 2) and run.u.shape == (3, 2, 12)
    assert np.allclose(run.mixes.sum(axis=1), 1.0)

    fnv = ld.fnv1a64((GOLDEN / "golden-thresholds.txt").read_bytes())
    thresholds = ld.Thresholds("golden", "", fnv)

    def meta_of(name: str, mode: str, input_hash: str):
        return ld.frozen_meta(GOLDEN / name, mode, run, input_hash, *hashes, thresholds)

    evaluate = ld.load_evaluate(
        GOLDEN / "evaluate", run, meta_of("evaluate", "evaluate", run.final_hash), SETTINGS,
        clean=True,
    )  # fmt: skip
    assert evaluate.complete and evaluate.damaged == {}
    assert {k: v for k, v in evaluate.checks.items() if any(v.values())} == {}
    stats = evaluate.stats[1_600]
    assert stats.dealer_steps == 2 * 30  # two dealers, steps 11-40
    assert stats.spread[1] > 0 and stats.m0[1] > 0 and len(stats.pnl_fund) == 2

    runs = {}
    for source, input_hash in (("frozen", run.final_hash), ("joint", run.episodes_hash)):
        meta = meta_of(source, "deviations", input_hash)
        runs[source] = ld.load_deviations(GOLDEN / source, source, run, meta)
        assert runs[source].problems == {} and runs[source].seeds == [1_600]
        assert runs[source].u["edge"].shape == (1, 2, 12)

    # exact, not within a tolerance: both files print the same doubles of the same engine run
    assert ld.tie_problems(evaluate, runs["frozen"]) == {1_600: []}
