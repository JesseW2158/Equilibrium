"""Tests for equilibrium_analysis.phase4a_sanity on synthetic worlds (T = 40 steps).

World, per seed: V_t is an integer random walk around 10,000; ref = V + a constant error; every
maker fill is placed at ``p = V_t - s * edge`` so its per-share edge is exactly ``edge``; the
number of fills per maker seat and the edge per seat are inputs. Everything the runner would
write (market.csv, agents.csv, trades.csv, parents.csv, summary.csv, run_meta.json) is written
to disk, so the module reads real directories.
"""

from __future__ import annotations

import dataclasses
import json
import math
import shutil
from pathlib import Path

import numpy as np
import pytest
from test_phase3_sanity import build_seed, parent, write_item

from equilibrium_analysis import phase4a_configs as pc
from equilibrium_analysis import phase4a_metrics as pm
from equilibrium_analysis import phase4a_roles as pr
from equilibrium_analysis import phase4a_sanity as sn
from equilibrium_analysis.phase2_sanity import InputError

T = 40
N = 16
GATE_SEEDS = tuple(range(50_300, 50_300 + N))
EXPLORE_SEEDS = tuple(range(501, 501 + 12))
SET = sn.Settings(
    w_star=4,
    steps=T,
    window_a=(11, 20),
    window_b=(31, 40),
    window_full=(11, 40),
    n_resamples=300,
    gate_seeds=GATE_SEEDS,
    explore_seeds=EXPLORE_SEEDS,
)
SET2 = dataclasses.replace(SET, w_star=2)
HASHES = {"T": "hash-T", "H": "hash-H"}
FILLS = {1: 60, 2: 30, 4: 15, 8: 8}
EDGES_OK = {1: -2, 2: -1, 4: 1, 8: 3}  # the tightest maker has the worst edge
QTY = 10
FULL_LABELS = ("T", "H", "H-r1", "H-r2", "H-r3", "F1", "F1*")


def widths_of(label: str, w_star: int, w_dev: int | None = None) -> list[int]:
    if label == "T":
        return [w_star] * 4
    if label == "H":
        return list(pc.H_WIDTHS)
    if label.startswith("H-r"):
        r = int(label[3:])
        return list(pc.H_WIDTHS[r:] + pc.H_WIDTHS[:r])
    if label == "F1":
        return [2]
    if label == "F1*":
        return [w_star]
    assert label.startswith("TC") and w_dev is not None
    return [w_dev, w_star, w_star, w_star]


def make_seed(
    seed,
    widths,
    *,
    counts,
    edges,
    leak=(),
    anti=(),
    ref_err=(1.0, 1.0),
    stressed=True,
    config_hash="h",
    log="full",
):
    v_rng = np.random.default_rng([seed, 999])
    V = 10_000.0 + np.cumsum(v_rng.integers(-3, 4, size=T)).astype(float)
    rng = np.random.default_rng([seed, 7, *widths])
    trades = []
    for i, n in enumerate(counts):
        for _ in range(int(n)):
            t = int(rng.integers(1, T + 1))
            if (i in leak or i in anti) and t + 10 <= T:
                s = 1 if V[t + 9] > V[t - 1] else -1
                s = -s if i in anti else s
            else:
                s = 1 if rng.random() < 0.5 else -1
            p = int(V[t - 1] - s * edges[i])
            trades.append((t, p, QTY, "sell" if s == 1 else "buy", 5 + i, 0))
    cfg = pc.field(widths)
    cfg["run"] = {"seed": seed, "steps": T}
    steps = np.arange(1, T + 1)
    ref = V + np.where(steps >= 31, ref_err[1], ref_err[0])
    data, tr, parents = build_seed(
        seed,
        cfg["seats"],
        trades,
        T=T,
        V=V,
        ref=ref,
        bid=V - 2.0,
        ask=V + 2.0,
        opening=10_000.0,
        config_hash=config_hash,
    )
    data.meta["config"] = cfg
    data.meta["log"] = log
    if stressed:
        data.market["regime"] = data.market["regime"].astype("U8")
        data.market["regime"][24:30] = "stressed"
    return data, tr, parents


SUMMARY_HEADER = (
    "seed,agent,final_inventory,final_cash,final_pnl_mid,final_pnl_fund,max_drawdown_fund,"
    "mean_sq_inventory,volume,fills,steps,status,edge_fund,inventory_fund"
)


def summary_rows(data, trades) -> list[dict]:
    v = pm.v_path(10_000.0, data.market["fundamental"])
    rows = []
    for a in range(data.n_accounts):
        f = pm.agent_fills(trades, a)
        q = data.inventory[:, a].astype(float)
        rows.append(
            {
                "seed": data.seed,
                "agent": a,
                "final_inventory": int(data.inventory[-1, a]),
                "final_cash": int(data.cash[-1, a]),
                "final_pnl_mid": float(data.pnl_mid[-1, a]),
                "final_pnl_fund": float(data.pnl_fund[-1, a]),
                "max_drawdown_fund": 0.0,
                "mean_sq_inventory": 0.0,
                "volume": int(data.volume[-1, a]),
                "fills": int(data.fills[-1, a]),
                "steps": data.n_steps,
                "status": data.meta["status"],
                "edge_fund": pm.edge(f, v),
                "inventory_fund": pm.inventory_term(q, v),
            }
        )
    return rows


def write_summary(directory: Path, rows: list[dict]) -> None:
    lines = [SUMMARY_HEADER]
    for r in rows:
        lines.append(",".join(str(r[c]) for c in SUMMARY_HEADER.split(",")))
    (directory / "summary.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_label(
    root: Path,
    label: str,
    w_star: int,
    seeds,
    *,
    counts,
    edges,
    tweak=None,
    w_dev=None,
    leak=(),
    anti=(),
    ref_err=(1.0, 1.0),
    stressed=lambda seed: True,
):
    d = root / label.replace("*", "star").replace("(", "_").replace(")", "")
    d.mkdir(parents=True)
    widths = widths_of(label, w_star, w_dev)
    full = not label.startswith("TC")
    all_rows = []
    for seed in seeds:
        data, trades, parents = make_seed(
            seed,
            widths,
            counts=counts(seed) if callable(counts) else counts,
            edges=edges,
            leak=leak,
            anti=anti,
            ref_err=ref_err,
            stressed=stressed(seed),
            config_hash=f"hash-{label}",
            log="full" if full else "summary",
        )
        rows = summary_rows(data, trades)
        if tweak is not None:
            tweak(label, seed, data, trades, rows, parents)
        all_rows.extend(rows)
        if full:
            write_item(d, (data, trades, parents))
        else:
            sd = d / f"seed_{seed}"
            sd.mkdir()
            (sd / "run_meta.json").write_text(json.dumps(data.meta), encoding="utf-8")
    write_summary(d, all_rows)
    return d


def build_world(
    root: Path,
    *,
    w_star: int = 4,
    seeds=GATE_SEEDS,
    labels=None,
    t_counts=lambda seed: [50, 50, 50, 50],
    t_edges=(2, 2, 2, 2),
    h_edges=EDGES_OK,
    h_fills=FILLS,
    h_bonus=(0, 0, 0, 0),
    tc_edge=lambda w: 1,
    tweak=None,
    t_kw=None,
    h_kw=None,
    f1_err=(0.5, 0.5),
    t_err=(1.0, 1.0),
    t_stressed=lambda seed: True,
    skip=(),
    extra_labels=(),
) -> Path:
    t_kw = t_kw or {}
    h_kw = h_kw or {}
    grid = [w for w in sn.GRID if w != w_star]
    if labels is None:
        labels = [*FULL_LABELS, *(f"TC({w})" for w in grid)]
        if w_star == 2:
            labels.remove("F1*")
    labels = [lb for lb in labels if lb not in skip] + list(extra_labels)
    configs = {}
    for label in labels:
        w_dev = int(label[3:-1]) if label.startswith("TC(") else None
        widths = widths_of(label, w_star, w_dev)
        if label == "T":
            kw = dict(counts=t_counts, edges=t_edges, ref_err=t_err, stressed=t_stressed, **t_kw)
        elif label.startswith("H"):
            kw = dict(
                counts=[h_fills[w] + h_bonus[i] for i, w in enumerate(widths)],
                edges=[h_edges[w] for w in widths],
                **h_kw,
            )
        elif label.startswith("F1"):
            kw = dict(counts=[20], edges=[1], ref_err=f1_err)
        else:
            kw = dict(counts=[50, 50, 50, 50], edges=[tc_edge(w_dev), 2, 2, 2])
        d = write_label(root, label, w_star, seeds, tweak=tweak, w_dev=w_dev, **kw)
        cfg_path = pc.write_config(pc.field(widths), root / f"cfg_{d.name}.json")
        configs[label] = {"dir": str(d), "hash": f"hash-{label}", "config": str(cfg_path)}
    manifest = root / "manifest.json"
    manifest.write_text(json.dumps({"w_star": w_star, "configs": configs}), encoding="utf-8")
    return manifest


