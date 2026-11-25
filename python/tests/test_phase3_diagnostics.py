"""Tests for equilibrium_analysis.phase3_diagnostics (diagnostics D1 and D3).

Synthetic data only; every expected number is worked out in the comments. The small
``Settings`` (T = 20, window steps 3-20) exist only so the tests run on tiny inputs; the
command line always uses ``REAL``.
"""

from __future__ import annotations

import ast
import json
import math
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from equilibrium_analysis import phase2_sanity as ps
from equilibrium_analysis import phase3_diagnostics as d
from equilibrium_analysis import phase3_sanity as p3
from equilibrium_analysis.phase2_sanity import MARKET_HEADER

SMALL = p3.Settings(steps=20, window_a=(3, 8), window_b=(13, 18), window_full=(3, 20))

MAKER = {"type": "fixed_spread_maker", "half_spread_ticks": 2, "quote_qty": 10}


def informed(lag):
    return {
        "type": "informed_trader",
        "entry_threshold_ticks": 3.0,
        "exit_threshold_ticks": 1.0,
        "inventory_cap": 1000,
        "order_qty": 20,
        "lag_steps": lag,
    }


INST = {
    "type": "institutional_trader",
    "parent_qty": 10,
    "duration_steps": 4,
    "slices": 2,
    "gap_steps": 2,
    "limit_offset_ticks": 2.0,
}
SEATS_F = [MAKER, informed(0), informed(5), informed(20), INST]  # accounts 1..5
BOOM = "BOOM"


