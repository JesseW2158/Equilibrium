"""The heavy regime's plans, configs, commands and reports, byte for byte, as they were before
the tools gained a regime parameter (ADR-012 Decision 2). ``data/regime_heavy_golden.json`` holds
a SHA-256 of each output, made from the code as of commit 1a6d545 on synthetic data; the entries
of steps 3 to 5 (4c configs, distinctness, stability, pilot_select) were added from facc303."""

from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import io
import json
from functools import partial
from pathlib import Path

import test_phase4b_distinct as td
import test_phase4c_stability as ts
import test_pilot_select as tp
from test_phase4a_tune import write_run
from test_phase4b_measure import FakeLauncher, make_dir, write_cfg_dir
from test_phase6_light import SET, FakeRunner, write_batch

from equilibrium_analysis import phase4a_configs as pc
from equilibrium_analysis import phase4a_tune as pt
from equilibrium_analysis import phase4b_configs as bc
from equilibrium_analysis import phase4b_distinct as bd
from equilibrium_analysis import phase4b_measure as bm
from equilibrium_analysis import phase4c_configs as cc
from equilibrium_analysis import phase4c_load as ld
from equilibrium_analysis import phase4c_stability as st
from equilibrium_analysis import phase6_light as pl
from equilibrium_analysis import pilot_select as ps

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


def _printed(call) -> str:
    """The call's exit code and everything it prints."""
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = call()
    return f"exit {code}\n{stdout.getvalue()}{stderr.getvalue()}"


def _distinct(tmp: Path, out: dict[str, str]) -> None:
    root = tmp / "distinct"
    root.mkdir()
    bad = {(td.idx4c("join", 4, 0), td.idx4c("join", 4, 1)): 0}
    cases = {
        "4b": ([], [td.make_line(s, td.all_distinct) for s in (1_200, 1_201)]),
        "4c": (["--grid", "4c"], td.lines_4c(td.differ_except({}))),
        "4c failing": (["--grid", "4c"], td.lines_4c(td.differ_except(bad))),
        "4c refused": (["--grid", "4c"], td.lines_4c(td.differ_except({}), range(1_401, 1_500))),
    }
    for name, (grid, lines) in cases.items():
        src, report = td.write(root, lines, f"{name}.jsonl"), root / name
        printed = _printed(partial(bd.main, [*grid, "--in", str(src), "--out", str(report)]))
        written = _files(report).replace("\r\n", "\n")  # write_text's line ends are the platform's
        out[f"distinct {name}"] = _portable(printed, tmp) + written


def _populations(tmp: Path, out: dict[str, str]) -> None:
    assert cc.main(["--out", str(tmp / "cfg4c")]) == 0
    out["4c configs"] = _files(tmp / "cfg4c")


def _stability(tmp: Path, out: dict[str, str]) -> None:
    head = ld.git_head(ld.REPO)
    for name, settings, extra, build in (
        ("full", ts.REAL_LIKE, [], "gcc-release"),
        ("small", st.REAL, ts.SMALL, "any"),
    ):
        root, fake = tmp / f"stability_{name}", ts.Fake()
        runner, configs = ts.runner_file(root, build), ts.config_dir(root)
        argv = ["--runner", str(runner), "--configs", str(configs), "--out", str(root / "out")]
        argv += extra
        printed = _printed(partial(st.main, argv, settings=settings, launcher=fake))
        assert printed.startswith("exit 0" if name == "full" else "exit 1"), printed
        commands = "\n".join(sorted(json.dumps(c) for c in fake.calls))
        learn = json.dumps(fake.learn_files, sort_keys=True)
        written = _files(root / "out", "stability.*") + _files(root / "out", "*.json")
        text = "\n".join((printed, commands, learn, written))
        out[f"stability {name}"] = _portable(text.replace(head, "<head>"), tmp)


def _pilot(tmp: Path, out: dict[str, str]) -> None:
    dirty = tp.pilots()
    dirty["n2"]["counts"]["halted"] = 1
    for name, docs in (("ok", tp.pilots({"n4": -2.0})), ("refused", dirty)):
        root = tmp / f"pilot_{name}"
        root.mkdir()
        args = tp.args_for(root, docs)
        printed = _printed(partial(ps.main, args))
        target = root / "out" / ps.OUTPUT_NAME
        if target.exists():
            printed += json.dumps(_rounded(json.loads(target.read_text(encoding="utf-8"))))
        out[f"pilot_select {name}"] = _portable(printed, tmp)


def outputs(tmp: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    _tune(tmp, out)
    _light_selection(tmp, out)
    _measure(tmp, out)
    _populations(tmp, out)
    _distinct(tmp, out)
    _stability(tmp, out)
    _pilot(tmp, out)
    return {k: hashlib.sha256(v.encode("utf-8")).hexdigest() for k, v in out.items()}


def test_heavy_outputs_are_byte_identical_to_the_golden_ones(tmp_path: Path) -> None:
    assert outputs(tmp_path) == json.loads(GOLDEN.read_text(encoding="utf-8"))