def explore_world(root: Path, **kw) -> Path:
    return build_world(root, seeds=EXPLORE_SEEDS, labels=["T", "H", "H-r1", "H-r2", "H-r3"], **kw)


def dirs_of(manifest: Path) -> dict[str, str]:
    return {k: v["dir"] for k, v in json.loads(manifest.read_text())["configs"].items()}


def get(report, id_, unit=None, config=None):
    found = [
        i
        for i in report.items
        if i.id == id_
        and (unit is None or i.unit == unit)
        and (config is None or i.config == config)
    ]
    assert len(found) == 1, (
        id_,
        unit,
        config,
        [(i.config, i.unit) for i in report.items if i.id == id_],
    )
    return found[0]


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    root = tmp_path_factory.mktemp("base")
    manifest = build_world(root)
    return manifest, sn.run_gate(sn.load_manifest(manifest), SET)


# --------------------------------------------------------------------------------------
# Seed guard
# --------------------------------------------------------------------------------------


def test_seed_guard_gate_blocks_only():
    real = sn.REAL
    sn.check_seed_guard("gate", range(50_300, 50_500), real, "1")
    sn.check_seed_guard("gate", range(50_500, 50_700), real, "1r")
    bad = [
        (range(50_300, 50_500), "1r"),  # the void-rerun block needs attempt 1r
        (range(50_500, 50_700), "1"),
        (range(50_300, 50_499), "1"),  # short
        (range(50_301, 50_501), "1"),  # shifted
        (range(50_400, 50_600), "1"),  # straddles both blocks
        (range(50_100, 50_300), "1"),  # Phase 3's block
        (range(701, 901), "1"),
        (range(501, 601), "1"),
        (range(1_000_000, 1_000_200), "1"),
    ]
    for seeds, attempt in bad:
        with pytest.raises(sn.SeedRangeError):
            sn.check_seed_guard("gate", seeds, real, attempt)


def test_seed_guard_explore_501_600_only():
    real = sn.REAL
    sn.check_seed_guard("explore", range(501, 601), real)
    sn.check_seed_guard("explore", range(510, 520), real)
    for seeds in (
        range(500, 600),
        range(502, 602),
        range(50_300, 50_500),
        range(701, 801),
        range(901, 999),
        range(1_000_000, 1_000_100),
        [],
    ):
        with pytest.raises(sn.SeedRangeError):
            sn.check_seed_guard("explore", seeds, real)


def test_seed_guard_always_refuses_test_seeds_even_with_override():
    odd = sn.Settings(gate_seeds=(1_000_000, 1_000_001), explore_seeds=(1_000_000, 1_000_001))
    for mode in ("gate", "explore"):
        with pytest.raises(sn.SeedRangeError):
            sn.check_seed_guard(mode, [1_000_000, 1_000_001], odd)


def test_unknown_mode_refused():
    with pytest.raises(sn.SeedRangeError):
        sn.check_seed_guard("tune", [1, 2], sn.REAL)


# --------------------------------------------------------------------------------------
# Layout table and input checks
# --------------------------------------------------------------------------------------


def test_expected_widths():
    assert sn.expected_widths("T", 3) == [3, 3, 3, 3]
    assert sn.expected_widths("H", 3) == [1, 2, 4, 8]
    assert sn.expected_widths("H-r1", 3) == [2, 4, 8, 1]
    assert sn.expected_widths("H-r2", 3) == [4, 8, 1, 2]
    assert sn.expected_widths("H-r3", 3) == [8, 1, 2, 4]
    assert sn.expected_widths("F1", 3) == [2]
    assert sn.expected_widths("F1*", 3) == [3]
    assert sn.expected_widths("TC(12)", 3) == [12, 3, 3, 3]
    with pytest.raises(InputError):
        sn.expected_widths("nonsense", 3)


def test_gate_requires_every_label(tmp_path):
    manifest = build_world(tmp_path, skip=("H-r2",))
    with pytest.raises(InputError, match="H-r2"):
        sn.run_gate(sn.load_manifest(manifest), SET)


def test_f1_star_required_unless_w_star_is_2_and_then_forbidden(tmp_path):
    manifest = build_world(tmp_path / "a", skip=("F1*",))
    with pytest.raises(InputError, match=r"F1\*"):
        sn.run_gate(sn.load_manifest(manifest), SET)
    two = build_world(tmp_path / "b", w_star=2, extra_labels=("F1*",))
    with pytest.raises(InputError, match=r"F1\*"):
        sn.run_gate(sn.load_manifest(two), SET2)


def test_tc_set_must_be_the_grid_minus_w_star(tmp_path):
    manifest = build_world(tmp_path, skip=("TC(20)",))
    with pytest.raises(InputError, match="TC"):
        sn.run_gate(sn.load_manifest(manifest), SET)


def edit_manifest(path: Path, fn) -> Path:
    doc = json.loads(path.read_text(encoding="utf-8"))
    fn(doc)
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def test_config_hash_must_equal_the_committed_one(tmp_path):
    manifest = build_world(tmp_path)
    edit_manifest(manifest, lambda d: d["configs"]["T"].update(hash="not-the-hash"))
    with pytest.raises(InputError, match="hash"):
        sn.run_gate(sn.load_manifest(manifest), SET)


def test_run_meta_config_must_equal_the_committed_file(tmp_path):
    manifest = build_world(tmp_path)

    def other(doc):
        path = Path(doc["configs"]["H"]["config"])
        cfg = json.loads(path.read_text(encoding="utf-8"))
        cfg["noise"]["arrival_rate"] = 3.0
        path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")

    edit_manifest(manifest, other)
    with pytest.raises(InputError, match="committed"):
        sn.run_gate(sn.load_manifest(manifest), SET)


def test_tc_must_differ_from_t_only_in_the_first_maker_width(tmp_path):
    def tweak(label, seed, data, trades, rows, parents):
        if label == "TC(1)":
            data.meta["config"]["seats"][5]["half_spread_ticks"] = 3

    manifest = build_world(tmp_path, tweak=tweak)
    with pytest.raises(InputError, match=r"TC\(1\)"):
        sn.run_gate(sn.load_manifest(manifest), SET)


def test_tc_other_config_difference_is_refused(tmp_path):
    def tweak(label, seed, data, trades, rows, parents):
        if label == "TC(2)":
            data.meta["config"]["market"]["sigma_quiet"] = 0.5

    manifest = build_world(tmp_path, tweak=tweak)
    with pytest.raises(InputError):
        sn.run_gate(sn.load_manifest(manifest), SET)


def test_rotations_must_be_cyclic(tmp_path):
    def tweak(label, seed, data, trades, rows, parents):
        if label == "H-r1":
            data.meta["config"]["seats"][7]["half_spread_ticks"] = 2  # 2,4,8,2

    manifest = build_world(tmp_path, tweak=tweak)
    with pytest.raises(InputError, match=r"H-r1"):
        sn.run_gate(sn.load_manifest(manifest), SET)


def test_trader_seats_must_be_f_unchanged(tmp_path):
    def tweak(label, seed, data, trades, rows, parents):
        if label == "T":
            data.meta["config"]["seats"][1]["entry_threshold_ticks"] = 4.0

    manifest = build_world(tmp_path, tweak=tweak)
    with pytest.raises(InputError, match="trader"):
        sn.run_gate(sn.load_manifest(manifest), SET)


def test_every_config_must_have_the_same_seeds(tmp_path):
    manifest = build_world(tmp_path)
    victim = Path(dirs_of(manifest)["F1"]) / f"seed_{GATE_SEEDS[-1]}"
    shutil.rmtree(victim)
    with pytest.raises(sn.SeedRangeError):
        sn.run_gate(sn.load_manifest(manifest), SET)


def test_log_mode_must_match(tmp_path):
    def tweak(label, seed, data, trades, rows, parents):
        if label == "TC(1)":
            data.meta["log"] = "full"

    manifest = build_world(tmp_path, tweak=tweak)
    with pytest.raises(InputError, match="log"):
        sn.run_gate(sn.load_manifest(manifest), SET)