def write_seed(
    root: Path,
    seed: int,
    *,
    T: int = 20,
    stressed=(),
    missing: dict[int, str] | None = None,  # step -> "ask" | "bid" | "both"
    inf_final=(0, 0, 0),
    v_t: float = 100.0,
    opening: float = 100.0,
    trades=(),  # (step, aggressor, resting, incoming)
    commit: str = "abc",
    seats=SEATS_F,
    sentinel: bool = False,
    config_hash: str = "h",
) -> Path:
    missing = missing or {}
    dd = root / f"seed_{seed}"
    dd.mkdir(parents=True)
    meta = {
        "seed": seed,
        "steps_requested": T,
        "steps_completed": T,
        "status": "completed",
        "config": {
            "run": {"seed": seed, "steps": T},
            "market": {"opening_price_ticks": opening},
            "noise": {"arrival_rate": 2.0},
            "seats": [dict(s) for s in seats],
        },
        "config_hash": config_hash,
        "git_commit": commit,
        "seats": [{"agent": i + 1, "type": s["type"]} for i, s in enumerate(seats)],
        "stats": {"trades": 0, "rejected_orders": 0, "rejected_cancels": 0, "maker_marketable": 0},
    }
    (dd / "run_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    lines = [",".join(MARKET_HEADER)]
    for t in range(1, T + 1):
        side = missing.get(t)
        bid = "" if side in ("bid", "both") else "98"
        ask = "" if side in ("ask", "both") else "102"
        regime = "stressed" if t in stressed else "quiet"
        cells = {c: "0" for c in MARKET_HEADER}
        cells.update(
            step=str(t),
            fundamental=repr(v_t),
            regime=regime,
            best_bid=bid,
            best_ask=ask,
        )
        lines.append(",".join(cells[c] for c in MARKET_HEADER))
    (dd / "market.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")

    n_acc = 1 + len(seats)
    inf_ids = [i + 1 for i, s in enumerate(seats) if s["type"] == "informed_trader"]
    lines = [",".join(ps.AGENTS_HEADER)]
    for t in range(1, T + 1):
        for a in range(n_acc):
            if a in inf_ids:
                inv = inf_final[inf_ids.index(a)] if t == T else 0
                row = [t, a, inv, 0, "0.0", "0.0", 0, 0]
            elif sentinel:
                row = [t, a, BOOM, BOOM, BOOM, BOOM, BOOM, BOOM]
            else:
                row = [t, a, 7, 7, "7.0", "7.0", 7, 7]
            lines.append(",".join(str(c) for c in row))
    (dd / "agents.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")

    lines = [",".join(p3.TRADES_HEADER)]
    k = 0
    for step, aggressor, resting, incoming in trades:
        k += 1
        relevant = incoming in inf_ids or any(
            s["type"] == "institutional_trader" and i + 1 == incoming for i, s in enumerate(seats)
        )
        if sentinel and not relevant:
            lines.append(f"{step},{k},{BOOM},{BOOM},{BOOM},{BOOM},{incoming}")
        else:
            lines.append(f"{step},{k},100,5,{aggressor},{resting},{incoming}")
    (dd / "trades.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (dd / "parents.csv").write_text(",".join(p3.PARENTS_HEADER) + "\n", encoding="utf-8")
    return dd


# Account ids: 1 maker, 2/3/4 informed, 5 institutional.
D1_A = dict(
    stressed={5, 6, 7, 8, 15},
    missing={
        2: "ask",
        3: "ask",
        4: "ask",
        5: "bid",
        6: "both",
        7: "bid",
        10: "bid",
        15: "both",
        16: "ask",
    },
    trades=[
        (2, "buy", 1, 2),  # outside the window: ignored
        (3, "buy", 1, 2),  # informed BUY, ask missing -> take
        (4, "sell", 1, 3),  # informed SELL, ask missing -> wrong side
        (4, "buy", 3, 1),  # maker incoming: never counted
        (5, "sell", 1, 3),  # informed SELL, bid missing -> take
        (6, "buy", 1, 5),  # institutional only, both missing -> not informed
        (7, "buy", 1, 2),  # informed BUY, bid missing -> wrong side
        (10, "sell", 1, 4),  # informed SELL, bid missing -> take
        (15, "buy", 1, 3),  # both missing, informed BUY -> take
    ],
)
# Window steps 3-20 (18 steps): stressed {5,6,7,8,15} = 5, quiet 13.
# One-sided: quiet 3,4,10,16 (4); stressed 5,6,7,15 (4). Takes: quiet 3,10 (2); stressed 5,15 (2).
# Runs: [3..7] = 5, [10] = 1, [15,16] = 2.
D1_B = dict(v_t=110.0, missing={3: "ask"})  # one quiet one-sided step, no trade
# D3 needs V_T - V_0 to vary, so a single-seed D1 case gets this filler seed: 18 quiet steps,
# nothing one-sided.
FILL = dict(v_t=110.0)


def make_batch(root: Path, specs: list[dict], first_seed: int = 401) -> Path:
    root.mkdir(parents=True)
    for i, spec in enumerate(specs):
        write_seed(root, first_seed + i, **spec)
    return root


# --------------------------------------------------------------------------------------
# D1
# --------------------------------------------------------------------------------------


def analyze(path: Path, label: str = "X"):
    return d.analyze_batch(label, d.scan_batch(path), SMALL)


def analyze_d1(path_root: Path, specs: list[dict]):
    return analyze(make_batch(path_root, [*specs, FILL])).d1


def test_d1_single_seed_counts(tmp_path):
    res = analyze_d1(tmp_path / "b", [D1_A])
    q, s = res.regimes["quiet"], res.regimes["stressed"]
    assert (q.steps, q.one_sided, q.takes) == (13 + 18, 4, 2)
    assert (s.steps, s.one_sided, s.takes) == (5, 4, 2)
    assert q.rate == pytest.approx(4 / 31)
    assert s.rate == pytest.approx(4 / 5)
    assert res.take_share == pytest.approx(0.5)
    assert res.both_missing == 2
    assert res.runs == [5, 1, 2]


def test_d1_regime_split_and_pooling_over_seeds(tmp_path):
    res = analyze(make_batch(tmp_path / "b", [D1_A, D1_B])).d1
    q, s = res.regimes["quiet"], res.regimes["stressed"]
    assert (q.steps, q.one_sided, q.takes) == (31, 5, 2)
    assert (s.steps, s.one_sided, s.takes) == (5, 4, 2)
    assert res.take_share == pytest.approx(4 / 9)
    assert sorted(res.runs) == [1, 1, 2, 5]
    # runs: mean 9/4, median 1.5, p90 by linear interpolation of [1,1,2,5]: 2 + 0.7 * 3 = 4.1
    assert res.run_mean == pytest.approx(2.25)
    assert res.run_median == pytest.approx(1.5)
    assert res.run_p90 == pytest.approx(4.1)
    assert res.run_max == 5


def test_d1_take_attribution_both_sides(tmp_path):
    # ask missing + informed buy: take; bid missing + informed sell: take
    # ask missing + informed sell, bid missing + informed buy: not a take
    spec = dict(
        missing={3: "ask", 5: "ask", 7: "bid", 9: "bid"},
        trades=[(3, "buy", 1, 2), (5, "sell", 1, 2), (7, "sell", 1, 3), (9, "buy", 1, 4)],
    )
    res = analyze_d1(tmp_path / "b", [spec])
    assert res.regimes["quiet"].one_sided == 4
    assert res.regimes["quiet"].takes == 2
    assert res.runs == [1, 1, 1, 1]


def test_d1_both_sides_missing_is_one_sided_and_counted(tmp_path):
    spec = dict(missing={4: "both", 5: "both", 9: "both"}, trades=[(9, "sell", 1, 2)])
    res = analyze_d1(tmp_path / "b", [spec])
    assert res.regimes["quiet"].one_sided == 3
    assert res.both_missing == 3
    assert res.runs == [2, 1]
    # step 9: both sides missing and an informed SELL (bid side emptied) -> a take; 4, 5 none
    assert res.regimes["quiet"].takes == 1


def test_d1_burn_in_excluded(tmp_path):
    spec = dict(missing={1: "ask", 2: "both"}, trades=[(1, "buy", 1, 2)])
    res = analyze_d1(tmp_path / "b", [spec])
    assert res.regimes["quiet"].one_sided == 0
    assert res.regimes["quiet"].steps == 36
    assert math.isnan(res.take_share)
    assert res.runs == []
    assert math.isnan(res.run_mean)


def test_d1_run_split_by_a_two_sided_step(tmp_path):
    spec = dict(missing={3: "ask", 4: "ask", 6: "ask", 7: "ask", 8: "ask", 20: "ask"})
    res = analyze_d1(tmp_path / "b", [spec])
    assert res.runs == [2, 3, 1]


def test_d1_runs_do_not_span_seeds(tmp_path):
    a = dict(missing={20: "ask"})
    b = dict(missing={3: "ask"})
    res = analyze_d1(tmp_path / "b", [a, b])
    assert res.runs == [1, 1]


def test_informed_seat_is_found_by_config_type(tmp_path):
    # seats reordered: informed accounts are 1, 3, 4; maker 2; institutional 5
    seats = [informed(0), MAKER, informed(5), informed(20), INST]
    spec = dict(
        seats=seats,
        missing={3: "ask", 4: "ask"},
        trades=[(3, "buy", 2, 1), (4, "buy", 1, 2)],  # step 4: incoming is the maker
    )
    res = analyze_d1(tmp_path / "b", [spec])
    assert res.regimes["quiet"].takes == 1


# --------------------------------------------------------------------------------------
# D3
# --------------------------------------------------------------------------------------

# V_0 = 100; V_T = 90, 100, 110, 120 -> X = -10, 0, 10, 20; Y = -8, 3, 12, 17.
# means 5 and 6; Sxy = 420, Sxx = 500, Syy = 362: slope .84, intercept 1.8,
# R^2 = 420^2 / (500 * 362) = 176400 / 181000, sd(X) = sqrt(500 / 3) (ddof 1).
D3_SPECS = [
    dict(v_t=90.0, inf_final=(-3, -3, -2)),
    dict(v_t=100.0, inf_final=(1, 1, 1)),
    dict(v_t=110.0, inf_final=(5, 4, 3)),
    dict(v_t=120.0, inf_final=(10, 5, 2)),
]


def test_d3_ols_and_q95(tmp_path):
    res = analyze(make_batch(tmp_path / "b", D3_SPECS)).d3
    assert res.n == 4
    assert res.slope == pytest.approx(0.84)
    assert res.intercept == pytest.approx(1.8)
    assert res.r2 == pytest.approx(176400 / 181000)
    q10 = 0.84 * 1.96 * math.sqrt(500 / 3)
    assert res.q95_10k == pytest.approx(q10)
    assert res.q95_50k == pytest.approx(q10 * math.sqrt(5))


def test_d3_negative_slope_uses_absolute_value(tmp_path):
    specs = [dict(v_t=100.0 + x, inf_final=(-x, 0, 0)) for x in (-10, 0, 10, 20)]
    res = analyze(make_batch(tmp_path / "b", specs)).d3
    assert res.slope == pytest.approx(-1.0)
    assert res.r2 == pytest.approx(1.0)
    assert res.q95_10k == pytest.approx(1.96 * math.sqrt(500 / 3))


def test_d3_uses_opening_price_from_config(tmp_path):
    specs = [dict(v_t=210.0 + x, opening=200.0, inf_final=(x, 0, 0)) for x in (0, 10, 20)]
    res = analyze(make_batch(tmp_path / "b", specs)).d3
    assert res.slope == pytest.approx(1.0)
    assert res.intercept == pytest.approx(-10.0)


def test_d3_constant_x_is_an_input_error(tmp_path):
    specs = [dict(v_t=100.0, inf_final=(i, 0, 0)) for i in range(3)]
    with pytest.raises(d.InputError):
        analyze(make_batch(tmp_path / "b", specs))


# --------------------------------------------------------------------------------------
# Stop rule
# --------------------------------------------------------------------------------------


def test_stop_rule_boundary_exactly_half_does_not_fire():
    assert d.stop_rule([0.4, 0.4, 0.6, 0.6]) == (2, False)
    assert d.stop_rule([0.4, 0.4, 0.4, 0.6]) == (3, True)
    assert d.stop_rule([0.4, 0.6]) == (1, False)
    assert d.stop_rule([0.4]) == (1, True)


def test_stop_rule_thirteen_batches_and_strict_threshold():
    assert d.stop_rule([0.1] * 6 + [0.9] * 7) == (6, False)
    assert d.stop_rule([0.1] * 7 + [0.9] * 6) == (7, True)
    # 0.50 itself is not below 0.50; an undefined share (no one-sided step) is not counted
    assert d.stop_rule([0.5, 0.5, math.nan]) == (0, False)


# --------------------------------------------------------------------------------------
# Input checks and the CLI
# --------------------------------------------------------------------------------------


def run_cli(tmp_path, specs_by_label, capsys, extra=(), first_seed=401):
    args = []
    for label, specs in specs_by_label.items():
        path = make_batch(tmp_path / label, specs, first_seed)
        args += ["--batch", f"{label}={path}"]
    code = d.main([*args, *extra], settings=SMALL)
    return code, capsys.readouterr()


def test_cli_table_flags_and_stop_rule_at_the_boundary(tmp_path, capsys):
    out = tmp_path / "report.md"
    # g1: take share 0.5 (>= 0.5, counted 0); g2: no take at all (share 0 < 0.5, counted 1)
    code, cap = run_cli(
        tmp_path,
        {"g1": [D1_A, *D3_SPECS], "g2": [D1_B, *D3_SPECS]},
        capsys,
        ["--out", str(out)],
    )
    assert code == 0
    text = out.read_text(encoding="utf-8")
    assert text.strip() == cap.out.strip()
    assert "g1" in text and "g2" in text
    assert "1 of 2 batches" in text
    assert "STOP RULE DOES NOT FIRE" in text
    assert "STOP RULE FIRES" not in text


def test_cli_stop_rule_fires(tmp_path, capsys):
    code, cap = run_cli(tmp_path, {"g1": [D1_B, *D3_SPECS], "g2": [D1_B, *D3_SPECS]}, capsys)
    assert code == 0
    assert "2 of 2 batches" in cap.out
    assert "STOP RULE FIRES" in cap.out
    assert "STOP RULE DOES NOT FIRE" not in cap.out


def test_expectation_flags():
    ok = d.D1Result(
        regimes={
            "quiet": d.RegimeStats(100, 10, 8),
            "stressed": d.RegimeStats(50, 20, 15),
        },
        both_missing=0,
        runs=[1],
    )
    assert ok.take_share == pytest.approx(23 / 30)
    assert d.d1_expectations(ok) == (True, True)
    low = replace(ok, regimes={**ok.regimes, "stressed": d.RegimeStats(50, 20, 5)})
    assert d.d1_expectations(low) == (False, True)
    inverted = replace(ok, regimes={**ok.regimes, "stressed": d.RegimeStats(50, 2, 2)})
    assert d.d1_expectations(inverted) == (True, False)


def test_input_errors_exit_2(tmp_path, capsys):
    def code_for(specs, **kw):
        dd = tmp_path / f"c{len(list(tmp_path.iterdir()))}"
        make_batch(dd, specs, kw.get("first_seed", 401))
        return d.main(["--batch", f"x={dd}"], settings=SMALL)

    assert code_for(D3_SPECS) == 0
    assert code_for(D3_SPECS, first_seed=1000) == 2  # outside 401-999
    assert code_for(D3_SPECS, first_seed=398) == 2  # 398-401: seeds below 401
    assert code_for([dict(commit="abc-dirty", **s) for s in D3_SPECS]) == 2
    no_inst = [dict(seats=SEATS_F[:4], **s) for s in D3_SPECS]
    assert code_for(no_inst) == 2
    wrong = [dict(seats=[MAKER, informed(0), informed(5), INST], **s) for s in D3_SPECS]
    assert code_for(wrong) == 2
    err = capsys.readouterr().err
    assert "error:" in err


def test_cli_argument_errors_exit_2(tmp_path, capsys):
    path = make_batch(tmp_path / "b", D3_SPECS)
    assert d.main(["--batch", str(path)], settings=SMALL) == 2  # no LABEL=
    assert d.main(["--batch", f"a={path}", "--batch", f"a={path}"], settings=SMALL) == 2
    assert d.main(["--batch", f"a={tmp_path / 'missing'}"], settings=SMALL) == 2
    capsys.readouterr()


def test_mixed_hash_in_one_batch_is_rejected(tmp_path, capsys):
    specs = [dict(config_hash=f"h{i}", **s) for i, s in enumerate(D3_SPECS)]
    path = make_batch(tmp_path / "b", specs)
    assert d.main(["--batch", f"a={path}"], settings=SMALL) == 2
    capsys.readouterr()


# --------------------------------------------------------------------------------------
# Guard: no maker inventory, cash, PnL or fill count; trades only for informed/institutional
# --------------------------------------------------------------------------------------


def test_guard_sentinel_in_every_non_informed_account_and_trade(tmp_path, capsys):
    clean = make_batch(tmp_path / "clean", [D1_A, *D3_SPECS])
    trades = [*D1_A["trades"], (9, "buy", 3, 1), (10, "sell", 3, 0), (11, "buy", 2, 1)]
    dirty_specs = [
        dict(D1_A, sentinel=True, trades=trades),
        *[dict(s, sentinel=True) for s in D3_SPECS],
    ]
    dirty = make_batch(tmp_path / "dirty", dirty_specs)
    a = d.analyze_batch("c", d.scan_batch(clean), SMALL)
    b = d.analyze_batch("c", d.scan_batch(dirty), SMALL)
    assert a.d1 == b.d1
    assert a.d3 == b.d3
    # the sentinel rows are really there
    text = (dirty / "seed_401" / "agents.csv").read_text(encoding="utf-8")
    assert BOOM in text
    assert BOOM in (dirty / "seed_401" / "trades.csv").read_text(encoding="utf-8")
    assert d.main(["--batch", f"c={dirty}"], settings=SMALL) == 0
    capsys.readouterr()


def test_guard_no_maker_function_is_reached(monkeypatch, tmp_path, capsys):
    def boom(*_a, **_k):
        raise AssertionError("a diagnostic reached a maker or full-table function")

    for name in ("load_seed_dir", "maker_agent", "maker_half_spread_ticks", "decompose"):
        monkeypatch.setattr(ps, name, boom)
    for name in ("maker_stats", "summarize", "reduce_config", "evaluate_explore", "load_trades"):
        monkeypatch.setattr(p3, name, boom)
    path = make_batch(tmp_path / "b", [D1_A, *D3_SPECS])
    assert d.main(["--batch", f"a={path}"], settings=SMALL) == 0
    capsys.readouterr()


FORBIDDEN_NAMES = {
    "cash",
    "pnl_mid",
    "pnl_fund",
    "fills",
    "volume",
    "load_seed_dir",
    "load_batch",
    "maker_agent",
    "maker_stats",
    "MAKER_TYPE",
    "SeedData",
    "summarize",
}


def test_guard_module_source_never_names_maker_or_account_columns():
    source = Path(d.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    doc_nodes = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.FunctionDef | ast.ClassDef):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                doc_nodes.add(id(body[0].value))
    seen: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            seen.add(node.id)
        elif isinstance(node, ast.Attribute):
            seen.add(node.attr)
        elif isinstance(node, ast.alias):
            seen.add(node.name)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) not in doc_nodes:
                seen.add(node.value)
    assert not (seen & FORBIDDEN_NAMES), seen & FORBIDDEN_NAMES
    assert np  # numpy is the only third-party import used by the tests
