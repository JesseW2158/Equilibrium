"""Tests for equilibrium_analysis.phase4b_measure (ADR-010 s4, s6, s8). Synthetic data only."""

from __future__ import annotations

import builtins
import json
import math
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pytest
from test_phase4a_tune import THRESHOLDS_ONLY, threshold_changes

from equilibrium_analysis import phase4b_configs as pc
from equilibrium_analysis import phase4b_measure as bm
from equilibrium_analysis import seeds as seedrange
from equilibrium_analysis.phase4a_configs import TC as tc

SEEDS = list(range(1_000, 1_200))


def line(
    seed: int,
    *,
    x: np.ndarray | None = None,
    y: np.ndarray | None = None,
    steps: int = 10_000,
    sigma_n: int = 9_999,
    sigma_sum_sq: float = 9_999 * 4.0,
    a_value_shares: float = 50.0,
    a_shares: float = 100.0,
    burnin_value_shares: float = 30.0,
    burnin_shares: float = 90.0,
    flags: tuple[bool, bool, bool] = (True, True, True),
    config_hash: str = "abc",
) -> dict:
    if x is None:
        x = np.array([0.0, 1.0, 2.0, 3.0])
    if y is None:
        y = 2.0 * x
    return {
        "seed": seed,
        "config_hash": config_hash,
        "steps": steps,
        "h": 10,
        "w": 10,
        "burn_in_from": 501,
        "volume_memory": 1000.0,
        "ols": {
            "n": len(x),
            "sx": float(x.sum()),
            "sy": float(y.sum()),
            "sxx": float((x * x).sum()),
            "sxy": float((x * y).sum()),
            "syy": float((y * y).sum()),
        },
        "sigma": {"n": sigma_n, "sum_sq": sigma_sum_sq},
        "a": {
            "obs_count": 10,
            "sum_value_shares": a_value_shares,
            "sum_shares": a_shares,
            "burnin_sum_value_shares": burnin_value_shares,
            "burnin_sum_shares": burnin_shares,
        },
        "a_dealer_timing": {
            "obs_count": 10,
            "sum_value_shares": 0.0,
            "sum_shares": 1.0,
            "burnin_sum_value_shares": 0.0,
            "burnin_sum_shares": 1.0,
        },
        "ofi_consistent": flags[0],
        "volatility_consistent": flags[1],
        "adverse_selection_consistent": flags[2],
    }