def test_run_meta_without_a_log_key_is_an_input_problem(tmp_path):
    def tweak(label, seed, data, trades, rows, parents):
        if label == "TC(1)":
            data.meta.pop("log", None)

    manifest = build_world(tmp_path, tweak=tweak)
    with pytest.raises(InputError, match="log"):
        sn.run_gate(sn.load_manifest(manifest), SET)


def test_gate_with_real_settings_refuses_the_synthetic_seeds(tmp_path):
    manifest = build_world(tmp_path)
    with pytest.raises(sn.SeedRangeError):
        sn.run_gate(sn.load_manifest(manifest), dataclasses.replace(sn.REAL, w_star=4))


# --------------------------------------------------------------------------------------
# Baseline gate: everything passes
# --------------------------------------------------------------------------------------


def test_baseline_passes(base):
    _, report = base
    bad = [
        (i.id, i.config, i.unit, i.status, i.note)
        for i in report.items
        if i.gated and i.status != "pass"
    ]
    assert not bad, bad
    assert report.verdict == "PASS"
    assert report.void_reasons == []


def test_integrity_scope_by_log_mode(base):
    _, report = base
    for label in ("T", "H", "H-r1", "H-r2", "H-r3", "F1", "F1*"):
        for id_ in ("CONS", "BOOK", "MK4", "CAP", "INF-PX", "PAR", "ACCT"):
            assert get(report, id_, config=label).status == "pass", (id_, label)
    for label in ("T", "H"):
        assert len([i for i in report.items if i.id == "LOOK" and i.config == label]) == 4
    assert not [i for i in report.items if i.id == "LOOK" and i.config not in ("T", "H")]
    tc = [i for i in report.items if i.config.startswith("TC(")]
    assert {i.id for i in tc} == {"MK4", "CONS-T", "ACCT"}
    assert len({i.config for i in tc}) == 10  # the grid of 11 minus w* = 4
    assert all(i.status == "pass" for i in tc)


def test_bonferroni_levels(base):
    _, report = base
    assert sn.bonferroni(3) == pytest.approx(1 - 0.05 / 3)
    for i in report.items:
        if i.id in ("WC-FILLS", "WC-MARKOUT"):
            assert i.level == pytest.approx(1 - 0.05 / 3), (i.id, i.unit)
        elif i.id == "SEAT":
            assert i.level == pytest.approx(1 - 0.05 / 4)
        elif i.id == "LOOK":
            assert i.level == pytest.approx(1 - 0.05 / 8)
        elif i.id == "TUNE-CONF":
            assert i.level == pytest.approx(1 - 0.05 / 10)
    assert len([i for i in report.items if i.id == "TUNE-CONF"]) == 10
    assert len([i for i in report.items if i.id == "WC-FILLS"]) == 6
    assert len([i for i in report.items if i.id == "WC-MARKOUT"]) == 3
    assert len([i for i in report.items if i.id == "SEAT"]) == 4


def test_tc_set_is_the_base_grid_the_extension_is_refused(tmp_path):
    # the gate reruns only the w* column of the tuning grid: extension widths are not accepted
    manifest = build_world(tmp_path, extra_labels=tuple(f"TC({w})" for w in sn.EXTENSION))
    with pytest.raises(InputError, match="TC"):
        sn.run_gate(sn.load_manifest(manifest), SET)


# --------------------------------------------------------------------------------------
# Void items: each failure voids the attempt
# --------------------------------------------------------------------------------------


def void_case(tmp_path, tweak, id_, config):
    manifest = build_world(tmp_path, tweak=tweak)
    report = sn.run_gate(sn.load_manifest(manifest), SET)
    item = get(report, id_, config=config)
    assert item.status == "fail", item
    assert id_ in report.void_reasons
    assert report.verdict == "VOID"
    return report


def test_cons_failure_voids(tmp_path):
    def tweak(label, seed, data, trades, rows, parents):
        if label == "H" and seed == GATE_SEEDS[0]:
            data.inventory[5:, 0] += 1

    void_case(tmp_path, tweak, "CONS", "H")


def test_book_failure_voids(tmp_path):
    def tweak(label, seed, data, trades, rows, parents):
        if label == "F1" and seed == GATE_SEEDS[1]:
            data.market["best_bid"][3] = data.market["best_ask"][3] + 1.0

    void_case(tmp_path, tweak, "BOOK", "F1")


def test_mk4_failure_voids_for_a_non_running_status_and_for_a_counter(tmp_path):
    def status(label, seed, data, trades, rows, parents):
        if label == "T" and seed == GATE_SEEDS[0]:
            data.meta["status"] = "ledger_overflow"

    void_case(tmp_path / "a", status, "MK4", "T")

    def counter(label, seed, data, trades, rows, parents):
        if label == "TC(3)" and seed == GATE_SEEDS[0]:
            data.meta["stats"]["maker_marketable"] = 1

    void_case(tmp_path / "b", counter, "MK4", "TC(3)")

    def rejected(label, seed, data, trades, rows, parents):
        if label == "H-r1":
            data.meta["stats"]["rejected_orders"] = 2

    void_case(tmp_path / "c", rejected, "MK4", "H-r1")


def test_a_halted_run_is_a_void_mk4_failure_not_an_input_error(tmp_path):
    def tweak(label, seed, data, trades, rows, parents):
        if label == "H" and seed == GATE_SEEDS[0]:
            keep = 30
            data.market = {k: v[:keep] for k, v in data.market.items()}
            for name in ("inventory", "cash", "pnl_mid", "pnl_fund", "volume", "fills"):
                setattr(data, name, getattr(data, name)[:keep])
            data.meta["steps_completed"] = keep
            data.meta["status"] = "ledger_overflow"
            for r in rows:
                r["steps"] = keep  # the runner's summary row says how many steps ran
            mask = trades.step <= keep
            for name in ("step", "price", "qty", "buy", "resting", "incoming"):
                setattr(trades, name, getattr(trades, name)[mask])

    manifest = build_world(tmp_path, tweak=tweak)
    report = sn.run_gate(sn.load_manifest(manifest), SET)
    assert get(report, "MK4", config="H").status == "fail"
    assert report.verdict == "VOID" and "MK4" in report.void_reasons
    # the other numbers cannot be computed from a halted run: unevaluable, never a pass
    for id_ in ("WC-FILLS", "WC-MARKOUT", "SEAT", "TUNE-CONF"):
        items = [i for i in report.items if i.id == id_]
        assert items and all(i.status == "unevaluable" for i in items), id_


def test_cap_failure_voids(tmp_path):
    def tweak(label, seed, data, trades, rows, parents):
        if label == "H-r2" and seed == GATE_SEEDS[2]:
            data.inventory[4:, 1] = 10_001
            data.inventory[4:, 0] = -10_001

    void_case(tmp_path, tweak, "CAP", "H-r2")


def test_inf_px_failure_voids(tmp_path):
    def tweak(label, seed, data, trades, rows, parents):
        if label == "T" and seed == GATE_SEEDS[0]:
            # informed seat 1 (lag 0) buys 50 ticks above V
            trades.step = np.append(trades.step, 5)
            trades.price = np.append(trades.price, data.market["fundamental"][4] + 50)
            trades.qty = np.append(trades.qty, 1)
            trades.buy = np.append(trades.buy, True)
            trades.resting = np.append(trades.resting, 5)
            trades.incoming = np.append(trades.incoming, 1)
            data.meta["stats"]["trades"] += 1

    void_case(tmp_path, tweak, "INF-PX", "T")


def test_par_failure_voids(tmp_path):
    def tweak(label, seed, data, trades, rows, parents):
        if label == "H-r3" and seed == GATE_SEEDS[0]:
            parents.append(parent(4, 401, 500, 10, 3, 0))  # filled 3 but the log has none

    void_case(tmp_path, tweak, "PAR", "H-r3")


def test_acct_runner_part_failure_voids(tmp_path):
    def tweak(label, seed, data, trades, rows, parents):
        if label == "F1" and seed == GATE_SEEDS[0]:
            rows[5]["edge_fund"] += 3.0  # edge + inventory no longer = final_pnl_fund

    void_case(tmp_path, tweak, "ACCT", "F1")


def test_acct_full_part_failure_voids(tmp_path):
    def tweak(label, seed, data, trades, rows, parents):
        if label == "T" and seed == GATE_SEEDS[0]:
            # consistent with final_pnl_fund and summing to 0, but not the Python E of the maker
            rows[5]["edge_fund"] += 5.0
            rows[5]["inventory_fund"] -= 5.0
            rows[0]["edge_fund"] -= 5.0
            rows[0]["inventory_fund"] += 5.0

    void_case(tmp_path, tweak, "ACCT", "T")


