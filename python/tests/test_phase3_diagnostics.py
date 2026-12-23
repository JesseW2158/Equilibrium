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


def informed(lag, cap=1000):
    return {
        "type": "informed_trader",
        "entry_threshold_ticks": 3.0,
        "exit_threshold_ticks": 1.0,
        "inventory_cap": cap,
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
    sentinel: bool | str = False,  # True, or "fields": BOOM only in price, qty, resting agent
    config_hash: str = "h",
    ref_default: float | None = None,  # |ref - V| at every step (V = v_t); None: ref cell "0"
    ref_err: dict[int, float] | None = None,  # step -> |ref - V| overriding ref_default
    inv_path: dict[int, int] | None = None,  # step -> first informed seat's inventory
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
        if ref_default is not None:
            cells["reference_price"] = repr(v_t + (ref_err or {}).get(t, ref_default))
        lines.append(",".join(cells[c] for c in MARKET_HEADER))
    (dd / "market.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")

    n_acc = 1 + len(seats)
    inf_ids = [i + 1 for i, s in enumerate(seats) if s["type"] == "informed_trader"]
    lines = [",".join(ps.AGENTS_HEADER)]
    for t in range(1, T + 1):
        for a in range(n_acc):
            if a in inf_ids:
                inv = inf_final[inf_ids.index(a)] if t == T else 0
                if inv_path and a == inf_ids[0] and t in inv_path:
                    inv = inv_path[t]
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
        if sentinel == "fields":
            lines.append(f"{step},{k},{BOOM},{BOOM},{aggressor},{BOOM},{incoming}")
        elif sentinel and not relevant:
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
    assert code_for(D3_SPECS, first_seed=1000) == 2  # outside 401-900
    assert code_for(D3_SPECS, first_seed=901) == 2  # 901-999 are plumbing only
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


# --------------------------------------------------------------------------------------
# DX-1, DX-2, DX-3 (decisions.md, 2026-11-26: Phase 3 exit review)
# --------------------------------------------------------------------------------------

PON_SEATS = [MAKER, informed(0, cap=5)]  # accounts 1 maker, 2 informed (cap 5)
FIRST = 10


def gate_settings(n: int, *, first: int = FIRST) -> p3.Settings:
    return replace(SMALL, attempt_seeds=tuple(range(first, first + n)), n_resamples=200)


def pon_seed(**kw) -> dict:
    return dict(seats=PON_SEATS, **kw)


# Window full = steps 3-20 (18 steps), A = 3-8, B = 13-18. V = 100 throughout, so ref - V is
# the "err" below.
#  s0: never capped. err 2 everywhere, 1 on 13-18.     mean A 2, B 1        d = ln(1/2)
#  s1: never capped. err 4 everywhere.                  A 4, B 4             d = 0
#  s2: capped, inv 5 on 13-18. err 2, 8 on 13-18.        A 2, B 8             d = ln 4
#      cap share A 0/6, B 6/6.
#  s3: capped, inv -5 on 4,5. err 2, 6 on 4,5.           A (4*2+2*6)/6 = 10/3, B 2   d = ln 0.6
#      cap share A 2/6, B 0/6.
DX1_SPECS = [
    pon_seed(ref_default=2.0, ref_err={s: 1.0 for s in range(13, 19)}),
    pon_seed(ref_default=4.0),
    pon_seed(
        ref_default=2.0,
        ref_err={s: 8.0 for s in range(13, 19)},
        inv_path={s: 5 for s in range(13, 19)},
    ),
    pon_seed(ref_default=2.0, ref_err={4: 6.0, 5: 6.0}, inv_path={4: -5, 5: -5}),
]


def dx1(tmp_path, specs=DX1_SPECS, name="pon"):
    path = make_batch(tmp_path / name, specs, FIRST)
    return d.analyze_dx1(d.scan_batch(path), gate_settings(len(specs)))


def test_dx1_per_seed_cap_and_shares(tmp_path):
    res = dx1(tmp_path)
    assert [s.seed for s in res.seeds] == [10, 11, 12, 13]
    assert [s.capped for s in res.seeds] == [False, False, True, True]
    assert [s.cap_share_a for s in res.seeds] == pytest.approx([0, 0, 0, 2 / 6])
    assert [s.cap_share_b for s in res.seeds] == pytest.approx([0, 0, 1, 0])


def test_dx1_steps_outside_the_window_do_not_cap(tmp_path):
    # inventory at the cap only on steps 1 and 2 (burn-in): not capped
    spec = pon_seed(ref_default=2.0, inv_path={1: 5, 2: -5})
    res = dx1(tmp_path, [spec, *DX1_SPECS[1:]])
    assert res.seeds[0].capped is False


def test_dx1_anchor_d_by_group(tmp_path):
    res = dx1(tmp_path)
    assert (res.never.n, res.capped.n) == (2, 2)
    assert res.never.estimate == pytest.approx((math.log(0.5) + 0.0) / 2)
    assert res.capped.estimate == pytest.approx((math.log(4.0) + math.log(0.6)) / 2)
    for g in (res.never, res.capped):
        assert g.low <= g.estimate <= g.high


def test_dx1_bootstrap_is_the_phase3_percentile_bootstrap(tmp_path):
    res = dx1(tmp_path)
    ref = p3._boot_mean(np.array([math.log(0.5), 0.0]), gate_settings(4))
    assert (res.never.low, res.never.high) == (ref.low, ref.high)
    # two values: every resample mean lies in [ln 0.5, 0]
    assert res.never.high <= 0.0 + 1e-12


def test_dx1_err_at_cap_against_not_at_cap(tmp_path):
    res = dx1(tmp_path)
    # at cap: s2 6 steps x 8 = 48, s3 2 steps x 6 = 12 -> 60 / 8 steps = 7.5
    # not at cap: s0 12x2 + 6x1 = 30, s1 18x4 = 72, s2 12x2 = 24, s3 16x2 = 32 -> 158 / 64
    assert (res.at_cap_steps, res.off_cap_steps) == (8, 64)
    assert res.mean_err_at_cap == pytest.approx(7.5)
    assert res.mean_err_off_cap == pytest.approx(158 / 64)


def test_dx1_flags(tmp_path):
    res = dx1(tmp_path)
    assert res.never_upper_ok is True
    assert res.escalate is False
    # never-capped seeds with d = ln 2 = 0.69: CI upper end > 0.15 and ESCALATE
    bad = [pon_seed(ref_default=2.0, ref_err={s: 4.0 for s in range(13, 19)})] * 3
    res = dx1(tmp_path, bad, "bad")
    assert res.never.estimate == pytest.approx(math.log(2.0))
    assert res.never_upper_ok is False
    assert res.escalate is True
    assert res.capped.n == 0


def test_dx1_escalate_threshold_is_inclusive_at_0_4():
    assert d.dx1_escalate(0.4) is True
    assert d.dx1_escalate(0.3999) is False
    assert d.dx1_escalate(math.nan) is False


def test_dx1_markdown_has_tables_and_flags(tmp_path):
    text = d.render_dx1(dx1(tmp_path))
    assert "# DX-1" in text
    assert "ESCALATE: no" in text
    assert "upper end <= 0.15: yes" in text
    assert "| 12 | yes |" in text


# DX-2 ---------------------------------------------------------------------------------
# F layout: 0 noise, 1 maker, 2/3/4 informed, 5 institutional. Window steps 3-20.
DX2_SPEC = dict(
    stressed={5, 6},
    missing={3: "ask", 4: "bid", 5: "ask", 6: "both", 7: "bid", 8: "ask", 9: "ask"},
    trades=[
        (2, "buy", 1, 2),  # outside the window
        (3, "buy", 1, 0),  # ask missing: BUY by noise ...
        (3, "buy", 1, 2),  # ... then BUY by informed -> last buy: informed
        (3, "sell", 1, 5),  # later SELL does not count for a missing ask
        (4, "sell", 1, 3),  # bid missing: SELL by informed ...
        (4, "sell", 1, 5),  # ... then SELL by institutional -> institutional
        (4, "buy", 1, 2),  # later BUY does not count for a missing bid
        (5, "buy", 1, 0),  # stressed, ask missing -> noise
        (6, "sell", 1, 3),  # both missing: last trade of either side
        (6, "buy", 1, 0),  # -> noise
        (8, "sell", 1, 2),  # ask missing, only a SELL: none
        (9, "buy", 1, 1),  # maker incoming -> other
    ],
)
# one-sided quiet: 3 informed, 4 institutional, 7 none (no trade), 8 none, 9 other
# one-sided stressed: 5 noise, 6 noise


def dx2(tmp_path, specs=None, name="b"):
    specs = specs or [DX2_SPEC, FILL]
    path = make_batch(tmp_path / name, specs)
    return d.analyze_dx2("x", d.scan_batch(path), SMALL)


def test_dx2_attribution_by_regime(tmp_path):
    res = dx2(tmp_path)
    assert res.attribution["quiet"] == dict(noise=0, institutional=1, informed=1, none=2, other=1)
    assert res.attribution["stressed"] == dict(
        noise=2, institutional=0, informed=0, none=0, other=0
    )
    assert res.pooled == dict(noise=2, institutional=1, informed=1, none=2, other=1)
    assert sum(res.pooled.values()) == res.d1.one_sided == 7


def test_dx2_keeps_d1_unchanged(tmp_path):
    res = dx2(tmp_path)
    ref = analyze(make_batch(tmp_path / "again", [DX2_SPEC, FILL])).d1
    assert res.d1 == ref


def test_dx2_last_trade_is_by_file_order_within_the_step(tmp_path):
    spec = dict(
        missing={3: "ask"},
        trades=[(3, "buy", 1, 2), (3, "buy", 1, 5), (3, "buy", 1, 0)],
    )
    res = dx2(tmp_path, [spec, FILL])
    assert res.pooled == dict(noise=1, institutional=0, informed=0, none=0, other=0)


def test_dx2_markdown_shares(tmp_path):
    text = d.render_dx2([dx2(tmp_path)])
    assert "# DX-2" in text
    assert "| x | all | 7 |" in text
    assert "2 (0.2857)" in text  # noise and none: 2/7
    assert "1 (0.1429)" in text


# DX-3 ---------------------------------------------------------------------------------
# err 1000 on steps 1-2 (outside the window), V = 100. Window 3-20 (18 steps).
#  a: stressed 5,6,7 (err 6), others 2 -> quiet 2, stressed 6, all (15*2 + 18)/18 = 8/3
#  b: no stressed step, err 4 -> quiet 4, all 4 (skipped in stressed)
#  c: stressed 5,6 (err 9), others 3 -> quiet 3, stressed 9, all (16*3 + 18)/18 = 11/3
BURN = {1: 1000.0, 2: 1000.0}
DX3_SPECS = [
    dict(stressed={5, 6, 7}, ref_default=2.0, ref_err={**BURN, 5: 6.0, 6: 6.0, 7: 6.0}),
    dict(ref_default=4.0, ref_err=BURN),
    dict(stressed={5, 6}, ref_default=3.0, ref_err={**BURN, 5: 9.0, 6: 9.0}),
]


def dx3(tmp_path, specs=DX3_SPECS, name="f"):
    path = make_batch(tmp_path / name, specs, FIRST)
    return d.analyze_dx3(d.scan_batch(path), gate_settings(len(specs)))


def test_dx3_regime_means(tmp_path):
    res = dx3(tmp_path)
    assert (res.quiet.n, res.stressed.n, res.all.n) == (3, 2, 3)
    assert res.quiet.estimate == pytest.approx(3.0)
    assert res.stressed.estimate == pytest.approx(7.5)
    assert res.all.estimate == pytest.approx((8 / 3 + 4 + 11 / 3) / 3)
    for g in (res.quiet, res.stressed, res.all):
        assert g.low <= g.estimate <= g.high


def test_dx3_bootstrap_is_the_phase3_percentile_bootstrap(tmp_path):
    res = dx3(tmp_path)
    ref = p3._boot_mean(np.array([2.0, 4.0, 3.0]), gate_settings(3))
    assert (res.quiet.low, res.quiet.high) == (ref.low, ref.high)


def test_dx3_markdown(tmp_path):
    text = d.render_dx3(dx3(tmp_path))
    assert "# DX-3" in text
    assert "| stressed | 2 |" in text
    assert "| quiet | 3 |" in text


# CLI and input checks -----------------------------------------------------------------


def test_cli_dx1_dx2_dx3_write_markdown(tmp_path, capsys):
    pon = make_batch(tmp_path / "pon", DX1_SPECS, FIRST)
    out = tmp_path / "dx1.md"
    assert d.main(["dx1", "--pon", str(pon), "--out", str(out)], settings=gate_settings(4)) == 0
    assert out.read_text(encoding="utf-8").startswith("# DX-1")
    assert capsys.readouterr().out.startswith("# DX-1")

    f = make_batch(tmp_path / "f", DX3_SPECS, FIRST)
    out = tmp_path / "dx3.md"
    assert d.main(["dx3", "--f", str(f), "--out", str(out)], settings=gate_settings(3)) == 0
    assert out.read_text(encoding="utf-8").startswith("# DX-3")

    b = make_batch(tmp_path / "b", [DX2_SPEC, FILL])
    out = tmp_path / "dx2.md"
    assert d.main(["dx2", "--batch", f"b01={b}", "--out", str(out)], settings=SMALL) == 0
    assert out.read_text(encoding="utf-8").startswith("# DX-2")
    capsys.readouterr()


def test_cli_without_subcommand_still_runs_d1_d3(tmp_path, capsys):
    path = make_batch(tmp_path / "b", D3_SPECS)
    assert d.main(["--batch", f"a={path}"], settings=SMALL) == 0
    assert "# Phase 3 diagnostics D1 and D3" in capsys.readouterr().out


def test_dx1_dx3_input_checks(tmp_path, capsys):
    def code(cmd, flag, specs, settings, first=FIRST):
        path = make_batch(tmp_path / f"c{len(list(tmp_path.iterdir()))}", specs, first)
        return d.main([cmd, flag, str(path)], settings=settings)

    s4, s3 = gate_settings(4), gate_settings(3)
    assert code("dx1", "--pon", DX1_SPECS, s4) == 0
    assert code("dx1", "--pon", DX1_SPECS, s4, first=11) == 2  # not exactly the block
    assert code("dx1", "--pon", DX1_SPECS[:3], s4) == 2  # a seed missing
    dirty = [dict(commit="abc-dirty", **s) for s in DX1_SPECS]
    assert code("dx1", "--pon", dirty, s4) == 2
    assert code("dx1", "--pon", DX3_SPECS, s3) == 2  # F layout is not P-on
    assert code("dx3", "--f", DX3_SPECS, s3) == 0
    assert code("dx3", "--f", DX3_SPECS, s3, first=9) == 2
    assert code("dx3", "--f", DX1_SPECS, s4) == 2  # P-on layout is not F
    assert "error:" in capsys.readouterr().err
    # the real block is 50,100-50,299 (n = 200)
    assert p3.ATTEMPT_SEEDS == range(50_100, 50_300)


def test_dx2_input_checks(tmp_path, capsys):
    b = make_batch(tmp_path / "b", [DX2_SPEC, FILL], first_seed=1000)
    assert d.main(["dx2", "--batch", f"x={b}"], settings=SMALL) == 2  # outside 401-900
    dirty = make_batch(tmp_path / "d", [dict(commit="x-dirty", **s) for s in (DX2_SPEC, FILL)])
    assert d.main(["dx2", "--batch", f"x={dirty}"], settings=SMALL) == 2
    assert d.main(["dx2", "--batch", "nolabel"], settings=SMALL) == 2
    capsys.readouterr()


# Guard ----------------------------------------------------------------------------------


def test_guard_dx_sentinels_in_non_informed_rows_and_unread_trade_fields(tmp_path):
    results = {}
    for tag, sentinel in (("clean", False), ("dirty", True)):
        fields = "fields" if sentinel else False
        pon = make_batch(
            tmp_path / f"{tag}_pon", [dict(s, sentinel=sentinel) for s in DX1_SPECS], FIRST
        )
        f = make_batch(
            tmp_path / f"{tag}_f", [dict(s, sentinel=sentinel) for s in DX3_SPECS], FIRST
        )
        trades = [*DX2_SPEC["trades"], (10, "sell", 1, 0), (11, "buy", 1, 1)]
        b = make_batch(
            tmp_path / f"{tag}_b",
            [dict(DX2_SPEC, sentinel=fields, trades=trades), dict(FILL, sentinel=sentinel)],
        )
        results[tag] = (
            d.analyze_dx1(d.scan_batch(pon), gate_settings(4)),
            d.analyze_dx3(d.scan_batch(f), gate_settings(3)),
            d.analyze_dx2("x", d.scan_batch(b), SMALL),
        )
    assert results["clean"] == results["dirty"]
    assert BOOM in (tmp_path / "dirty_b" / "seed_401" / "trades.csv").read_text(encoding="utf-8")
    assert BOOM in (tmp_path / "dirty_pon" / "seed_10" / "agents.csv").read_text(encoding="utf-8")


def test_guard_dx_reach_no_maker_function(monkeypatch, tmp_path, capsys):
    def boom(*_a, **_k):
        raise AssertionError("a diagnostic reached a maker or full-table function")

    for name in ("load_seed_dir", "maker_agent", "maker_half_spread_ticks", "decompose"):
        monkeypatch.setattr(ps, name, boom)
    for name in ("maker_stats", "summarize", "reduce_config", "evaluate_explore", "load_trades"):
        monkeypatch.setattr(p3, name, boom)
    pon = make_batch(tmp_path / "pon", DX1_SPECS, FIRST)
    f = make_batch(tmp_path / "f", DX3_SPECS, FIRST)
    b = make_batch(tmp_path / "b", [DX2_SPEC, FILL])
    assert d.main(["dx1", "--pon", str(pon)], settings=gate_settings(4)) == 0
    assert d.main(["dx3", "--f", str(f)], settings=gate_settings(3)) == 0
    assert d.main(["dx2", "--batch", f"b={b}"], settings=SMALL) == 0
    capsys.readouterr()


# ---- damaged input ---------------------------------------------------------------------


def set_cell(path: Path, line: int, column: str, value: str) -> None:
    """Overwrite one cell of a CSV; ``line`` is the 1-based data row (-1: the last)."""
    lines = path.read_text(encoding="utf-8").splitlines()
    i = line if line > 0 else len(lines) + line
    cells = lines[i].split(",")
    cells[lines[0].split(",").index(column)] = value
    lines[i] = ",".join(cells)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_a_repeated_final_inventory_row_is_refused(tmp_path):
    seed_dir = write_seed(tmp_path, 401, inf_final=(100, 0, 0))
    path = seed_dir / "agents.csv"
    lines = path.read_text(encoding="utf-8").splitlines()
    repeated = next(x for x in lines if x.startswith("20,2,"))  # account 2 is informed
    path.write_text("\n".join([*lines, repeated]) + "\n", encoding="utf-8")
    with pytest.raises(ps.InputError, match="final-step"):
        d._load_final_inventory(path, 20, {2, 3, 4})


@pytest.mark.parametrize("bad", ["nan", "inf", "-inf"])
@pytest.mark.parametrize("column", ["fundamental", "reference_price"])
def test_nonfinite_market_values_are_refused(tmp_path, column, bad):
    path = write_seed(tmp_path, 401, ref_default=1.0) / "market.csv"
    set_cell(path, -1, column, bad)
    with pytest.raises(ps.InputError, match="finite"):
        d._load_ref_error(path, 20)
    if column == "fundamental":
        with pytest.raises(ps.InputError, match="finite"):
            d._load_market(path, 20)


@pytest.mark.parametrize("bad", ["nan", "inf"])
def test_a_nonfinite_opening_price_is_refused(bad):
    with pytest.raises(ps.InputError, match="opening_price_ticks"):
        d._opening({"config": {"market": {"opening_price_ticks": float(bad)}}})


def test_cli_nonfinite_fundamental_exits_2(tmp_path, capsys):
    root = tmp_path / "b"
    write_seed(root, 401, inf_final=(5, 0, 0), v_t=101.0)
    write_seed(root, 402, inf_final=(9, 0, 0), v_t=103.0)
    set_cell(root / "seed_401" / "market.csv", -1, "fundamental", "nan")
    assert d.main(["--batch", f"a={root}"], settings=SMALL) == 2
    assert "finite" in capsys.readouterr().err
