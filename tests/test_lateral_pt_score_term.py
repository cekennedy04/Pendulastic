"""lateral_pt_score_term: the score with one more term, and the comparison."""
import math

import pytest

import lateral_pt_score_term as lt
import pendulastic_pt_score as pt

HEALTHY = {k: pt.HEALTHY_REF[k] for k in pt.ALL_PT_KEYS}


def _params(**over):
    return {**HEALTHY, **over}


@pytest.mark.parametrize("keys", [tuple(pt._PARAM_KEYS), tuple(pt.ALL_PT_KEYS)])
@pytest.mark.parametrize("params", [_params(N=3.0), _params(N=1.5, f=0.05), _params(R2n=0.4)])
def test_the_divisor_is_the_scorers(keys, params):
    params = {**params, "area_ratio": 2 * pt.HEALTHY_REF["area_ratio"]}   # one term always non-zero
    n = lt.n_scored(params, pt.HEALTHY_REF, keys)
    whole = pt.compute_pt_score_breakdown(params, pt.HEALTHY_REF, list(keys))
    alone = sum(pt.compute_pt_score_breakdown(params, pt.HEALTHY_REF, [k])[k] for k in keys
                if not (k == "f" and (params["f"] < 0.1 or params["N"] < 2.0)))
    assert sum(whole.values()) > 0
    assert sum(whole.values()) * n == pytest.approx(alone)   # each term is its deviation over n


def test_a_lateral_value_at_the_reference_only_dilutes():
    keys = tuple(pt._PARAM_KEYS)
    p = _params(N=3.0)
    base, ext = lt.base_and_extended(p, keys, 8.0, 8.0)
    n = lt.n_scored(p, pt.HEALTHY_REF, keys)
    assert base == pytest.approx(pt.compute_pt_score(p))
    assert ext == pytest.approx(base * n / (n + 1))
    assert lt.base_and_extended(p, keys, 4.0, 8.0)[1] == pytest.approx(ext)   # below: no credit
    assert lt.base_and_extended(p, keys, 16.0, 8.0)[1] == pytest.approx(ext + 1.0 / (n + 1))
    assert math.isnan(lt.base_and_extended(p, keys, float("nan"), 8.0)[1])
    assert lt.base_and_extended(p, keys, 80.0, 8.0, cap=1.0)[1] == pytest.approx(ext + 1.0 / (n + 1))


def test_auc_counts_ties_half():
    assert lt.auc([2, 3], [0, 1]) == 1.0
    assert lt.auc([0, 1], [2, 3]) == 0.0
    assert lt.auc([1, 1], [1, 1]) == 0.5
    assert math.isnan(lt.auc([], [1]))


def _people(n_ctl=4, n_pat=4):
    out = [{"pid": f"c{i}", "group": "control", "base": 0.2 + 0.01 * i, "extended": 0.1 + 0.01 * i}
           for i in range(n_ctl)]
    out += [{"pid": f"m{i}", "group": "MS", "base": 0.2 + 0.01 * i, "extended": 0.5 + 0.01 * i}
            for i in range(n_pat)]
    return out


def test_paired_auc_reports_the_gain_and_hides_small_classes():
    res = lt.paired_auc(_people(), "base", "extended", lambda g: True, n_boot=200)
    assert res["auc_a"] == pytest.approx(0.5) and res["auc_b"] == 1.0
    assert res["diff"] == pytest.approx(0.5) and res["ci_diff"][0] <= 0.5 <= res["ci_diff"][1]
    small = lt.paired_auc(_people(n_pat=2), "base", "extended", lambda g: True, n_boot=10)
    assert small == {"suppressed": True}                     # no exact count of a small class
    assert lt.paired_auc(_people(), "base", "extended", lambda g: g == "stroke")["suppressed"]


def test_a_control_is_not_scored_against_a_reference_it_helped_set():
    parts = [{"pid": f"c{i}", "group": "control", "value": float(v)} for i, v in enumerate((1, 2, 3, 100))]
    parts.append({"pid": "m0", "group": "MS", "value": 50.0})
    refs = lt.leave_one_out_refs(parts)
    assert refs["m0"] == 2.5 and refs["c3"] == 2.0 and refs["c0"] == 3.0
    assert lt.leave_one_out_refs(parts[:3] + parts[4:]) == {}


def _rows():
    rows = []
    for g, lat in (("control", 5.0), ("MS", 20.0), ("stroke", 30.0)):
        for i in range(4):
            for k in range(2):
                r = {"pid": f"{g}{i}", "group": g, "leg_key": f"{g}{i}_L_pre", "trial_key": f"{g}{i}_{k}",
                     "date": "2026-06-10", "opt_status": "ok", "excluded_class": "",
                     "opt_tip_locked_rms": lat / 10 + 0.01 * i, "opt_twist_locked_rms": 0.0,
                     "opt_flex_osc_rms": 10.0, "shank_status": "scored", "shank_filled_status": "scored"}
                for c in ("shank", "shank_filled"):
                    for key, v in _params(N=5.0 - 0.1 * i).items():   # the same in every group
                        r[f"{c}_{key}"] = v
                rows.append(r)
    return rows


def _rows_with_lateral():
    rows = _rows()
    lt.add_lateral_columns(rows)
    return rows


def test_people_table_and_the_tables_build(monkeypatch):
    monkeypatch.setattr(lt.lm, "select", lambda rows, prefix, registry="question", extra=None:
                        [r for r in rows if extra is None or extra(r)])
    monkeypatch.setattr(lt, "N_BOOT", 50)
    rows = _rows()
    lt.add_lateral_columns(rows)
    people = lt.people_table(rows, "shank", "locked_pct", tuple(pt._PARAM_KEYS))
    assert len(people) == 12
    res = lt.paired_auc(people, "base", "extended", lambda g: True, n_boot=50)
    assert res["auc_a"] == pytest.approx(0.5) and res["auc_b"] == 1.0
    rows[0]["shank_status"] = "refused: no oscillation"          # dropped from both scores
    assert lt.people_table(rows, "shank", "locked_pct", tuple(pt._PARAM_KEYS))[0]["n_trials"] == 1
    rows[2]["shank_R2n"] = float("nan")                          # a missing parameter is not "healthy"
    assert len(lt.usable_trials(rows, "shank", "locked_pct", tuple(pt._PARAM_KEYS))) == len(rows) - 2
    odd = _rows() + [dict(_rows()[0], pid="x0", group="", trial_key="x0_0", leg_key="x0_L_pre")]
    lt.add_lateral_columns(odd)
    people = lt.people_table(odd, "shank", "locked_pct", tuple(pt._PARAM_KEYS))
    assert lt.paired_auc(people, "base", "extended", lt.COMPARISONS[0][1], n_boot=10)["n_patient"] == 8
    sizes = lt.term_sizes(_rows_with_lateral(), "shank", "locked_pct", tuple(pt._PARAM_KEYS))
    assert sizes["control"]["lateral"] < sizes["MS"]["lateral"] < sizes["stroke"]["lateral"]
    block = lt.build_tables(_rows(), n_boot=50)
    assert "### Trials behind the tables" in block and "control0" not in block
    late = [r for r in _rows()]
    for r in late:
        r["date"] = "2026-09-10"
    assert "| the 5 scored terms | MS, early period only | a class has n<3 |" in lt.build_tables(late, n_boot=10)