def test_acct_failure_voids_in_a_summary_config(tmp_path):
    def tweak(label, seed, data, trades, rows, parents):
        if label == "TC(5)" and seed == GATE_SEEDS[0]:
            rows[1]["edge_fund"] += 2.0

    void_case(tmp_path, tweak, "ACCT", "TC(5)")


def test_cons_t_failure_voids(tmp_path):
    def tweak(label, seed, data, trades, rows, parents):
        if label == "TC(6)" and seed == GATE_SEEDS[0]:
            rows[3]["final_inventory"] += 1

    void_case(tmp_path, tweak, "CONS-T", "TC(6)")


# --------------------------------------------------------------------------------------
# Winner's curse
# --------------------------------------------------------------------------------------


def test_wc_fills_hand_computed_and_pass(base):
    _, report = base
    for w, f in ((2, 30), (4, 15), (8, 8)):
        d = get(report, "WC-FILLS", f"fills w={w}")
        assert d.estimate == pytest.approx(60 - f)
        assert d.low > 0 and d.status == "pass"
        s = get(report, "WC-FILLS", f"shares w={w}")
        assert s.estimate == pytest.approx((60 - f) * QTY) and s.status == "pass"


def test_wc_fills_average_over_the_four_rotations(tmp_path):
    # seat 0 gets 20 extra fills: width 1 sits in seat 0 only in H, so H alone would give a
    # difference of 80 - 30; the average over the four rotations gives every width +5
    report = sn.run_gate(sn.load_manifest(build_world(tmp_path, h_bonus=(20, 0, 0, 0))), SET)
    assert get(report, "WC-FILLS", "fills w=2").estimate == pytest.approx(30.0)
    assert get(report, "WC-FILLS", "shares w=2").estimate == pytest.approx(300.0)


def test_wc_fills_fails_when_the_tightest_maker_does_not_fill_more(tmp_path):
    flat = {1: 30, 2: 30, 4: 30, 8: 30}
    report = sn.run_gate(sn.load_manifest(build_world(tmp_path, h_fills=flat)), SET)
    for w in (2, 4, 8):
        assert get(report, "WC-FILLS", f"fills w={w}").status == "fail"
        assert get(report, "WC-FILLS", f"shares w={w}").status == "fail"
    assert report.verdict == "FAIL"
    assert report.void_reasons == []


def test_wc_fills_fails_if_one_comparison_fails(tmp_path):
    fills = {1: 60, 2: 30, 4: 15, 8: 60}  # width 8 fills as much as width 1
    report = sn.run_gate(sn.load_manifest(build_world(tmp_path, h_fills=fills)), SET)
    assert get(report, "WC-FILLS", "fills w=8").status == "fail"
    assert get(report, "WC-FILLS", "fills w=2").status == "pass"
    assert report.verdict == "FAIL"


def test_wc_markout_hand_computed_and_pass(base):
    _, report = base
    for w in (2, 4, 8):
        i = get(report, "WC-MARKOUT", f"w={w}")
        assert i.estimate == pytest.approx(EDGES_OK[1] - EDGES_OK[w])  # m_0(1) - m_0(w)
        assert i.high < 0 and i.status == "pass"


def test_wc_markout_fails_when_the_tightest_maker_has_the_better_markout(tmp_path):
    reverse = {1: 3, 2: 1, 4: -1, 8: -2}
    report = sn.run_gate(sn.load_manifest(build_world(tmp_path, h_edges=reverse)), SET)
    for w in (2, 4, 8):
        assert get(report, "WC-MARKOUT", f"w={w}").status == "fail"
    assert report.verdict == "FAIL"


def test_wc_markout_one_failure_fails_the_group(tmp_path):
    edges = {1: -2, 2: -1, 4: 1, 8: -3}  # width 8 is worse than width 1
    report = sn.run_gate(sn.load_manifest(build_world(tmp_path, h_edges=edges)), SET)
    assert get(report, "WC-MARKOUT", "w=8").status == "fail"
    assert get(report, "WC-MARKOUT", "w=2").status == "pass"
    assert report.verdict == "FAIL"


def test_wc_markout_unevaluable_when_a_width_has_no_volume(tmp_path):
    fills = {1: 60, 2: 0, 4: 15, 8: 8}  # width 2 never trades: its pooled ratio is undefined
    report = sn.run_gate(sn.load_manifest(build_world(tmp_path, h_fills=fills)), SET)
    i = get(report, "WC-MARKOUT", "w=2")
    assert i.status == "unevaluable"
    assert sn.verdict_word(i) == "FAIL (unevaluable)"
    assert report.verdict == "FAIL"


# --------------------------------------------------------------------------------------
# SEAT (pure function and through the gate)
# --------------------------------------------------------------------------------------


def volumes(n=200, zeros=0, share=(0.25, 0.25, 0.25, 0.25)):
    base_ = np.array([[1000.0 * s * 4] for s in share]) * np.ones((4, n))
    base_[:, :zeros] = 0.0
    return base_


def test_seat_pass_exact_quarters():
    items = sn.seat_items(volumes(), SET)
    assert [i.status for i in items] == ["pass"] * 4
    assert all(i.flag is None for i in items)
    assert all(i.level == pytest.approx(1 - 0.05 / 4) for i in items)


def test_seat_excluded_seeds_counted_and_one_percent_rule():
    ok = sn.seat_items(volumes(zeros=2), SET)  # 1% exactly: still evaluated
    assert [i.status for i in ok] == ["pass"] * 4
    assert ok[0].detail["excluded"] == 2
    bad = sn.seat_items(volumes(zeros=3), SET)  # 1.5%: unevaluable, a failure
    assert len(bad) == 1 and bad[0].status == "unevaluable" and bad[0].gated
    assert sn.verdict_word(bad[0]) == "FAIL (unevaluable)"


def test_seat_band_and_flags():
    items = sn.seat_items(volumes(share=(0.30, 0.20, 0.25, 0.25)), SET)
    assert items[0].status == "flagged" and items[0].flag.side == "above"
    assert items[1].status == "flagged" and items[1].flag.side == "below"
    assert items[0].detail["band_status"] == "fail"
    assert items[2].status == "pass"
    # 0.255 excludes 0.25 but is inside the band: flagged, and by its band a pass
    inside = sn.seat_items(volumes(share=(0.255, 0.245, 0.25, 0.25)), SET)
    assert inside[0].status == "flagged" and inside[0].detail["band_status"] == "pass"
    assert inside[0].flag.kind == "SEAT" and inside[0].flag.seat == 0


def test_seat_unpowered_ci_contains_quarter_but_leaves_the_band():
    rng = np.random.default_rng(11)
    counts = rng.multinomial(20, [0.25] * 4, size=200).T.astype(float)
    items = sn.seat_items(counts, SET)
    for i in items:
        assert i.status == "fail" and i.flag is None
        assert "unpowered" in i.note
        assert i.low < 0.25 < i.high
    assert items[0].detail["half_width"] > 0.005


def test_seat_through_the_gate_flags_a_skewed_seat(tmp_path):
    manifest = build_world(tmp_path, t_counts=lambda seed: [51, 49, 50, 50])
    report = sn.run_gate(sn.load_manifest(manifest), SET)
    s0 = get(report, "SEAT", "seat 0")
    assert s0.estimate == pytest.approx(0.255)
    assert s0.status == "flagged" and s0.flag.kind == "SEAT" and s0.flag.seat == 0
    assert report.verdict == "INCOMPLETE (replication required)"


# --------------------------------------------------------------------------------------
# LOOK and the replication rule
# --------------------------------------------------------------------------------------


def test_look_pass_in_the_baseline(base):
    _, report = base
    for i in report.items:
        if i.id == "LOOK":
            assert i.low <= 0 <= i.high and i.status == "pass"


def test_look_flag_without_replication_data_is_incomplete(tmp_path):
    manifest = build_world(tmp_path, t_kw={"leak": (2,)})
    report = sn.run_gate(sn.load_manifest(manifest), SET)
    i = get(report, "LOOK", "T seat 2")
    assert i.status == "flagged" and i.low > 0
    assert i.flag.kind == "LOOK" and i.flag.config == "T" and i.flag.seat == 2
    assert i.flag.side == "above"
    assert report.verdict == "INCOMPLETE (replication required)"


