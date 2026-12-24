"""The heavy regime's plans, configs, commands and reports, byte for byte, as they were before
the tools gained a regime parameter (ADR-012 Decision 2). ``data/regime_heavy_golden.json`` holds
a SHA-256 of each output, made from the code as of commit 1a6d545 on synthetic data."""

from __future__ import annotations

import dataclasses
import hashlib
import json
from pathlib import Path

from test_phase4a_tune import write_run
from test_phase4b_measure import FakeLauncher, make_dir, write_cfg_dir
from test_phase6_light import SET, FakeRunner, write_batch

from equilibrium_analysis import phase4a_configs as pc
from equilibrium_analysis import phase4a_tune as pt
from equilibrium_analysis import phase4b_configs as bc
from equilibrium_analysis import phase4b_measure as bm
from equilibrium_analysis import phase6_light as pl

REPO = Path(__file__).resolve().parents[2]
GOLDEN = Path(__file__).parent / "data" / "regime_heavy_golden.json"
PARAMS = {"beta_ticks": 0.37, "gamma": 0.0125, "sigma_prior_ticks": 1.9, "a_prior_ticks": 0.21}


def _rounded(value):
    """Floats to 12 significant digits, so that a last-bit difference in a log between platforms
    does not count."""
    if isinstance(value, dict):
        return {k: _rounded(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_rounded(v) for v in value]
    return float(f"{value:.12g}") if isinstance(value, float) else value


def _files(root: Path, pattern: str = "*") -> str:
    return "".join(
        f"{p.relative_to(root).as_posix()}\n{p.read_bytes().decode('utf-8')}"
        for p in sorted(root.rglob(pattern))
        if p.is_file()
    )


def _portable(text: str, tmp: Path) -> str:
    for path, name in ((tmp, "<tmp>"), (REPO, "<repo>")):
        for form in (json.dumps(str(path))[1:-1], str(path)):
            text = text.replace(form, name)
    return text.replace("\\\\", "/").replace("\\", "/")


def _tune(tmp: Path, out: dict[str, str]) -> None:
    pt.plan_matrix(tmp / "plan" / "matrix", pt.GRID)
    pt.plan_matrix(tmp / "plan" / "extension", pt.EXTENDED_GRID)
    pt.plan_n1(tmp / "plan" / "n1", pt.GRID)
    out["4a configs"] = _files(tmp / "plan", "*.json")

    root = tmp / "cells"
    for a in pt.EXTENDED_GRID:
        for b in pt.EXTENDED_GRID:
            write_run(
                root / pt.matrix_name(a, b),
                [701, 702],
                maker_edge=((7 * a + 3 * b) % 11) / 4,
                config=pc.matrix_cell(a, b),
            )
    for w in pt.GRID:
        write_run(root / pt.n1_name(w), [701, 702], maker_edge=(w % 5) / 2, config=pc.N1(w))
    for kind in ("matrix", "extension", "n1"):
        report = tmp / f"tune_{kind}"
        assert pt.main(["analyze", kind, "--dir", str(root), "--report", str(report)]) == 0
        for ext in (".json", ".md"):
            out[f"4a {kind}{ext}"] = Path(str(report) + ext).read_text(encoding="utf-8")


def _light_selection(tmp: Path, out: dict[str, str]) -> None:
    exe = tmp / "runner.exe"
    exe.write_text("", encoding="utf-8")
    for number, arms in ((1, ("T", "L1", "L2", "L3", "L4")), (2, ("T", "L5"))):
        settings = dataclasses.replace(SET, round=number)
        batch = write_batch(tmp / f"round_{number}", arms=arms)
        report = pl.analyze(batch, settings=settings)
        out[f"light round {number}.md"] = pl.report_markdown(report)
        out[f"light round {number}.json"] = json.dumps(_rounded(json.loads(pl.report_json(report))))

        fake, run_dir = FakeRunner(), tmp / f"run_{number}"
        args = ["run", "--runner", str(exe), "--out", str(run_dir), "--round", str(number)]
        assert pl.main([*args, "--processes", "1"], launcher=fake) == 0
        commands = json.dumps(fake.runs)
        out[f"light run {number}"] = _portable(
            commands + (run_dir / "run.json").read_text(encoding="utf-8"), tmp
        )


def _measure(tmp: Path, out: dict[str, str]) -> None:
    base, analysed = make_dir(tmp / "measure"), tmp / "analysed"
    assert bm.main(["analyze", "--dir", str(base), "--out", str(analysed)]) == 0
    out["4b params"] = (analysed / "params.json").read_text(encoding="utf-8")
    out["4b report"] = (analysed / "report.md").read_text(encoding="utf-8")

    launcher, run_dir = FakeLauncher(), tmp / "measured"
    bm.run_measurement(
        runner=["runner"],
        tools=["dealer_tools"],
        config_dir=write_cfg_dir(tmp),
        out=run_dir,
        processes=2,
        launcher=launcher,
    )
    commands = sorted(json.dumps(c) for c in launcher.calls)
    out["4b run"] = _portable("\n".join(commands), tmp) + _files(run_dir)

    params = tmp / "params.json"
    params.write_text(json.dumps(PARAMS), encoding="utf-8")
    assert bc.main(["--out", str(tmp / "cfg4b"), "--params", str(params)]) == 0
    out["4b configs"] = _files(tmp / "cfg4b")


def outputs(tmp: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    _tune(tmp, out)
    _light_selection(tmp, out)
    _measure(tmp, out)
    return {k: hashlib.sha256(v.encode("utf-8")).hexdigest() for k, v in out.items()}


def test_heavy_outputs_are_byte_identical_to_the_golden_ones(tmp_path: Path) -> None:
    assert outputs(tmp_path) == json.loads(GOLDEN.read_text(encoding="utf-8"))