def write_jsonl(path: Path, lines: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")


# ---------------------------------------------------------------- pooling


def test_beta_is_pooled_ols_slope_from_sufficient_statistics() -> None:
    rng = np.random.default_rng(3)
    lines, xs, ys = [], [], []
    for s in range(5):
        x = rng.normal(size=50)
        y = 0.7 * x + rng.normal(scale=0.3, size=50)
        xs.append(x)
        ys.append(y)
        lines.append(line(s, x=x, y=y))
    got = bm.pooled_beta(lines)
    want = np.polyfit(np.concatenate(xs), np.concatenate(ys), 1)[0]
    assert got == pytest.approx(want, rel=1e-10)


def test_beta_is_pooled_not_the_mean_of_per_seed_slopes() -> None:
    a = line(1, x=np.array([0.0, 1.0]), y=np.array([0.0, 1.0]))
    b = line(2, x=np.array([10.0, 20.0, 30.0]), y=np.array([0.0, 0.0, 30.0]))
    xs = np.array([0.0, 1.0, 10.0, 20.0, 30.0])
    ys = np.array([0.0, 1.0, 0.0, 0.0, 30.0])
    assert bm.pooled_beta([a, b]) == pytest.approx(np.polyfit(xs, ys, 1)[0])


def test_beta_degenerate_x_refused() -> None:
    with pytest.raises(bm.MeasureError):
        bm.pooled_beta([line(1, x=np.ones(4), y=np.arange(4.0))])


def test_sigma_prior_is_rms() -> None:
    lines = [line(1, sigma_n=100, sigma_sum_sq=400.0), line(2, sigma_n=300, sigma_sum_sq=300.0)]
    assert bm.sigma_prior(lines) == pytest.approx(math.sqrt(700.0 / 400.0))


def test_a_prior_is_volume_weighted_over_all_steps() -> None:
    lines = [
        line(1, a_value_shares=10.0, a_shares=20.0, burnin_value_shares=99.0, burnin_shares=1.0),
        line(2, a_value_shares=70.0, a_shares=60.0, burnin_value_shares=99.0, burnin_shares=1.0),
    ]
    assert bm.a_prior(lines) == pytest.approx(80.0 / 80.0)


def test_gamma_and_memory() -> None:
    assert bm.gamma_from(2.0, 10) == pytest.approx(1.0 / (4.0 * 10))
    lines = [line(1, steps=1_010, a_shares=1_000.0), line(2, steps=1_010, a_shares=3_000.0)]
    # 4,000 shares over 2 x 1,000 steps (t + h <= T) = 2 per step; N = 1,000 -> 500 steps
    assert bm.ewma_memory_steps(lines) == pytest.approx(500.0)


def test_a_null_sd_across_seeds_only() -> None:
    lines = [
        line(i, burnin_value_shares=v, burnin_shares=100.0)
        for i, v in enumerate([10.0, 20.0, 30.0, 40.0])
    ]
    stats = [bm.a_null_statistic(x) for x in lines]
    assert stats == pytest.approx([0.1, 0.2, 0.3, 0.4])
    assert bm.a_null_sd(lines) == pytest.approx(float(np.std([0.1, 0.2, 0.3, 0.4], ddof=1)))


def test_a_null_needs_two_seeds_and_volume() -> None:
    with pytest.raises(bm.MeasureError):
        bm.a_null_sd([line(1)])
    with pytest.raises(bm.MeasureError):
        bm.a_null_statistic(line(1, burnin_shares=0.0))


def test_flags() -> None:
    ok = bm.consistency_flags([line(1), line(2)])
    assert ok == {"ofi": True, "volatility": True, "adverse_selection": True}
    bad = bm.consistency_flags([line(1), line(2, flags=(True, False, True))])
    assert bad["volatility"] is False and bad["ofi"] is True


# ---------------------------------------------------------------- analyze


def make_dir(tmp_path: Path, *, off_seeds: list[int] | None = None) -> Path:
    rng = np.random.default_rng(9)
    base = tmp_path / "meas"
    on = []
    for s in SEEDS:
        x = rng.normal(size=40)
        y = 0.5 * x + rng.normal(scale=0.1, size=40)
        on.append(line(s, x=x, y=y, config_hash=bm.ARM_HASHES["B10"]))
    off = [
        line(
            s,
            burnin_value_shares=float(rng.normal(30, 5)),
            burnin_shares=100.0,
            config_hash=bm.ARM_HASHES["B10-off"],
        )
        for s in (off_seeds or SEEDS)
    ]
    write_jsonl(base / "B10" / "measure.jsonl", on)
    write_jsonl(base / "B10-off" / "measure.jsonl", off)
    return base


def test_analyze_writes_params_and_report(tmp_path: Path) -> None:
    base = make_dir(tmp_path)
    out = tmp_path / "out"
    assert bm.main(["analyze", "--dir", str(base), "--out", str(out)]) == 0
    params = json.loads((out / "params.json").read_text(encoding="utf-8"))
    assert set(params) == {"beta_ticks", "gamma", "sigma_prior_ticks", "a_prior_ticks"}
    assert params["beta_ticks"] == pytest.approx(0.5, abs=0.05)
    assert params["sigma_prior_ticks"] == pytest.approx(2.0)
    assert params["a_prior_ticks"] == pytest.approx(0.5)
    assert params["gamma"] == pytest.approx(1.0 / (4.0 * 10))
    md = (out / "report.md").read_text(encoding="utf-8")
    for needle in ("beta", "sigma_prior", "a_prior", "gamma", "EWMA memory", "A-NULL", "sd"):
        assert needle in md


def test_report_never_prints_the_a_null_mean(tmp_path: Path) -> None:
    base = make_dir(tmp_path)
    off = bm.read_measure(base / "B10-off" / "measure.jsonl")
    mean = float(np.mean([bm.a_null_statistic(x) for x in off]))
    out = tmp_path / "out"
    bm.main(["analyze", "--dir", str(base), "--out", str(out)])
    text = (out / "report.md").read_text(encoding="utf-8") + (out / "params.json").read_text(
        encoding="utf-8"
    )
    assert f"{mean:.4f}"[:6] not in text
    result = bm.analyze(base)
    assert not hasattr(result, "a_null_mean")
    assert "a_null_mean" not in json.dumps(result.to_dict())


def test_analyze_never_opens_pnl_files(tmp_path: Path, monkeypatch) -> None:
    base = make_dir(tmp_path)
    for arm in ("B10", "B10-off"):
        for name in ("summary.csv", "agents.csv"):
            (base / arm / name).write_text("seed,final_pnl_fund\n1,1\n", encoding="utf-8")
        (base / arm / "part_0" / "seed_1000").mkdir(parents=True)
        (base / arm / "part_0" / "summary.csv").write_text("x\n", encoding="utf-8")
    opened: list[str] = []
    real_open = builtins.open
    real_path_open = Path.open

    def spy_open(file, *a, **k):  # noqa: ANN001
        opened.append(str(file))
        return real_open(file, *a, **k)

    def spy_path_open(self, *a, **k):  # noqa: ANN001
        opened.append(str(self))
        return real_path_open(self, *a, **k)

    monkeypatch.setattr(builtins, "open", spy_open)
    monkeypatch.setattr(Path, "open", spy_path_open)
    bm.analyze(base)
    forbidden = [p for p in opened if "summary.csv" in p or "agents.csv" in p]
    assert forbidden == []
    assert any(p.endswith("measure.jsonl") for p in opened)


def test_analyze_refuses_wrong_seed_set(tmp_path: Path) -> None:
    base = make_dir(tmp_path, off_seeds=list(range(1_000, 1_199)))
    with pytest.raises(seedrange.SeedRangeError):
        bm.analyze(base)
    base2 = make_dir(tmp_path / "b", off_seeds=list(range(1_001, 1_201)))
    with pytest.raises(seedrange.SeedRangeError):
        bm.analyze(base2)


def test_analyze_refuses_inconsistent_estimator_flags_in_report_not_silently(
    tmp_path: Path,
) -> None:
    base = make_dir(tmp_path)
    on = bm.read_measure(base / "B10" / "measure.jsonl")
    on[3]["volatility_consistent"] = False
    write_jsonl(base / "B10" / "measure.jsonl", on)
    out = tmp_path / "o"
    assert bm.main(["analyze", "--dir", str(base), "--out", str(out)]) == 0
    md = (out / "report.md").read_text(encoding="utf-8")
    assert "volatility" in md and "FAIL" in md


# ---------------------------------------------------------------- guards and run


def test_run_seed_guard_exactly_1000_1199() -> None:
    bm.check_run_seeds(SEEDS)
    for bad in (SEEDS[:-1], [*SEEDS, 1_200], list(range(1_001, 1_201)), [1], [50_000]):
        with pytest.raises(seedrange.SeedRangeError):
            bm.check_run_seeds(bad)


def test_run_refuses_configs_with_a_dealer(tmp_path: Path) -> None:
    cfg = {"seats": [{"type": "fixed_spread_maker"}, {"type": "competitive_dealer"}]}
    p = tmp_path / "d.json"
    p.write_text(json.dumps(cfg), encoding="utf-8")
    with pytest.raises(bm.MeasureError, match="dealer"):
        bm.check_run_config(p)
    ok = tmp_path / "ok.json"
    ok.write_text(json.dumps({"seats": [{"type": "fixed_spread_maker"}]}), encoding="utf-8")
    bm.check_run_config(ok)


class FakeLauncher:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def __call__(self, cmd: list[str]) -> tuple[int, str, str]:
        self.calls.append(list(cmd))
        if "measure" in cmd:
            seed = int(cmd[cmd.index("--seed") + 1])
            return 0, json.dumps(line(seed)) + "\n", ""
        return 0, "", ""


def write_cfg_dir(tmp_path: Path) -> Path:
    d = tmp_path / "cfgs"
    d.mkdir()
    for name, cfg in (("B10", pc.b10()), ("B10-off", pc.b10_off())):
        (d / f"{name}.json").write_text(json.dumps(cfg), encoding="utf-8")
    return d


def test_run_measurement_commands_and_output(tmp_path: Path) -> None:
    cfgs = write_cfg_dir(tmp_path)
    launcher = FakeLauncher()
    out = tmp_path / "o"
    bm.run_measurement(
        runner=["runner"],
        tools=["dealer_tools"],
        config_dir=cfgs,
        out=out,
        processes=4,
        launcher=launcher,
    )
    runner_calls = [c for c in launcher.calls if "--config" in c]
    measure_calls = [c for c in launcher.calls if "measure" in c]
    assert len(measure_calls) == 2 * 200
    # four parts per arm, covering 1000..1199 exactly once with full logs at 10,000 steps
    covered: list[int] = []
    for call in runner_calls:
        assert call[call.index("--log") + 1] == "full"
        assert call[call.index("--steps") + 1] == "10000"
        a, b = call[call.index("--seeds") + 1].split("..")
        covered.extend(range(int(a), int(b) + 1))
    assert len(runner_calls) == 8
    assert sorted(covered) == sorted(SEEDS * 2)
    for arm in ("B10", "B10-off"):
        got = bm.read_measure(out / arm / "measure.jsonl")
        assert [x["seed"] for x in got] == SEEDS


def test_run_stops_on_a_failed_command(tmp_path: Path) -> None:
    cfgs = write_cfg_dir(tmp_path)

    def failing(cmd: list[str]) -> tuple[int, str, str]:
        return 3, "", "boom"

    with pytest.raises(bm.MeasureError, match="boom"):
        bm.run_measurement(
            runner=["runner"],
            tools=["t"],
            config_dir=cfgs,
            out=tmp_path / "o",
            processes=1,
            launcher=failing,
        )


def test_run_refuses_dealer_config_before_launching(tmp_path: Path) -> None:
    cfgs = write_cfg_dir(tmp_path)
    (cfgs / "B10.json").write_text(
        json.dumps({"seats": [{"type": "competitive_dealer"}]}), encoding="utf-8"
    )
    launcher = FakeLauncher()
    with pytest.raises(bm.MeasureError):
        bm.run_measurement(
            runner=["r"],
            tools=["t"],
            config_dir=cfgs,
            out=tmp_path / "o",
            processes=1,
            launcher=launcher,
        )
    assert launcher.calls == []


@pytest.mark.parametrize("arm", ["B10", "B10-off"])
def test_run_refuses_a_config_that_is_not_the_arms_canonical_one(tmp_path: Path, arm: str) -> None:
    cfgs = write_cfg_dir(tmp_path)
    other = pc.b10_off() if arm == "B10" else pc.b10()  # dealer-free, but the other arm's
    (cfgs / f"{arm}.json").write_text(json.dumps(other), encoding="utf-8")
    launcher = FakeLauncher()
    with pytest.raises(bm.MeasureError, match="canonical"):
        bm.run_measurement(
            runner=["r"], tools=["t"], config_dir=cfgs, out=tmp_path / "o",
            processes=1, launcher=launcher,
        )  # fmt: skip
    assert launcher.calls == []


def rewrite(base: Path, arm: str, change) -> None:
    path = base / arm / "measure.jsonl"
    lines = bm.read_measure(path)
    change(lines)
    write_jsonl(path, lines)


def test_analyze_refuses_swapped_arms(tmp_path: Path) -> None:
    base = make_dir(tmp_path)
    on, off = base / "B10" / "measure.jsonl", base / "B10-off" / "measure.jsonl"
    a, b = on.read_bytes(), off.read_bytes()
    on.write_bytes(b)
    off.write_bytes(a)
    with pytest.raises(bm.MeasureError, match="config_hash"):
        bm.analyze(base)


@pytest.mark.parametrize(
    ("key", "value"),
    [("steps", 5_000), ("h", 20), ("w", 20), ("burn_in_from", 1), ("volume_memory", 500.0)],
)
@pytest.mark.parametrize("which", ["every line of one arm", "one line", "both arms"])
def test_analyze_needs_the_preregistered_settings_on_every_line(
    tmp_path: Path, key: str, value: float, which: str
) -> None:
    base = make_dir(tmp_path)

    def change(lines: list[dict]) -> None:
        for x in lines[:1] if which == "one line" else lines:
            x[key] = value

    for arm in ("B10", "B10-off") if which == "both arms" else ("B10-off",):
        rewrite(base, arm, change)
    with pytest.raises(bm.MeasureError, match=key):
        bm.analyze(base)


# ---------------------------------------------------------------- power


Z = NormalDist().inv_cdf(1 - 0.05 / 3)


def test_power_plan_formula_and_rounding() -> None:
    f = 16.0
    target = 0.5 * 0.5 / f
    sd = 0.3
    want = math.ceil((Z * sd / target) ** 2)
    plan = bm.power_plan(sd, f)
    assert plan.n_power == want
    assert plan.n == max(200, math.ceil(want / 100) * 100)
    assert plan.n % 100 == 0


def test_power_plan_cases() -> None:
    small = bm.power_plan(0.01, 8.0)
    assert small.n == 200 and not small.needs_confirmation and not small.cap_exceeded
    mid = bm.power_plan(0.3, 8.0)
    assert 200 < mid.n <= 500 and mid.needs_confirmation and not mid.cap_exceeded
    big = bm.power_plan(5.0, 8.0)
    assert big.cap_exceeded and big.n > 500
    assert big.half_width_at_cap == pytest.approx(Z * 5.0 / math.sqrt(500))


@pytest.mark.parametrize(("sd", "code"), [(0.01, 0), (0.3, 4), (5.0, 5)])
def test_power_cli_exit_codes(sd: float, code: int, capsys) -> None:
    assert bm.main(["power", "--sd", str(sd), "--f-max", "8"]) == code
    out = capsys.readouterr().out
    assert ("CAP EXCEEDED" in out) == (code == 5)


def test_power_refuses_bad_inputs() -> None:
    for argv in (["--sd", "0", "--f-max", "2"], ["--sd", "1", "--f-max", "0"]):
        assert bm.main(["power", *argv]) == 2


# ---------------------------------------------------------------- the light regime (ADR-012 step 2)

LIGHT_SEEDS = list(range(2_400, 2_600))
WIDTHS = {"w_star": 6, "focal": 4}  # any two widths: the real ones come from step 1
LIGHT_ARGS = ["--regime", "light", "--w-star", "6", "--focal", "4"]


def test_light_arm_differs_from_heavy_in_the_informed_entry_threshold_only() -> None:
    light, heavy = pc.light_arm(**WIDTHS), tc(4, 6)
    assert [s["half_spread_ticks"] for s in light["seats"][4:]] == [4, 6, 6, 6]
    assert threshold_changes(light, heavy) == THRESHOLDS_ONLY


def test_light_run_seed_guard_exactly_2400_2599() -> None:
    bm.check_run_seeds(LIGHT_SEEDS, "light")
    for bad in (SEEDS, LIGHT_SEEDS[:-1], [*LIGHT_SEEDS, 2_600], list(range(2_401, 2_601))):
        with pytest.raises(seedrange.SeedRangeError):
            bm.check_run_seeds(bad, "light")
    with pytest.raises(seedrange.SeedRangeError):
        bm.check_run_seeds(LIGHT_SEEDS)  # the heavy guard


def run_light(tmp_path: Path, launcher) -> Path:
    out = tmp_path / "o"
    bm.run_measurement(
        runner=["runner"],
        tools=["dealer_tools"],
        config_dir=tmp_path / "unused",
        out=out,
        processes=4,
        launcher=launcher,
        regime="light",
        **WIDTHS,
    )
    return out


def test_light_run_has_one_arm_on_2400_2599_with_the_generated_config(tmp_path: Path) -> None:
    launcher = FakeLauncher()
    out = run_light(tmp_path, launcher)
    runner_calls = [c for c in launcher.calls if "--config" in c]
    assert len(runner_calls) == 4
    assert len([c for c in launcher.calls if "measure" in c]) == 200
    covered: list[int] = []
    for call in runner_calls:
        config = Path(call[call.index("--config") + 1])
        assert json.loads(config.read_text(encoding="utf-8")) == pc.light_arm(**WIDTHS)
        assert Path(call[call.index("--out") + 1]).parent == out / "B-light"
        a, b = call[call.index("--seeds") + 1].split("..")
        covered.extend(range(int(a), int(b) + 1))
    assert sorted(covered) == LIGHT_SEEDS
    assert [x["seed"] for x in bm.read_measure(out / "B-light" / "measure.jsonl")] == LIGHT_SEEDS
    assert sorted(p.name for p in out.iterdir()) == ["B-light", "configs"]  # no off arm


def test_light_run_keeps_the_dealer_guard(tmp_path: Path, monkeypatch) -> None:
    dealer = {"seats": [{"type": "competitive_dealer"}]}
    monkeypatch.setattr(pc, "light_arm", lambda *widths: dealer)
    launcher = FakeLauncher()
    with pytest.raises(bm.MeasureError, match="dealer"):
        run_light(tmp_path, launcher)
    assert launcher.calls == []


@pytest.mark.parametrize(
    "argv",
    [
        ["--regime", "light"],
        ["--regime", "light", "--w-star", "6"],
        ["--w-star", "6", "--focal", "4"],  # widths are light only
        ["--regime", "light", "--w-star", "0", "--focal", "4"],
    ],
)
def test_cli_light_widths_are_required_and_light_only(tmp_path: Path, argv) -> None:
    for command in (
        ["run", "--runner", "r", "--dealer-tools", "t", "--out", str(tmp_path / "o")],
        ["analyze", "--dir", str(tmp_path), "--out", str(tmp_path / "a")],
    ):
        assert bm.main([*command, *argv]) == 2
    assert not (tmp_path / "o").exists()


def make_light_dir(tmp_path: Path, *, config: dict | None = None, seeds=LIGHT_SEEDS) -> Path:
    base = tmp_path / "light"
    config = config or pc.light_arm(**WIDTHS)
    rng = np.random.default_rng(9)
    lines = []
    for s in seeds:
        x = rng.normal(size=40)
        y = 0.5 * x + rng.normal(scale=0.1, size=40)
        lines.append(line(s, x=x, y=y, config_hash="lighthash"))
        seed_dir = base / "B-light" / "part_0" / f"seed_{s}"
        seed_dir.mkdir(parents=True)
        meta = {
            "seed": s,
            "config_hash": "lighthash",
            "config": {**config, "run": {**config["run"], "seed": s}},
        }
        (seed_dir / "run_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    write_jsonl(base / "B-light" / "measure.jsonl", lines)
    return base


def test_light_analysis_applies_the_heavy_rules(tmp_path: Path) -> None:
    base = make_light_dir(tmp_path)
    res = bm.analyze(base, regime="light", **WIDTHS)
    on = bm.read_measure(base / "B-light" / "measure.jsonl")
    assert res.params() == {
        "beta_ticks": bm.pooled_beta(on),
        "gamma": bm.gamma_from(bm.sigma_prior(on), 10),
        "sigma_prior_ticks": bm.sigma_prior(on),
        "a_prior_ticks": bm.a_prior(on),
    }
    assert res.ewma_memory_steps == bm.ewma_memory_steps(on)
    assert res.a_null_sd is None and res.n_off is None and res.flags_off is None
    assert "a_null_sd" not in res.to_dict()

    out = tmp_path / "out"
    assert bm.main(["analyze", "--dir", str(base), "--out", str(out), *LIGHT_ARGS]) == 0
    assert json.loads((out / "params.json").read_text(encoding="utf-8")) == res.params()
    md = (out / "report.md").read_text(encoding="utf-8")
    assert "light" in md.splitlines()[0] and "2,400-2,599" in md and "w* = 6" in md
    assert "A-NULL" not in md and "B10" not in md


def test_cross_regime_measurement_analysis_is_refused(tmp_path: Path) -> None:
    light = make_light_dir(tmp_path)
    with pytest.raises(OSError):
        bm.analyze(light)  # no B10 arm
    heavy = make_dir(tmp_path / "h")
    with pytest.raises(OSError):
        bm.analyze(heavy, regime="light", **WIDTHS)  # no light arm


@pytest.mark.parametrize("what", ["heavy market", "other widths"])
def test_light_analysis_refuses_runs_of_another_config(tmp_path: Path, what: str) -> None:
    config = tc(4, 6) if what == "heavy market" else pc.light_arm(w_star=6, focal=5)
    with pytest.raises(bm.MeasureError, match="config"):
        bm.analyze(make_light_dir(tmp_path, config=config), regime="light", **WIDTHS)


def test_light_analysis_refuses_wrong_seeds_and_a_line_of_another_run(tmp_path: Path) -> None:
    with pytest.raises(seedrange.SeedRangeError):
        bm.analyze(make_light_dir(tmp_path / "s", seeds=SEEDS), regime="light", **WIDTHS)
    base = make_light_dir(tmp_path / "h")
    rewrite(base, "B-light", lambda lines: lines[3].update(config_hash="other"))
    with pytest.raises(bm.MeasureError, match="config_hash"):
        bm.analyze(base, regime="light", **WIDTHS)