def test_replicate_look_replicates_on_the_same_side(tmp_path):
    dirs = dirs_of(explore_world(tmp_path, t_kw={"leak": (2,)}))
    rep = sn.replicate(sn.Flag("LOOK", "T", 2, "above", (4, 4, 4, 4)), dirs, SET, hashes=HASHES)
    assert rep.replicates is True
    assert rep.ci.level == pytest.approx(0.95)  # no Bonferroni
    assert rep.ci.low > 0


def test_replicate_look_does_not_replicate_when_nothing_leaks(tmp_path):
    dirs = dirs_of(explore_world(tmp_path))
    rep = sn.replicate(sn.Flag("LOOK", "H", 1, "above", (1, 2, 4, 8)), dirs, SET, hashes=HASHES)
    assert rep.replicates is False
    assert rep.ci.level == pytest.approx(0.95)


def test_replication_on_the_other_side_is_not_a_replication(tmp_path):
    dirs = dirs_of(explore_world(tmp_path, t_kw={"anti": (2,)}))  # leaks the other way
    rep = sn.replicate(sn.Flag("LOOK", "T", 2, "above", (4, 4, 4, 4)), dirs, SET, hashes=HASHES)
    assert rep.ci.high < 0 and rep.replicates is False
    rep2 = sn.replicate(sn.Flag("LOOK", "T", 2, "below", (4, 4, 4, 4)), dirs, SET, hashes=HASHES)
    assert rep2.replicates is True


def test_replicate_seat_function(tmp_path):
    skew = explore_world(tmp_path / "a", t_counts=lambda seed: [51, 49, 50, 50])
    rep = sn.replicate(
        sn.Flag("SEAT", "T", 0, "above", (4, 4, 4, 4)), dirs_of(skew), SET, hashes=HASHES
    )
    assert rep.replicates is True and rep.ci.level == pytest.approx(0.95)
    fair = explore_world(tmp_path / "b")
    rep = sn.replicate(
        sn.Flag("SEAT", "T", 0, "above", (4, 4, 4, 4)), dirs_of(fair), SET, hashes=HASHES
    )
    assert rep.replicates is False


def test_replicate_refuses_other_seeds_and_wrong_layout(tmp_path):
    dirs = dirs_of(explore_world(tmp_path))
    narrow = sn.Settings(
        steps=T,
        window_a=(11, 20),
        window_b=(31, 40),
        window_full=(11, 40),
        n_resamples=100,
        explore_seeds=tuple(range(600, 700)),
    )
    with pytest.raises(sn.SeedRangeError):
        sn.replicate(sn.Flag("LOOK", "T", 0, "above", (4, 4, 4, 4)), dirs, narrow, hashes=HASHES)
    with pytest.raises(InputError):
        sn.replicate(sn.Flag("LOOK", "T", 0, "above", (3, 3, 3, 3)), dirs, SET, hashes=HASHES)
    with pytest.raises(InputError):
        sn.replicate(
            sn.Flag("LOOK", "T", 0, "above", (4, 4, 4, 4)), {"H": dirs["H"]}, SET, hashes=HASHES
        )


def gate_with_replication(tmp_path, gate_kw, explore_kw):
    gate = build_world(tmp_path / "gate", **gate_kw)
    ex = explore_world(tmp_path / "ex", **explore_kw)
    return sn.run_gate(sn.load_manifest(gate), SET, replication_dirs=dirs_of(ex))


def test_look_replicates_so_the_attempt_is_void(tmp_path):
    report = gate_with_replication(tmp_path, {"t_kw": {"leak": (2,)}}, {"t_kw": {"leak": (2,)}})
    i = get(report, "LOOK", "T seat 2")
    assert i.replicated is True and i.status == "fail"
    assert report.verdict == "VOID"
    assert "LOOK" in report.void_reasons


def test_look_false_alarm_counts_as_passed(tmp_path):
    # seat 2 leaks in the gate data only (a stand-in for a chance excursion): the same unit on
    # 501-600 shows nothing, so the flag is a false alarm and LOOK counts as passed
    report = gate_with_replication(tmp_path, {"t_kw": {"leak": (2,)}}, {})
    i = get(report, "LOOK", "T seat 2")
    assert i.replicated is False and i.status == "pass"
    assert "flagged, not replicated" in i.note
    assert report.verdict == "PASS"
    assert report.void_reasons == []


def test_seat_flag_replicated_voids_and_false_alarm_is_read_by_band(tmp_path):
    counts = lambda seed: [51, 49, 50, 50]  # noqa: E731
    voided = gate_with_replication(tmp_path / "a", {"t_counts": counts}, {"t_counts": counts})
    assert get(voided, "SEAT", "seat 0").replicated is True
    assert voided.verdict == "VOID"
    # 0.255 is inside the band: a false alarm is a pass by its band
    clean = gate_with_replication(tmp_path / "b", {"t_counts": counts}, {})
    s0 = get(clean, "SEAT", "seat 0")
    assert s0.replicated is False and s0.status == "pass"
    assert clean.verdict == "PASS"
    # 0.30 is outside the band: a false alarm leaves SEAT failed by its band
    out = gate_with_replication(tmp_path / "c", {"t_counts": lambda seed: [60, 47, 47, 46]}, {})
    assert get(out, "SEAT", "seat 0").status == "fail"
    assert out.verdict == "FAIL"


def test_replication_data_missing_for_a_flagged_config_leaves_it_pending(tmp_path):
    gate = build_world(tmp_path / "g", t_kw={"leak": (2,)})
    ex = explore_world(tmp_path / "e")
    dirs = {"H": dirs_of(ex)["H"]}  # no T
    report = sn.run_gate(sn.load_manifest(gate), SET, replication_dirs=dirs)
    assert get(report, "LOOK", "T seat 2").status == "flagged"
    assert report.verdict == "INCOMPLETE (replication required)"


# --------------------------------------------------------------------------------------
# TUNE-CONF
# --------------------------------------------------------------------------------------


def test_tune_conf_pass_and_hand_computed(base):
    _, report = base
    for w in (1, 2, 3, 5, 6, 8, 10, 12, 16, 20):
        i = get(report, "TUNE-CONF", f"w'={w}")
        # first seat: 50 fills x 10 shares x edge 1 (TC) minus the same x edge 2 (T)
        assert i.estimate == pytest.approx(-500.0)
        assert i.status == "pass" and i.high < 0
        assert i.detail["half_width"] == pytest.approx((i.high - i.low) / 2)
    assert get(report, "OOS-G").estimate == pytest.approx(0.0)  # g = max(0, best deviation)
    assert get(report, "OOS-G").detail["argmax"] is None  # no deviation gains: w* is the response


def test_tune_conf_fails_when_one_deviation_is_profitable(tmp_path):
    manifest = build_world(tmp_path, tc_edge=lambda w: 3 if w == 6 else 1)
    report = sn.run_gate(sn.load_manifest(manifest), SET)
    bad = get(report, "TUNE-CONF", "w'=6")
    assert bad.estimate == pytest.approx(500.0) and bad.low > 0 and bad.status == "fail"
    assert get(report, "TUNE-CONF", "w'=5").status == "pass"
    assert get(report, "OOS-G").estimate == pytest.approx(500.0)
    assert get(report, "OOS-G").detail["argmax"] == 6
    assert "w'=6" in get(report, "OOS-G").note
    assert report.verdict == "FAIL" and report.void_reasons == []


def test_tune_conf_ci_containing_zero_is_not_a_failure(tmp_path):
    manifest = build_world(tmp_path, tc_edge=lambda w: 2)  # same edge as T: difference exactly 0
    report = sn.run_gate(sn.load_manifest(manifest), SET)
    i = get(report, "TUNE-CONF", "w'=1")
    assert i.low <= 0 <= i.high and i.status == "pass"


# --------------------------------------------------------------------------------------
# Population (T)
# --------------------------------------------------------------------------------------

POP_IDS = ("ANCHOR-T", "ST1-T", "ST2-T", "ST3-T", "CAPSHARE-T")


def test_pop_t_items_pass_in_the_baseline(base):
    _, report = base
    for id_ in POP_IDS:
        i = get(report, id_)
        assert i.gated and i.status == "pass", id_


def pop_run(tmp_path, tweak=None, **kw):
    return sn.run_gate(sn.load_manifest(build_world(tmp_path, tweak=tweak, **kw)), SET)


def test_anchor_t_fails_when_the_price_drifts_from_v(tmp_path):
    report = pop_run(tmp_path, t_err=(1.0, 3.0))
    i = get(report, "ANCHOR-T")
    assert i.status == "fail" and i.high > 0.15
    assert report.verdict == "FAIL" and report.void_reasons == []


def test_st1_t_fails_when_the_spread_widens(tmp_path):
    def tweak(label, seed, data, trades, rows, parents):
        if label == "T":
            data.market["best_bid"][30:] -= 3.0

    assert get(pop_run(tmp_path, tweak), "ST1-T").status == "fail"


def test_st2_t_fails_when_depth_changes(tmp_path):
    def tweak(label, seed, data, trades, rows, parents):
        if label == "T":
            data.market["bid_depth"][30:] = 40.0

    assert get(pop_run(tmp_path, tweak), "ST2-T").status == "fail"


def test_st3_t_fails_when_a_side_is_often_missing(tmp_path):
    def tweak(label, seed, data, trades, rows, parents):
        if label == "T":
            data.market["best_ask"][12:17] = np.nan

    assert get(pop_run(tmp_path, tweak), "ST3-T").status == "fail"


def test_capshare_t_fails_when_an_informed_seat_sits_at_its_cap(tmp_path):
    def tweak(label, seed, data, trades, rows, parents):
        if label == "T":
            data.inventory[:, 2] = 10_000
            data.inventory[:, 0] -= 10_000

    assert get(pop_run(tmp_path, tweak), "CAPSHARE-T").status == "fail"


# --------------------------------------------------------------------------------------
# Reported-only items
# --------------------------------------------------------------------------------------


def test_reference_error_levels_and_d_by_regime(base):
    _, report = base
    for regime in ("quiet", "stressed"):
        for other in ("F1*", "F1"):
            i = get(report, "REF-V", f"{regime} vs {other}")
            assert i.status == "info" and not i.gated
            assert i.estimate == pytest.approx(math.log(1.0 / 0.5))  # T error 1.0, F1 error 0.5
            assert i.detail["excluded"] == 0
    f1 = get(report, "REF-V-LEVEL", "F1 quiet")
    assert f1.estimate == pytest.approx(0.5)
    assert "6.71" in f1.note and "33.75" in f1.note


def test_reference_error_excludes_seeds_without_a_stressed_step(tmp_path):
    manifest = build_world(tmp_path, t_stressed=lambda seed: seed != GATE_SEEDS[0])
    report = sn.run_gate(sn.load_manifest(manifest), SET)
    assert get(report, "REF-V", "stressed vs F1*").detail["excluded"] == 1
    assert get(report, "REF-V", "stressed vs F1").detail["excluded"] == 1
    assert get(report, "REF-V", "quiet vs F1*").detail["excluded"] == 0


def test_f1_star_is_f1_when_w_star_is_2(tmp_path):
    manifest = build_world(tmp_path, w_star=2)
    report = sn.run_gate(sn.load_manifest(manifest), SET2)
    assert not [i for i in report.items if i.config == "F1*"]  # run once, not twice
    for regime in ("quiet", "stressed"):
        a = get(report, "REF-V", f"{regime} vs F1*")
        b = get(report, "REF-V", f"{regime} vs F1")
        assert (a.estimate, a.low, a.high) == (b.estimate, b.low, b.high)
    assert "F1* = F1" in get(report, "REF-V", "quiet vs F1*").note
    assert len([i for i in report.items if i.id == "TUNE-CONF"]) == 10
    assert report.verdict == "PASS"


def test_informed_inventory_drift_in_t(tmp_path):
    def tweak(label, seed, data, trades, rows, parents):
        if label == "T":
            data.inventory[10:20, 1] = 5  # window A
            data.inventory[30:40, 1] = -10  # window B: |q| doubles

    report = sn.run_gate(sn.load_manifest(build_world(tmp_path, tweak=tweak)), SET)
    items = [i for i in report.items if i.id == "INF-DRIFT"]
    assert len(items) == 3  # the three informed seats
    seat1 = get(report, "INF-DRIFT", "agent 1")
    assert seat1.estimate == pytest.approx(math.log(2.0)) and seat1.detail["excluded"] == 0
    zero = get(report, "INF-DRIFT", "agent 2")  # zero mean in A in every seed
    assert zero.detail["excluded"] == N and zero.status == "unevaluable"
    assert sn.verdict_word(zero) == "info (not evaluable)"


def test_markouts_by_horizon_and_reference_markout(base):
    _, report = base
    for label in ("H", "T"):
        for seat in range(4):
            i = get(report, "MARKOUT", f"{label} seat {seat}")
            assert i.status == "info"
            rows = {r["h"]: r for r in i.detail["table"]}
            assert set(rows) == {"1", "10", "50", "100", "ref10"}
    h0 = get(report, "MARKOUT", "H seat 0")  # width 1, edge -2: m_0 = -2 exactly
    assert h0.detail["m0"]["estimate"] == pytest.approx(-2.0)
    rows = {r["h"]: r for r in h0.detail["table"]}
    assert rows["100"]["dropped_fills"] > 0 and rows["100"]["kept_fills"] == 0  # T = 40
    assert rows["1"]["kept_fills"] > 0


def test_decomposition_by_width(base):
    _, report = base
    for w in (1, 2, 4, 8):
        i = get(report, "DECOMP", f"w={w}")
        assert i.status == "info"
        spread, adverse = i.detail["spread"]["estimate"], i.detail["adverse"]["estimate"]
        assert i.detail["total"]["estimate"] == pytest.approx(spread + adverse)
        assert i.detail["total"]["estimate"] == pytest.approx(EDGES_OK[w], abs=1e-9)


def test_mk1_mk2_market_edge_by_seat_and_position(base):
    _, report = base
    for label in ("H", "T"):
        for seat in range(4):
            assert get(report, "MK1", f"{label} seat {seat}").status == "info"
            assert get(report, "MK2", f"{label} seat {seat}").status == "info"
    for unit in ("spread", "depth", "trades"):
        assert get(report, "MARKET-T", unit).status == "info"
    assert get(report, "MARKET-T", "spread").estimate == pytest.approx(4.0)
    assert get(report, "MARKET-T", "depth").estimate == pytest.approx(20.0)
    for seat in range(4):
        assert get(report, "SEAT-EDGE", f"seat {seat}").estimate == pytest.approx(2.0)
    assert len([i for i in report.items if i.id == "H-POSITION"]) == 16


def test_reported_items_are_never_gated(base):
    _, report = base
    reported = {
        "REF-V", "REF-V-LEVEL", "INF-DRIFT", "MARKOUT", "DECOMP", "MK1", "MK2", "MARKET-T",
        "SEAT-EDGE", "H-POSITION", "OOS-G",
    }  # fmt: skip
    seen = set()
    for i in report.items:
        if i.id in reported:
            seen.add(i.id)
            assert not i.gated and i.status in ("info", "unevaluable")
    assert seen == reported


# --------------------------------------------------------------------------------------
# Verdict wording
# --------------------------------------------------------------------------------------


def test_verdict_words():
    def mk(status, gated=True):
        return sn.Item("X", "c", "s", "t", status, gated)

    assert sn.verdict_word(mk("pass")) == "PASS"
    assert sn.verdict_word(mk("fail")) == "FAIL"
    assert sn.verdict_word(mk("unevaluable")) == "FAIL (unevaluable)"
    assert sn.verdict_word(mk("flagged")) == "FLAGGED (replication required)"
    assert sn.verdict_word(mk("info", False)) == "info"
    # a reported-only item that cannot be evaluated never shows a pass or fail word
    assert sn.verdict_word(mk("unevaluable", False)) == "info (not evaluable)"


def test_void_ids_are_exactly_the_bug_class():
    assert sn.VOID_IDS == {"CONS", "CONS-T", "BOOK", "MK4", "CAP", "INF-PX", "PAR", "ACCT"}


# --------------------------------------------------------------------------------------
# Explore: integrity and POP-T only
# --------------------------------------------------------------------------------------


def test_explore_gate_only_functions_are_unreachable(tmp_path, monkeypatch, capsys):
    manifest = explore_world(tmp_path)

    def boom(*_a, **_k):
        raise AssertionError("explore reached a gate-only function")

    for name in sn.GATE_ONLY_FUNCTIONS:
        assert hasattr(sn, name), name
        monkeypatch.setattr(sn, name, boom)
    for name in ("markout_parts", "post_fill_move", "ref_markout_parts", "decomposition_parts"):
        assert hasattr(pm, name), name
        monkeypatch.setattr(pm, name, boom)
    for name in ("maker_stats_agent", "check_mk2_agent"):
        monkeypatch.setattr(pr, name, boom)
    assert sn.main(["explore", "--manifest", str(manifest)], settings=SET) == 0
    out = capsys.readouterr().out
    for word in ("WC-", "SEAT", "TUNE-CONF", "LOOK", "MARKOUT", "markout", "REF-V", "DECOMP"):
        assert word not in out, word


def test_explore_items_are_integrity_and_pop_only(tmp_path):
    report = sn.run_explore(sn.load_manifest(explore_world(tmp_path)), SET)
    ids = {i.id for i in report.items}
    assert ids == {"CONS", "BOOK", "MK4", "CAP", "INF-PX", "PAR", "ACCT", *POP_IDS}
    assert {i.config for i in report.items if i.id in POP_IDS} == {"T"}
    assert report.mode == "explore"
    assert all(i.status == "pass" for i in report.items)


def test_explore_prints_acct_as_pass_fail_counts_only(tmp_path):
    def tweak(label, seed, data, trades, rows, parents):
        if label == "H" and seed == EXPLORE_SEEDS[0]:
            rows[5]["edge_fund"] += 3.0

    report = sn.run_explore(sn.load_manifest(explore_world(tmp_path, tweak=tweak)), SET)
    acct = get(report, "ACCT", config="H")
    assert acct.status == "fail"
    assert acct.detail == {} and acct.estimate is None
    assert acct.note == f"{len(EXPLORE_SEEDS) - 1} seeds pass, 1 fail"
    assert get(report, "ACCT", config="T").note == f"{len(EXPLORE_SEEDS)} seeds pass, 0 fail"
    assert "edge_fund" not in sn.render_markdown(report)


def test_explore_refuses_gate_seeds_and_extra_labels(tmp_path):
    gate = build_world(tmp_path / "g")
    doc = json.loads(gate.read_text())
    doc["configs"] = {k: doc["configs"][k] for k in ("T", "H", "H-r1", "H-r2", "H-r3")}
    gate.write_text(json.dumps(doc))
    with pytest.raises(sn.SeedRangeError):
        sn.run_explore(sn.load_manifest(gate), SET)
    ex = explore_world(tmp_path / "e")
    extra = json.loads(ex.read_text())
    extra["configs"]["F1"] = extra["configs"]["T"]
    ex.write_text(json.dumps(extra))
    with pytest.raises(InputError, match="F1"):
        sn.run_explore(sn.load_manifest(ex), SET)


# --------------------------------------------------------------------------------------
# Command line and output files
# --------------------------------------------------------------------------------------


def test_cli_gate_writes_markdown_and_json(base, tmp_path, capsys):
    manifest, _ = base
    out = tmp_path / "report"
    code = sn.main(
        ["gate", "--manifest", str(manifest), "--attempt", "1", "--out", str(out)], settings=SET
    )
    assert code == 0
    md = Path(str(out) + ".md").read_text(encoding="utf-8")
    assert "GATE: PASS" in md and "WC-FILLS" in md
    text = Path(str(out) + ".json").read_text(encoding="utf-8")
    doc = json.loads(text)
    assert doc["verdict"] == "PASS"
    assert any(i["id"] == "TUNE-CONF" for i in doc["items"])
    assert "NaN" not in text
    assert "GATE: PASS" in capsys.readouterr().out


def test_cli_exit_codes(tmp_path, capsys):
    manifest = build_world(tmp_path / "f", h_fills={1: 30, 2: 30, 4: 30, 8: 30})
    assert sn.main(["gate", "--manifest", str(manifest)], settings=SET) == 1
    assert sn.main(["gate", "--manifest", str(tmp_path / "missing.json")], settings=SET) == 2
    assert sn.main(["gate", "--manifest", str(manifest)], settings=sn.REAL) == 2  # seed guard
    assert "error" in capsys.readouterr().err


def test_cli_replication_directories(tmp_path):
    gate = build_world(tmp_path / "g", t_kw={"leak": (2,)})
    ex = dirs_of(explore_world(tmp_path / "e", t_kw={"leak": (2,)}))
    argv = ["gate", "--manifest", str(gate), "--replicate-t", ex["T"], "--replicate-h", ex["H"]]
    assert sn.main(argv, settings=SET) == 1  # replicated: void


def test_unevaluable_item_is_a_failure_in_the_output(tmp_path):
    manifest = build_world(tmp_path, h_fills={1: 60, 2: 0, 4: 15, 8: 8})
    report = sn.run_gate(sn.load_manifest(manifest), SET)
    md = sn.render_markdown(report)
    row = next(
        line for line in md.splitlines() if line.startswith("| WC-MARKOUT") and "w=2" in line
    )
    assert "FAIL (unevaluable)" in row
    assert "PASS" not in row


# --------------------------------------------------------------------------------------
# Advisor review 5
# --------------------------------------------------------------------------------------


def test_replicate_requires_exactly_the_exploration_seeds(tmp_path):
    dirs = dirs_of(explore_world(tmp_path))
    flag = sn.Flag("LOOK", "T", 2, "above", (4, 4, 4, 4))
    with pytest.raises(sn.SeedRangeError):  # REAL: exactly 501..600, this has 12
        sn.replicate(flag, dirs, sn.REAL, hashes=HASHES)
    shutil.rmtree(Path(dirs["T"]) / f"seed_{EXPLORE_SEEDS[-1]}")
    with pytest.raises(sn.SeedRangeError):  # override: exactly settings.explore_seeds
        sn.replicate(flag, dirs, SET, hashes=HASHES)


def test_seed_guard_refuses_1_to_999_for_gate_and_gate_blocks_for_explore_even_overridden():
    low = sn.Settings(gate_seeds=tuple(range(901, 906)), explore_seeds=tuple(range(901, 906)))
    with pytest.raises(sn.SeedRangeError):
        sn.check_seed_guard("gate", range(901, 906), low)
    sn.check_seed_guard("explore", range(901, 906), low)  # plumbing seeds may be explored
    high = sn.Settings(
        gate_seeds=tuple(range(50_300, 50_305)), explore_seeds=tuple(range(50_300, 50_305))
    )
    sn.check_seed_guard("gate", range(50_300, 50_305), high)
    for seeds in (range(50_300, 50_305), [50_000], [50_999]):
        over = sn.Settings(gate_seeds=tuple(seeds), explore_seeds=tuple(seeds))
        with pytest.raises(sn.SeedRangeError):
            sn.check_seed_guard("explore", seeds, over)
    for seed in (1, 500, 999):
        edge = sn.Settings(gate_seeds=(seed,), explore_seeds=(seed,))
        with pytest.raises(sn.SeedRangeError):
            sn.check_seed_guard("gate", [seed], edge)


def test_wc_markout_numerator_is_the_runner_edge_fund(tmp_path):
    def tweak(label, seed, data, trades, rows, parents):
        if label in ("H", "H-r1", "H-r2", "H-r3"):
            for i, seat in enumerate(data.meta["config"]["seats"][4:]):
                if seat["half_spread_ticks"] == 1:
                    rows[5 + i]["edge_fund"] *= 2  # the runner says twice the Python edge

    report = sn.run_gate(sn.load_manifest(build_world(tmp_path, tweak=tweak)), SET)
    for w in (2, 4, 8):
        i = get(report, "WC-MARKOUT", f"w={w}")
        assert i.estimate == pytest.approx(2 * EDGES_OK[1] - EDGES_OK[w])


def test_unevaluable_replication_leaves_the_flag_pending(tmp_path):
    # T has no volume at all in the exploration data: every SEAT unit is excluded
    gate = build_world(tmp_path / "gate", t_counts=lambda seed: [51, 49, 50, 50])
    ex = explore_world(tmp_path / "ex", t_counts=lambda seed: [0, 0, 0, 0])
    report = sn.run_gate(sn.load_manifest(gate), SET, replication_dirs=dirs_of(ex))
    item = get(report, "SEAT", "seat 0")
    assert item.status == "flagged" and item.replicated is None
    assert "replication unevaluable" in item.note
    assert report.verdict == "INCOMPLETE (replication required)"


def test_apply_replication_unevaluable_directly(tmp_path):
    report = sn.run_gate(sn.load_manifest(build_world(tmp_path, t_kw={"leak": (2,)})), SET)
    item = get(report, "LOOK", "T seat 2")
    nan = math.nan
    rep = sn.Replication(item.flag, pm.Boot(nan, nan, nan, 0.95, 10, 0, True), False, 12)
    sn.apply_replication(item, rep)
    assert item.status == "flagged" and item.replicated is None
    assert "replication unevaluable" in item.note
    assert sn.decide(report.items)[0] == "INCOMPLETE (replication required)"


def test_replicate_checks_the_config_hash_and_mk4(tmp_path):
    flag = sn.Flag("LOOK", "T", 2, "above", (4, 4, 4, 4))
    dirs = dirs_of(explore_world(tmp_path / "a"))
    with pytest.raises(InputError, match="hash"):
        sn.replicate(flag, dirs, SET, hashes={"T": "other", "H": "hash-H"})

    def bad_stats(label, seed, data, trades, rows, parents):
        if label == "T" and seed == EXPLORE_SEEDS[3]:
            data.meta["stats"]["rejected_orders"] = 1

    dirs = dirs_of(explore_world(tmp_path / "b", tweak=bad_stats))
    with pytest.raises(InputError, match="MK4"):
        sn.replicate(flag, dirs, SET, hashes=HASHES)


def test_replicated_flag_wording_is_not_bug(tmp_path):
    report = gate_with_replication(tmp_path, {"t_kw": {"leak": (2,)}}, {"t_kw": {"leak": (2,)}})
    assert report.verdict == "VOID"
    text = sn.render_text(report)
    assert "flag replicated on 501-600: Phase 4a stops and goes to the user" in text
    assert "bug" not in text


def test_manifest_must_match_the_tuned_w_star_and_grid(tmp_path):
    assert sn.W_STAR_TUNED == 16 and sn.GRID_IN_USE == sn.GRID
    manifest = build_world(tmp_path)  # w_star 4
    with pytest.raises(InputError, match="w_star"):
        sn.run_gate(sn.load_manifest(manifest), dataclasses.replace(SET, w_star=16))
    with pytest.raises(InputError, match="grid"):
        sn.run_gate(sn.load_manifest(manifest), dataclasses.replace(SET, grid=(1, 2, 3, 4)))
    ex = explore_world(tmp_path / "e")
    with pytest.raises(InputError, match="w_star"):
        sn.run_explore(sn.load_manifest(ex), dataclasses.replace(SET, w_star=16))


def test_gate_requires_the_committed_config_in_the_manifest(tmp_path):
    manifest = build_world(tmp_path)
    edit_manifest(manifest, lambda d: d["configs"]["T"].pop("config"))
    with pytest.raises(InputError, match="config"):
        sn.run_gate(sn.load_manifest(manifest), SET)


def test_explore_does_not_read_the_first_maker_edge(tmp_path):
    manifest = build_world(tmp_path)
    scan = sn.lh._scan(dirs_of(manifest)["T"])
    assert sn.reduce_full("T", scan, SET, gate=False, keep_thin=False).first_edge.size == 0
    assert sn.reduce_full("T", scan, SET, gate=True, keep_thin=False).first_edge.size == N


def test_summary_steps_must_match_run_meta_steps_completed(tmp_path):
    def full(label, seed, data, trades, rows, parents):
        if label == "H" and seed == GATE_SEEDS[0]:
            rows[5]["steps"] = T - 1

    with pytest.raises(InputError, match="steps_completed"):
        sn.run_gate(sn.load_manifest(build_world(tmp_path / "a", tweak=full)), SET)

    def summary(label, seed, data, trades, rows, parents):
        if label == "TC(1)" and seed == GATE_SEEDS[0]:
            rows[5]["steps"] = T - 1

    with pytest.raises(InputError, match="steps_completed"):
        sn.run_gate(sn.load_manifest(build_world(tmp_path / "b", tweak=summary)), SET)


def test_unexpected_exception_exits_3(tmp_path, monkeypatch, capsys):
    manifest = build_world(tmp_path)

    def boom(*a, **k):
        raise RuntimeError("kaboom")

    monkeypatch.setattr(sn, "run_gate", boom)
    assert sn.main(["gate", "--manifest", str(manifest)], settings=SET) == 3
    assert "kaboom" in capsys.readouterr().err


# --------------------------------------------------------------------------------------
# The synthetic fixtures have the runner's file shapes
# --------------------------------------------------------------------------------------

HEADERS = Path(__file__).parent / "runner_headers.json"


def _first_line(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()[0].split(",")


def shapes_of(summary_dir: Path, seed_dir: Path) -> dict:
    meta = json.loads((seed_dir / "run_meta.json").read_text(encoding="utf-8"))
    return {
        "market.csv": _first_line(seed_dir / "market.csv"),
        "agents.csv": _first_line(seed_dir / "agents.csv"),
        "trades.csv": _first_line(seed_dir / "trades.csv"),
        "parents.csv": _first_line(seed_dir / "parents.csv"),
        "summary.csv": _first_line(summary_dir / "summary.csv"),
        "run_meta_keys": list(meta),
        "run_meta_config_keys": list(meta["config"]),
        "run_meta_stats_keys": list(meta["stats"]),
    }


def test_fixture_headers_and_meta_keys_equal_the_real_runner_reference(tmp_path):
    manifest = build_world(tmp_path, labels=["T"], seeds=GATE_SEEDS[:1])
    d = Path(dirs_of(manifest)["T"])
    mine = shapes_of(d, d / f"seed_{GATE_SEEDS[0]}")
    reference = json.loads(HEADERS.read_text(encoding="utf-8"))
    assert mine == reference


def test_reference_headers_match_a_fresh_runner_output_when_built(tmp_path):
    import subprocess

    from test_phase4a_configs import find_runner

    runner = find_runner()
    if runner is None:
        pytest.skip("no built runner")
    cfg = pc.write_config(pc.T(4), tmp_path / "t.json")
    out = tmp_path / "run"
    done = subprocess.run(
        [str(runner), "--config", str(cfg), "--seed", "901", "--steps", "50", "--out", str(out)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    real = shapes_of(out, out / "seed_901")
    assert real == json.loads(HEADERS.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------------------
# Damaged input is refused, never analysed
# --------------------------------------------------------------------------------------


def test_replication_refuses_a_truncated_trade_log(tmp_path):
    dirs = dirs_of(explore_world(tmp_path, t_kw={"leak": (2,)}))
    for path in Path(dirs["T"]).glob("seed_*/trades.csv"):
        header = path.read_text(encoding="utf-8").splitlines()[0]
        path.write_text(header + "\n", encoding="utf-8")
    with pytest.raises(InputError, match="trades"):
        sn.replicate(sn.Flag("LOOK", "T", 2, "above", (4, 4, 4, 4)), dirs, SET, hashes=HASHES)


def drop_account_1(target):
    def tweak(label, seed, data, trades, rows, parents):
        if label == target and seed == GATE_SEEDS[0]:
            del rows[1]  # zero balances and zero accounting terms: every sum stays 0

    return tweak


@pytest.mark.parametrize("label", ["H", "TC(1)"])
def test_a_summary_without_every_account_is_refused(tmp_path, label):
    manifest = build_world(tmp_path, tweak=drop_account_1(label))
    with pytest.raises(InputError, match="accounts"):
        sn.run_gate(sn.load_manifest(manifest), SET)


def write_text_summary(tmp_path: Path, header: str, row: str) -> Path:
    (tmp_path / "summary.csv").write_text(f"{header}\n{row}\n", encoding="utf-8")
    return tmp_path


def summary_line(**override) -> str:
    cells = dict.fromkeys(SUMMARY_HEADER.split(","), "0")
    cells["status"] = "running"
    cells.update(override)
    return ",".join(cells.values())


@pytest.mark.parametrize(
    "column",
    ["seed", "agent", "final_inventory", "final_cash", "final_pnl_fund", "edge_fund",
     "inventory_fund", "volume", "steps", "mean_sq_inventory"],
)  # fmt: skip
@pytest.mark.parametrize("bad", ["inf", "-inf", "nan"])
def test_read_summary_refuses_nonfinite_fields(tmp_path, column, bad):
    d = write_text_summary(tmp_path, SUMMARY_HEADER, summary_line(**{column: bad}))
    with pytest.raises(InputError, match=column):
        sn.read_summary(d)


def test_read_summary_refuses_a_short_row_and_a_missing_steps_column(tmp_path):
    short = summary_line().rsplit(",", 4)[0]
    with pytest.raises(InputError, match="summary.csv"):
        sn.read_summary(write_text_summary(tmp_path, SUMMARY_HEADER, short))
    header = SUMMARY_HEADER.replace("steps,", "")
    with pytest.raises(InputError, match="steps"):
        sn.read_summary(write_text_summary(tmp_path, header, summary_line().replace("0,", "", 1)))
