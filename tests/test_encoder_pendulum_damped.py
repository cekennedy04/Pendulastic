"""encoder_pendulum_validation on HEAVILY DAMPED swings (damping ratio 0.2 to 0.5).

The step after the weighted pendulum is a leg phantom, which rings for one to three
oscillations and not for sixteen. Each test here pins one thing the analysis got wrong on
such a swing, or one thing it must keep saying about it:

  the period is measured while the swing is alive, and "not measurable" is never a ratio
  a swing that has settled inside two seconds is settled, not "not covered"
  a count needs no fit; a period and a decay need two peaks; fewer is said in words
  a hard end tap owns neither the release search nor the swing axis
  what still FAILS on a perfect sensor is the replay's response, not the estimators'
  none of this moves a lightly damped swing, bit for bit

Synthetic only: nothing here reads a recording. Tolerances are how well a planted truth is
recovered, not acceptance limits. No acceptance limit is changed by anything tested here.
"""
import json
import math
import os

import numpy as np
import pytest

import encoder_pendulum_synth as S
import encoder_pendulum_validation as V

ENC = dict(sample_rate_hz=1000.0, n_channels=7)
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _doc():
    with open(os.path.join(HERE, "docs", "bench", "FREE_PENDULUM_ENCODER_ANALYSIS.md"), encoding="utf-8") as fh:
        return fh.read()


def _make(tmp, name, release, zeta, change=None, seed=3):
    """One synthetic trial on a perfect sensor (nothing planted but the phone model's own
    bias, noise and jitter). -> (trial, phone path, encoder path)."""
    tr = S.synthesize(float(release), name=name, zeta=zeta, seed=seed,
                      encoder=S.EncoderErrors(noise_deg=0.02, start_s=0.4))
    if change:
        change(tr)
    phone = S.write(tr, str(tmp), str(tmp / f"{name}.bin"))
    return tr, phone, str(tmp / f"{name}.bin")


def _run(phone, enc, release, **kw):
    return V.analyse_trial(phone, enc, radius_m=0.30, encoder_opts=ENC, nominal_release_deg=float(release), **kw)


def _session(tmp_path_factory, zeta):
    folder = str(tmp_path_factory.mktemp(f"z{zeta}") / "2026-11-26_S1_iphone")
    S.write_session(folder, conditions=("W2",), angles=(20, 40, 60), zeta=zeta)
    return folder


@pytest.fixture(scope="module")
def z03(tmp_path_factory):
    """W2 at 20, 40 and 60 deg, damping ratio 0.3: about two oscillations."""
    return _session(tmp_path_factory, 0.3)


@pytest.fixture(scope="module")
def z04(tmp_path_factory):
    """The same at 0.4: one oscillation, at rest inside two seconds."""
    folder = _session(tmp_path_factory, 0.4)
    rows, sess = V.analyse_session(folder)
    return folder, rows, sess


# ───────────────────────── 1. the period, while the swing is alive ─────────────────────────
def _damped_rate(zeta, f=0.82, t_rel=6.0, peak=1.5, noise=0.003, seed=1):
    """|rate| is not taken: the signed rate of a damped swing let go at t_rel, on the 200 Hz
    alignment grid, low-passed as the script does, with gyro noise over the whole record."""
    t = np.arange(0, 30, 1 / V.ALIGN_FS_HZ)
    wd = 2 * np.pi * f
    sigma = zeta * wd / math.sqrt(1 - zeta ** 2)
    u = np.clip(t - t_rel, 0, None)
    x = np.where(t > t_rel, -peak * np.exp(-sigma * u) * np.sin(wd * u), 0.0)
    x = x + np.random.default_rng(seed).normal(0, noise, len(t))
    return t, V._lowpass(x, V.ALIGN_FS_HZ, V.RATE_LOWPASS_HZ), 0.5 / f


def _legacy_half_period(t, rate, t_release, over_s=6.0):
    """What the script did before: the median crossing spacing over six seconds, alive or not."""
    c = V._crossings(t, rate)
    c = c[(c > t_release + 0.1) & (c < t_release + over_s)]
    return float(np.median(np.diff(c))) if len(c) >= 3 else float("nan")


@pytest.mark.parametrize("zeta, was_wrong", [(0.2, False), (0.3, True), (0.4, True)])
def test_the_period_of_a_damped_swing_is_read_while_it_is_alive_and_not_off_the_noise(zeta, was_wrong):
    """Defect 1. Over six seconds a swing at a damping ratio of 0.3 is two oscillations and
    four seconds of gyro noise, and the median spacing of the noise's zero crossings was
    taken for the half-period (0.12 to 0.83 of the truth). Read while the swing is alive it
    is the half-period, within 3%."""
    t, rate, true_half = _damped_rate(zeta)
    assert (not abs(_legacy_half_period(t, rate, 6.0) / true_half - 1) < 0.20) == was_wrong   # the defect: noise, not a period
    half, n = V._half_period(t, rate, 6.0)
    assert abs(half / true_half - 1) < 0.03, (zeta, half, true_half)
    assert V.PERIOD_MIN_HALF_CYCLES <= n <= 6


def test_the_period_stops_at_the_first_dead_half_cycle_whatever_follows():
    """The half-cycles counted are the ones BEFORE the swing first dies. Something fast after
    that (the arm caught, a tap, a knock at four cycles a second) is alive by its speed and
    is not the swing: its crossings must not join the median."""
    t, rate, true_half = _damped_rate(0.3)
    burst = (t > 9.5) & (t < 10.5)                                               # 3.5 s after the release, inside the six
    rate = rate + np.where(burst, 0.6 * np.sin(2 * np.pi * 4.0 * (t - 9.5)), 0.0)
    half, n = V._half_period(t, rate, 6.0)
    assert abs(half / true_half - 1) < 0.03 and n <= 5, (half, true_half, n)


def test_a_swing_too_short_to_have_a_period_has_none():
    """At a damping ratio of 0.6 the second half-cycle is under PERIOD_ALIVE_FRAC of the first
    swing's speed: one live half-cycle, fewer than PERIOD_MIN_HALF_CYCLES. NaN, not a number
    read off whatever crossings follow."""
    t, rate, _ = _damped_rate(0.6)
    half, n = V._half_period(t, rate, 6.0)
    assert math.isnan(half) and n < V.PERIOD_MIN_HALF_CYCLES
    assert V.PERIOD_ALIVE_FRAC == 0.05 and V.PERIOD_MIN_HALF_CYCLES == 2
    assert math.isnan(V._half_period(t, np.zeros_like(t), 6.0)[0])               # no crossings at all


def test_the_period_of_a_lightly_damped_swing_is_the_number_it_was():
    """Nothing dies inside six seconds at a damping ratio of 0.03: the same crossings, the
    same median, to the last bit."""
    for zeta in (0.03, 0.045):
        t, rate, true_half = _damped_rate(zeta)
        half, n = V._half_period(t, rate, 6.0)
        assert half == _legacy_half_period(t, rate, 6.0) and n >= 8
        assert abs(half / true_half - 1) < 0.01


def test_a_correct_heavily_damped_session_is_not_refused_as_a_wrong_sample_rate(z03, tmp_path, capsys):
    """Defect 1, end to end. A correct session at a damping ratio of 0.3 was REFUSED, exit 2,
    "encoder.sample_rate_hz is wrong", nothing reported. It is analysed, and the period ratio
    is 1 within 3% on every swing."""
    assert V.main(["session", z03, "--out", str(tmp_path / "rep")]) == 0
    out, err = capsys.readouterr()
    assert "REFUSED" not in err and "OVERALL (iphone):" in out
    rows, _ = V.analyse_session(z03)
    assert len(rows) == 3 and not any("error" in r for r in rows)
    for r in rows:
        assert abs(r["period_ratio_encoder_to_phone"] - 1.0) < 0.03, r["trial_id"]
        assert r["period_half_cycles"] >= V.PERIOD_MIN_HALF_CYCLES
        assert r["settled"] is True and "not_settled" not in r["flags"]


def test_a_wrong_sample_rate_on_a_heavily_damped_session_is_still_refused(z03, tmp_path, capsys):
    """The check the period feeds still works where the period can be measured: 500 Hz
    written for a 1 kHz file is refused by name on the same damped session."""
    import shutil
    folder = str(tmp_path / "s")
    shutil.copytree(z03, folder)
    sj = os.path.join(folder, "session.json")
    with open(sj, encoding="utf-8") as fh:
        info = json.load(fh)
    info["encoder"]["sample_rate_hz"] = 500.0
    with open(sj, "w", encoding="utf-8") as fh:
        json.dump(info, fh)
    assert V.main(["session", folder, "--out", str(tmp_path / "rep")]) == 2
    assert "`encoder.sample_rate_hz`" in capsys.readouterr().err


def test_a_period_that_is_not_measurable_never_feeds_the_sample_rate_refusal(z04):
    """"Not measurable" is NaN. It is never compared with the band, on either side, and it is
    SKIPPED: it neither makes a refusal nor prevents one. (It used to veto: one heavily damped
    swing among lightly damped ones switched the refusal off for the session. PR #138 review, B3.)
    The swings that can say must still be at least two, and all on one side."""
    rows = [dict(r) for r in z04[1]]
    nan = float("nan")
    lost = [dict(r, period_ratio_encoder_to_phone=nan, period_half_cycles=1) for r in rows]
    V.refuse_if_encoder_misdescribed(lost, "x")                                  # nothing can say: nothing to refuse on
    with pytest.raises(V.ValidationError, match="sample_rate_hz"):               # two agree, the third cannot say
        V.refuse_if_encoder_misdescribed([dict(rows[0], period_ratio_encoder_to_phone=2.0),
                                          dict(rows[1], period_ratio_encoder_to_phone=2.0), lost[2]], "x")
    with pytest.raises(V.ValidationError, match="sample_rate_hz"):
        V.refuse_if_encoder_misdescribed([dict(r, period_ratio_encoder_to_phone=2.0) for r in rows], "x")
    # ONE swing that can say is one swing alone, however many cannot
    V.refuse_if_encoder_misdescribed([dict(rows[0], period_ratio_encoder_to_phone=2.0), lost[1], lost[2]], "x")
    # and the two that can say must agree
    V.refuse_if_encoder_misdescribed([dict(rows[0], period_ratio_encoder_to_phone=2.0),
                                      dict(rows[1], period_ratio_encoder_to_phone=0.5), lost[2]], "x")
    V.refuse_if_encoder_misdescribed([dict(rows[0], period_ratio_encoder_to_phone=2.0),
                                      dict(rows[1], period_ratio_encoder_to_phone=1.0), lost[2]], "x")


def test_a_wrong_sample_rate_is_refused_with_one_heavily_damped_swing_in_the_session(tmp_path, capsys, monkeypatch):
    """B3, end to end. Two lightly damped swings (W0, W2) and one at a damping ratio of 0.6
    (no measurable period), with sample_rate_hz written as 1300 for a 1 kHz file. main refused
    the session naming the field; with the NaN veto it came out as exit 1 and UNRESOLVED
    swings, pointing at the swings instead of at session.json."""
    monkeypatch.setattr(S, "WEIGHT_MODEL", dict(S.WEIGHT_MODEL, W4=(0.38, 0.6)))
    folder = str(tmp_path / "2026-11-26_S1_iphone")
    S.write_session(folder, conditions=("W0", "W2", "W4"), angles=(40,))
    sj = os.path.join(folder, "session.json")
    with open(sj, encoding="utf-8") as fh:
        info = json.load(fh)
    info["encoder"]["sample_rate_hz"] = 1300.0
    with open(sj, "w", encoding="utf-8") as fh:
        json.dump(info, fh)
    assert V.main(["session", folder, "--out", str(tmp_path / "rep")]) == 2
    err = capsys.readouterr().err
    assert "REFUSED" in err and "`encoder.sample_rate_hz`" in err


# ───────────────────────── 1b. coverage goes by how long the swing lasts ─────────────────────────
def test_a_swing_at_rest_inside_two_seconds_is_settled_not_uncovered(z04):
    """Defect 1. At a damping ratio of 0.4 the arm is at rest 1.8 to 2.0 s after the release.
    Every such swing was "only 1.8 s of swing is covered by both recordings" and not
    analysed. Both records show it settle: it is a whole swing, settled and analysed."""
    _, rows, _ = z04
    assert len(rows) == 3 and not any("error" in r for r in rows)
    for r in rows:
        assert r["settled"] is True and "not_settled" not in r["flags"]
        assert 1.5 < r["settle_after_release_s"] < V.MIN_SWING_COVERED_S         # shorter than the old fixed floor
        assert r["swing_window_s"] == pytest.approx(r["settle_after_release_s"])
        assert abs(r["period_ratio_encoder_to_phone"] - 1.0) < 0.03
        assert np.isfinite(r["rmse_lagrm"]) and np.isfinite(r["gain_matched"])


def test_a_short_swing_the_phone_did_not_see_the_end_of_is_still_not_covered(tmp_path):
    """The requirement scales with the swing; it is not dropped. The same heavily damped
    swing with the phone record stopped 1.2 s after the release is not analysed, and the
    message says how long the swing lasts. A lightly damped one cut the same way too."""
    for name, zeta, lasts in (("d", 0.4, r"the swing lasts 1\.\d s"), ("l", 0.03, r"the swing lasts 2\d\.\d s")):
        tr, phone, enc = _make(tmp_path, name, 40.0, zeta)
        cut = str(tmp_path / f"{name}_cut.jsonl")
        with open(phone, encoding="utf-8") as fh:
            recs = [json.loads(line) for line in fh if line.strip()]
        t0 = min(r["t"] for r in recs)
        with open(cut, "w", encoding="utf-8") as out:
            out.writelines(json.dumps(r) + "\n" for r in recs if r["t"] - t0 <= tr.truth["release_t_phone_s"] + 1.2)
        with pytest.raises(V.ValidationError, match=r"only 0\.\d s of swing is covered by both recordings \(" + lasts):
            _run(cut, enc, 40.0)
        # the bound itself: 1.3 s covered (the phone stopped 1.6 s after the release) is over HALF of either
        # bound and under both, and is refused all the same
        with open(cut, "w", encoding="utf-8") as out:
            out.writelines(json.dumps(r) + "\n" for r in recs if r["t"] - t0 <= tr.truth["release_t_phone_s"] + 1.6)
        with pytest.raises(V.ValidationError, match=r"only 1\.[23] s of swing is covered by both recordings \(" + lasts):
            _run(cut, enc, 40.0)


def _encoder_stops(after_s, cut=False):
    """The encoder log freezes (or ends) this long after the release, mid-swing."""
    def change(tr):
        n = int(round((tr.truth["release_t_phone_s"] - 0.4) * 1000)) + int(after_s * 1000)
        tr.enc_deg = tr.enc_deg[:n].copy() if cut else np.concatenate([tr.enc_deg[:n], np.full(len(tr.enc_deg) - n, tr.enc_deg[n])])
    return change


@pytest.mark.parametrize("zeta, after_s", [(0.3, 1.2), (0.3, 1.6), (0.5, 1.2)])
def test_an_encoder_that_goes_quiet_while_the_phone_still_swings_is_not_a_settled_swing(tmp_path, zeta, after_s):
    """B2. "The swing lasts 1.2 s" was the encoder's word alone: an encoder that freezes 1.2 or
    1.6 s after the release (a cable, a full buffer) is quiet from then on, and the swing was
    judged, `pass`, with no flag, on the part before. The shorter bound is for a swing BOTH
    records show at rest: the phone's own rate must be quiet over the settle window too.
    Otherwise it is what it was on main: not covered."""
    tr, phone, enc = _make(tmp_path, "frozen", 40.0, zeta, change=_encoder_stops(after_s))
    with pytest.raises(V.ValidationError, match=rf"only {after_s:.1f} s of swing is covered by both recordings \(the encoder "
                                                r"is quiet from there; the phone's gyro is not"):
        _run(phone, enc, 40.0)


def test_how_long_the_swing_lasts_is_asked_only_of_an_encoder_that_saw_it_settle(tmp_path):
    """An encoder log that simply ENDS 1.2 s after the release saw nothing settle: there is no
    "the swing lasts", and the fixed MIN_SWING_COVERED_S applies."""
    for zeta in (0.03, 0.4):
        tr, phone, enc = _make(tmp_path, f"cut{zeta}", 40.0, zeta, change=_encoder_stops(1.2, cut=True))
        with pytest.raises(V.ValidationError, match=r"only 1\.[12] s of swing is covered by both recordings$"):
            _run(phone, enc, 40.0)


# ───────────────────────── 3. a swing of one to three oscillations ─────────────────────────
def test_the_swing_count_needs_no_fit_and_two_peaks_are_a_period_and_a_decay():
    """Defect 3. With fewer than three peaks the ring-down returned nothing at all: no count,
    so no A5 verdict of any kind. The count is made on however few there are; two peaks are
    one period and one ratio of heights, exactly; one peak has neither."""
    f, zeta, rest = 0.85, 0.3, 16.0
    wn = 2 * np.pi * f / math.sqrt(1 - zeta ** 2)
    tk = np.arange(3) / f + 0.4
    sk = rest + 20.0 * np.exp(-zeta * wn * tk)
    two = V.ringdown(tk[:2], sk[:2], rest, floor=1.0)
    assert two["n_swings"] == 2
    assert abs(two["f"] / f - 1) < 1e-9 and abs(two["tau"] * zeta * wn - 1) < 1e-9 and abs(two["zeta"] / zeta - 1) < 1e-9
    one = V.ringdown(tk[:1], sk[:1], rest, floor=1.0)
    assert one["n_swings"] == 1 and all(math.isnan(one[k]) for k in ("period", "f", "tau", "zeta"))
    # three peaks of which the third is under the floor: counted 2, fitted on the 2 that clear it
    low = V.ringdown(tk, sk, rest, floor=sk[2] - rest + 0.01)
    assert low["n_swings"] == 2 and abs(low["f"] / f - 1) < 1e-9
    none = V.ringdown([], [], rest, floor=1.0)
    assert math.isnan(none["n_swings"]) and V.RINGDOWN_MIN_PEAKS == 2


_SHORT = dict(rmse_lagrm=1.0, gain_matched=1.0, r_lagrm=0.999, first_excursion_encoder_deg=30.0,
              first_excursion_error_deg=-1.0, f_error_pct=float("nan"), tau_error_pct=float("nan"),
              n_swings_error=0.0, n_swings_encoder=1.0, n_swings_phone=1.0, clock_offset_diff_ms=1.0,
              lag_minus_expected_ms=2.0, zero_pose_fall_deg=0.5, flags="")


def test_what_a_short_swing_cannot_have_is_said_in_words_and_is_neither_a_fail_nor_a_gate():
    """Defect 3. One oscillation: no period and no decay to compare. The swing used to be
    NOT ASSESSED (a1_a5_not_computable) as a whole. It is judged on everything it has, and
    the two parts are named "not measurable on a swing this short"."""
    j = V.judge_trial(dict(_SHORT))
    assert j["not_measurable_short_swing"] == "A5_f;A5_tau" and j["not_assessed_because"] == ""
    assert j["pass_A5_f"] is None and j["pass_A5_tau"] is None and j["pass_A5_n"] is True
    assert j["pass_A1_A5"] is True and "flags" not in j and "a1_a5_not_computed" not in j
    assert j["swing_verdict"] == "pass (A5 f, tau not measurable on a swing this short)"
    assert V.swing_state({**_SHORT, **j}) == "assessed"
    # with no frequency at all there is no expected lag either: named too, and it does not gate
    k = V.judge_trial(dict(_SHORT, lag_minus_expected_ms=float("nan")))
    assert k["not_measurable_short_swing"] == "A5_f;A5_tau;lag" and k["pass_lag"] is None and k["pass_A1_A5"] is True
    # a part that fails still fails the swing, and says what it could not measure
    bad = V.judge_trial(dict(_SHORT, gain_matched=0.90))
    assert bad["pass_A1_A5"] is False and bad["swing_verdict"].startswith("FAIL (A5 f, tau not measurable")
    # a part a short swing DOES have a number for is judged like any other
    fast = V.judge_trial(dict(_SHORT, n_swings_encoder=2.0, n_swings_phone=2.0, f_error_pct=4.0, tau_error_pct=3.0))
    assert fast["pass_A5_f"] is False and fast["pass_A1_A5"] is False and fast["not_measurable_short_swing"] == ""
    # anything else without a number on a short swing is still "not computable", not waved through
    odd = V.judge_trial(dict(_SHORT, first_excursion_error_deg=float("nan")))
    assert odd["not_assessed_because"] == "a1_a5_not_computable" and odd["a1_a5_not_computed"] == "A4_excursion"
    # and a LONG swing with no decay is what it was: not assessed, for a stated reason
    long_ = V.judge_trial(dict(_SHORT, n_swings_encoder=9.0, n_swings_phone=9.0, f_error_pct=0.5))
    assert long_["not_assessed_because"] == "a1_a5_not_computable" and long_["a1_a5_not_computed"] == "A5_tau"
    assert long_["not_measurable_short_swing"] == "" and long_["swing_verdict"] == "NOT ASSESSED"
    # a gated short swing is not passed on anything
    gated = V.judge_trial(dict(_SHORT, flags="hold_not_still"))
    assert gated["pass_A1_A5"] is None and gated["swing_verdict"] == "NOT ASSESSED"


def test_what_the_phone_lost_is_never_called_too_short():
    """B1. "Not measurable on a swing this short" is a statement about the SWING, and the
    encoder is the witness of the swing. An encoder with two peaks has a period and a decay.
    If the phone has neither, the phone lost a peak the encoder counted: that is not a short
    swing, and it must never read `pass`. It is gated as on main (a1_a5_not_computable)."""
    nan = float("nan")
    lost_two = dict(_SHORT, n_swings_encoder=3.0, n_swings_phone=1.0, n_swings_error=-2.0)   # that fails N, and is a FAIL
    assert V.judge_trial(lost_two)["swing_verdict"] == "FAIL" and V.judge_trial(lost_two)["not_measurable_short_swing"] == ""
    for n_enc, n_phone, lacks in ((1.0, 1.0, "A5_f;A5_tau"), (2.0, 1.0, ""), (2.0, 2.0, ""), (3.0, 2.0, "")):
        r = dict(_SHORT, n_swings_encoder=n_enc, n_swings_phone=n_phone, n_swings_error=n_phone - n_enc)
        j = V.judge_trial(r)
        assert j["not_measurable_short_swing"] == lacks, (n_enc, n_phone)
        if lacks:
            assert j["swing_verdict"].startswith("pass (") and V.is_assessed({**r, **j})
        else:
            assert j["not_assessed_because"] == "a1_a5_not_computable" and j["a1_a5_not_computed"] == "A5_f;A5_tau"
            assert j["pass_A1_A5"] is None and j["swing_verdict"] == "NOT ASSESSED" and not V.is_assessed({**r, **j})
    # where the row carries the encoder's own numbers, they decide: an encoder WITH a period and a decay ...
    has = V.judge_trial(dict(_SHORT, f_encoder=0.9, tau_encoder=1.1))
    assert has["not_measurable_short_swing"] == "" and has["not_assessed_because"] == "a1_a5_not_computable"
    # ... is not short, whatever the count says; and one with neither is
    none = V.judge_trial(dict(_SHORT, f_encoder=nan, tau_encoder=nan))
    assert none["not_measurable_short_swing"] == "A5_f;A5_tau" and none["swing_verdict"].startswith("pass (")
    # the lag: an encoder with two peaks has a frequency, so a missing lag there is not the swing's shortness
    lag = V.judge_trial(dict(_SHORT, n_swings_encoder=2.0, n_swings_phone=2.0, f_error_pct=0.5, tau_error_pct=1.0,
                             lag_minus_expected_ms=nan))
    assert lag["not_measurable_short_swing"] == "" and lag["pass_lag"] is None
    # a session of such swings passes nothing on A5, and does not call them short
    rows = []
    for i in range(4):
        r = dict(_SHORT, trial_id=f"t{i}", added_mass_kg=float(i), bias_lagrm=-0.5, n_swings_encoder=2.0, n_swings_phone=1.0,
                 n_swings_error=-1.0, clock_rate_ppm=nan, clock_rate_ppm_se=nan)
        rows.append({**r, **V.judge_trial(r)})
    by = {v["criterion"]: v for v in V.verdicts(rows)}
    assert "PASS" not in by["A5"]["verdict"] and "not measurable" not in by["A5"]["value"]
    assert "PASS" not in by["A1"]["verdict"] and "0/4" in by["A1"]["value"]


def test_a_phone_that_loses_a_peak_the_encoder_counted_is_not_passed(tmp_path):
    """B1, end to end. 40 deg at a damping ratio of 0.34: the encoder counts two peaks and has
    f and tau, the phone's second peak is under its floor. This read `pass (A5 f, tau not
    measurable on a swing this short)`; at 0.30 and 0.32, where the phone still has both, the
    same swing FAILs on f at +5.6 to 5.9%."""
    tr, phone, enc = _make(tmp_path, "lost", 40.0, 0.34)
    r = _run(phone, enc, 40.0)
    assert r["n_swings_encoder"] == 2 and r["n_swings_phone"] == 1                # the case
    assert np.isfinite(r["f_encoder"]) and np.isfinite(r["tau_encoder"]) and math.isnan(r["f_error_pct"])
    assert r["not_measurable_short_swing"] == "" and "a1_a5_not_computable" in r["flags"]
    assert r["swing_verdict"] == "NOT ASSESSED" and r["pass_A1_A5"] is None and not V.is_assessed(r)


def test_a_line_resting_on_short_swings_says_so_and_is_never_a_pass():
    """The session lines: A5, A7 and L* judge what can be judged, say how many swings were too
    short for which part, and read INCOMPLETE (or NOT ASSESSABLE with nothing to judge), never
    PASS and never FAIL on the missing part."""
    def row(i, **kw):
        r = dict(_SHORT, trial_id=f"t{i}", added_mass_kg=float(i), bias_lagrm=-0.5 + 0.01 * i, clock_rate_ppm=float("nan"),
                 rmse_lagrm=1.0 + 0.01 * (i % 2),
                 clock_rate_ppm_se=float("nan"), **kw)
        return {**r, **V.judge_trial(r)}

    rows = [row(i) for i in range(4)] + [row(4, n_swings_encoder=2.0, n_swings_phone=2.0, f_error_pct=0.5, tau_error_pct=3.0)]
    by = {v["criterion"]: v for v in V.verdicts(rows)}
    assert by["A5"]["verdict"] == "INCOMPLETE"
    assert "not measurable on a swing this short" in by["A5"]["value"] and "f on 4, tau on 4 of 5 assessed" in by["A5"]["value"]
    assert by["A7"]["verdict"] == "INCOMPLETE" and "in 4 cell(s) part of A5 is not measurable" in by["A7"]["value"]
    assert by["A1"]["verdict"] == "PASS" and by["A3"]["verdict"] == "PASS" and by["L*"]["verdict"] == "PASS"
    assert by["A9*"]["verdict"] == "NOT ASSESSABLE" and "clock rate not measurable" in by["A9*"]["value"]
    assert f"{V.CLOCK_RATE_MIN_CROSSINGS} zero crossings" in by["A9*"]["value"]
    assert V.overall_verdict(list(by.values())).startswith("INCOMPLETE (A5, A7, A9*)")
    # nothing of f or tau to judge anywhere: N is still judged, and the line is not a pass
    only = {v["criterion"]: v for v in V.verdicts(rows[:4])}
    assert only["A5"]["verdict"] == "INCOMPLETE" and "f on 4, tau on 4 of 4" in only["A5"]["value"]
    # a failing f on the one swing that has one fails the line
    rows[4] = row(4, n_swings_encoder=2.0, n_swings_phone=2.0, f_error_pct=4.0, tau_error_pct=3.0)
    assert {v["criterion"]: v for v in V.verdicts(rows)}["A5"]["verdict"] == "FAIL"
    # no lag to compare on SOME swings: L* judges the rest, says so, and is not a PASS
    some = [row(i, lag_minus_expected_ms=float("nan")) for i in range(3)] + [row(3), row(4)]
    lsome = {v["criterion"]: v for v in V.verdicts(some)}["L*"]
    assert lsome["verdict"] == "INCOMPLETE" and "lag against the EMA's on 3 of 5" in lsome["value"]
    # no lag to compare on any swing: L* has nothing to judge, and says why
    nolag = [row(i, lag_minus_expected_ms=float("nan")) for i in range(4)]
    lstar = {v["criterion"]: v for v in V.verdicts(nolag)}["L*"]
    assert lstar["verdict"] == "NOT ASSESSABLE" and "lag against the EMA's on 4 of 4" in lstar["value"]


def test_a_one_oscillation_session_is_judged_end_to_end(z04, tmp_path):
    """Defects 1 and 3 together, damping ratio 0.4: every swing analysed, settled and judged;
    A5 counts the swings, says f and tau are not measurable, and is INCOMPLETE; the lag is
    read against the EMA at the frequency of the rate's zero crossings; nothing is
    a1_a5_not_computable. (A3 and Z* fail at 20 deg: see the inherent-to-the-limits test.)"""
    folder, rows, sess = z04
    for r in rows:
        assert r["n_swings_encoder"] == 1 and r["n_swings_phone"] == 1 and r["pass_A5_n"] is True
        assert r["not_measurable_short_swing"] == "A5_f;A5_tau" and "a1_a5_not_computable" not in r["flags"]
        assert V.swing_state(r) == "assessed" and "not measurable on a swing this short" in r["swing_verdict"]
        assert r["ema_expected_f_from"] == "rate zero crossings" and abs(r["lag_minus_expected_ms"]) < 10.0
        assert r["pass_A1_rmse"] and r["pass_A3_r"] and r["pass_A4_excursion"]
    by = {v["criterion"]: v for v in V.verdicts(rows)}
    assert by["A5"]["verdict"] == "INCOMPLETE" and "f on 3, tau on 3 of 3 assessed" in by["A5"]["value"]
    assert by["L*"]["verdict"] == "PASS" and by["A1"]["verdict"] == "PASS" and by["A4"]["verdict"] == "PASS"
    assert "clock rate not measurable" in by["A9*"]["value"]
    md = V.summary_markdown(rows, [sess])
    assert md.count("(A5 f, tau not measurable on a swing this short)") >= 3
    assert "**Note, session S1:** Heavily damped swings: on 3 of 3 assessed swing(s)" in md
    V.write_csv(str(tmp_path / "t.csv"), rows)
    with open(tmp_path / "t.csv", encoding="utf-8") as fh:
        assert "not_measurable_short_swing" in fh.readline()


# ───────────────────────── 4. a hard end tap ─────────────────────────
def test_a_hard_end_tap_does_not_own_the_release_search():
    """Defect 4. The release candidates rise through a quarter of the record's TOP SPEED, which
    was its maximum: a tap several times the swing's speed left the release under that
    quarter, and the tap was taken for the release. The top speed is read where the motion
    lasts (a running median wider than any tap), and capped against that median."""
    grid = np.arange(0, 30, 1 / V.ALIGN_FS_HZ)
    swing = np.where(grid > 8.0, 1.75 * np.abs(np.sin(2 * np.pi * 0.82 * (grid - 8.0))) * np.exp(-0.15 * (grid - 8.0)), 0.0)
    clean = V._lowpass(swing, V.ALIGN_FS_HZ, V.RATE_LOWPASS_HZ)
    want = V.release_onset(grid, clean)
    assert abs(want[0] - 8.0) < 0.02
    for size, width_s in ((12.0, 0.05), (20.0, 0.05), (30.0, 0.083)):          # 3 to 5 samples of a 60 Hz phone
        tap = size * ((grid >= 27.0) & (grid < 27.0 + width_s))
        r = V._lowpass(swing + tap, V.ALIGN_FS_HZ, V.RATE_LOWPASS_HZ)
        assert r.max() > 3.0 * want[1]                                        # the tap does own the maximum
        top = V._top_speed(np.abs(r), 1 / V.ALIGN_FS_HZ)                      # and not the top speed:
        assert V.RELEASE_CANDIDATE_FRAC * top < 0.5 * want[1]                 # the release still rises through the level
        got = V.release_onset(grid, r)
        assert abs(got[0] - want[0]) < 0.002 and abs(got[1] - want[1]) < 0.01, size
        assert abs(V.release_onset(grid, r, near=8.3)[0] - want[0]) < 0.002
    # a clean record's top speed is its raw maximum EXACTLY: the candidate level of a record with no tap is
    # what it always was (a lower one lets a phone-only blip before the release become the candidate)
    assert V._top_speed(np.abs(clean), 1 / V.ALIGN_FS_HZ) == float(np.abs(clean).max())
    assert V.RELEASE_TOP_SPEED_MEDIAN_S == 0.4 and V.RELEASE_TOP_SPEED_CAP == 2.0
    # a tap while the swing is still going at a third of its first height: the motion under it lasts, but at
    # under half the sustained maximum, and the tap does not own the top speed
    tap = 12.0 * ((grid >= 16.0) & (grid < 16.05))
    r = V._lowpass(swing + tap, V.ALIGN_FS_HZ, V.RATE_LOWPASS_HZ)
    assert r.max() > 3.0 * want[1] and V._top_speed(np.abs(r), 1 / V.ALIGN_FS_HZ) == float(np.abs(clean).max())
    assert abs(V.release_onset(grid, r)[0] - want[0]) < 0.002


def test_the_top_speed_of_a_swing_that_is_one_hump_is_still_its_maximum():
    """A swing that dies in one half-cycle (half a second of motion at 1 Hz) is the shortest
    thing the release search must still take whole: its speed lasts longer than half
    RELEASE_TOP_SPEED_MEDIAN_S, and RELEASE_TOP_SPEED_CAP times its sustained speed is above
    its peak. So the top speed is the raw maximum, exactly, and the release is where it is."""
    grid = np.arange(0, 16, 1 / V.ALIGN_FS_HZ)
    hump = np.where((grid > 8.0) & (grid < 8.5), 1.2 * np.sin(2 * np.pi * 1.0 * (grid - 8.0)), 0.0)
    r = np.abs(V._lowpass(hump, V.ALIGN_FS_HZ, V.RATE_LOWPASS_HZ))
    assert V._top_speed(r, 1 / V.ALIGN_FS_HZ) == float(r.max())
    assert abs(V.release_onset(grid, r)[0] - 8.0) < 0.03


def test_a_hard_tap_off_the_swing_axis_does_not_own_the_axis():
    """Found with defect 4. The axis is the principal one of the fast samples, weighted by
    energy: five tap samples at 12 rad/s about another axis outweigh a short swing's fast
    samples and took the axis with them (and the trial read "only 1.7 s of swing is
    covered"). Fast rotation must also be sustained; a swing's is, a tap's is not."""
    t = np.arange(0, 20, 1 / 60.0)
    swing = np.outer(np.where(t > 5, 1.2 * np.exp(-(t - 5) / 0.6) * np.sin(2 * np.pi * 0.8 * (t - 5)), 0.0), [1.0, 0.0, 0.0])
    tapped = swing.copy()
    tapped[-120:-115] += np.outer([12.0, -12.0, 12.0, -12.0, 12.0], [0.0, 0.6, 0.8])
    axis, off = V.principal_axis(tapped, dt=1 / 60.0)
    assert abs(abs(axis[0]) - 1.0) < 1e-9 and off < 1e-9
    assert abs(V.principal_axis(tapped)[0][0]) < 0.5                             # without the rule: the tap's axis
    a, b = V.principal_axis(swing, dt=1 / 60.0), V.principal_axis(swing)         # a clean swing: the same samples
    assert np.array_equal(a[0], b[0]) and a[1] == b[1]


def _tap(size, n, off_axis):
    def change(tr):
        i = int(np.searchsorted(tr.t_s, tr.t_s[-1] - 2.0))
        u = tr.gyro[int(np.argmax(np.linalg.norm(tr.gyro, axis=1)))]
        u = u / np.linalg.norm(u)
        if off_axis:
            v = np.cross(u, [0.3, 0.5, 0.8])
            u = v / np.linalg.norm(v)
        tr.gyro[i:i + n] += size * np.array([1, -1, 1, -1, 1])[:n, None] * u
    return change


def test_a_hard_end_tap_leaves_the_swing_analysed_as_it_was(tmp_path):
    """Defect 4, end to end, 20 deg at a damping ratio of 0.03: a tap of 12 rad/s for three
    phone samples on the swing axis, and one of 20 rad/s for five samples off it, two
    seconds before the stop. Both read "only 1.7 s of swing is covered" and were not
    analysed. They are analysed, and read what the untapped swing reads."""
    tr, phone, enc = _make(tmp_path, "plain", 20.0, 0.03)
    plain = _run(phone, enc, 20.0)
    assert plain["flags"] == ""
    for name, change in (("on", _tap(12.0, 3, False)), ("off", _tap(20.0, 5, True))):
        _, p, e = _make(tmp_path, name, 20.0, 0.03, change=change)
        row = _run(p, e, 20.0)
        assert row["flags"] == "" and row["swing_verdict"] == plain["swing_verdict"], name
        assert abs(row["release_phone_s"] - plain["release_phone_s"]) < 0.002
        assert abs(row["gain_matched"] - plain["gain_matched"]) < 0.002
        assert abs(row["rmse_lagrm"] - plain["rmse_lagrm"]) < 0.02
        assert abs(row["swing_window_s"] - plain["swing_window_s"]) < 0.05


# ───────────────────────── 2. what still fails, and whose it is ─────────────────────────
def test_the_damped_gain_shortfall_goes_with_ten_milliseconds_of_zero_instant_and_the_f_error_does_not(tmp_path, monkeypatch):
    """Defect 2. A correct 20 deg swing at a damping ratio of 0.2 reads a gain of about 0.955
    against the EMA-matched encoder and f about 3% high, on a perfect sensor: FAIL on A3 and
    A5 against the PROPOSED limits.

    Two controls on the same files, and what each can say (PR #138 review, B4):
      1. The app's angle replaced by the TRUE angle from the zero instant THE ANALYSER READS,
         through the footing's EMA: gain 1.00, f within 1%. The gain, peak and decay
         estimators are consistent. It cannot say where the shortfall comes from: the
         analyser's zero instant is on both sides of this control.
      2. The replay's own angle, with the analyser's zero instant moved 10 ms later: the gain
         shortfall is gone (0.97 to 1.03), and the f error is exactly what it was. So the gain
         shortfall is the size of a 10 ms zero-instant offset (about 0.55 deg at 55 deg/s),
         well inside the +/-20 ms sensitivity the row itself reports; whether that offset is
         the app's zero pose or the analyser's reading of its instant is NOT determined. The
         f error is something else, and is not determined either.
    No limit and no convention is changed for either."""
    tr, phone, enc = _make(tmp_path, "d", 20.0, 0.2)
    row = _run(phone, enc, 20.0)
    assert row["flags"] == "" and row["n_swings_encoder"] == 2
    assert row["gain_matched_zero_pm20ms_span"] > 0.06                           # wider than the whole A3 band
    assert 3 <= row["n_crossings"] < V.CLOCK_RATE_MIN_CROSSINGS == 6 and math.isnan(row["clock_rate_ppm"])
    assert 0.94 < row["gain_matched"] < 0.97 and row["pass_A3_gain"] is False
    assert 2.0 < row["f_error_pct"] < 5.0 and row["pass_A5_f"] is False
    assert abs(row["gain_gyro"] - 1.0) < 0.005                                   # the gyro itself is right
    real = V.app_angle

    def true_angle_through_the_ema(samples):
        app = real(samples)
        truth = lambda t: np.interp(t, tr.t_true, tr.phi_true_deg)             # noqa: E731
        app["swing_deg"] = V.ema_like_app(np.abs(truth(app["t"]) - truth(app["t_zero"])))
        return app

    monkeypatch.setattr(V, "app_angle", true_angle_through_the_ema)
    ideal = _run(phone, enc, 20.0)
    assert abs(ideal["gain_matched"] - 1.0) < 0.01 and ideal["pass_A3_gain"] is True
    assert abs(ideal["f_error_pct"]) < 1.0 and abs(ideal["tau_error_pct"]) < 2.0
    assert ideal["pass_A5_f"] is True and ideal["pass_A5_tau"] is True and ideal["pass_A1_A5"] is True

    def zero_read_ten_ms_later(samples):
        app = real(samples)
        app["t_zero"] = app["t_zero"] + 0.010
        return app

    monkeypatch.setattr(V, "app_angle", zero_read_ten_ms_later)
    later = _run(phone, enc, 20.0)
    assert 0.975 < later["gain_matched"] < 1.01 and later["pass_A3_gain"] is True
    assert later["f_error_pct"] == pytest.approx(row["f_error_pct"], abs=0.01) and later["pass_A5_f"] is False
    assert later["zero_pose_fall_deg"] > row["zero_pose_fall_deg"] + 0.3          # and Z* reads worse by that much


def test_the_report_and_the_doc_say_what_the_limits_do_to_a_heavily_damped_swing(z04):
    """Defect 2: documented, and said in the summary where it applies. A note, like the
    encoder-scale note: it changes no verdict and blames nobody."""
    def assessed(n):
        return dict(pass_A1_A5=True, not_assessed_because="", n_swings_encoder=float(n))

    assert V.heavy_damping_note([assessed(16), assessed(11), assessed(V.HEAVY_DAMPING_NOTE_MAX_SWINGS + 1)]) is None
    note = V.heavy_damping_note([assessed(16), assessed(V.HEAVY_DAMPING_NOTE_MAX_SWINGS), assessed(2), dict(error="x")])
    assert note.startswith("Heavily damped swings: on 2 of 3 assessed swing(s)")
    for said in ("FAIL a perfect synthetic sensor", "A3", "A5", "A7", "Z*", "inherent to the limits as PROPOSED",
                 "10 ms", "zero instant", "+/-20 ms", "not determined", "No limit was changed", "open supervisor decision",
                 "it changes no verdict"):
        assert said in note, said
    # no cause is named: not the app, not its filter, not the replay (PR #138 review, B4)
    for unsaid in ("app fault", "App fault", "the app's fault", "app_fault", "not the estimators", "replay's own response",
                   "the app's filter", "the footing's fault"):
        assert unsaid not in note
    assert V.HEAVY_DAMPING_NOTE_MAX_SWINGS == 5
    assert V.heavy_damping_note([assessed(16), assessed(4)]) is not None and V.heavy_damping_note([assessed(6)]) is None
    md = V.summary_markdown(z04[1], [z04[2]])
    assert "On a heavily damped swing (a leg phantom) they fail it on A3 as well" in md
    doc = _doc()
    assert "## Heavily damped swings" in doc and "inherent to the limits as PROPOSED" in doc
    damped = doc.split("## Heavily damped swings")[1].split("\n## ")[0]
    assert "10 ms" in damped and "zero instant" in damped and "not determined" in damped
    assert "not in the gain, peak or decay estimators" not in damped and "what the replay makes" not in damped
    assert "fewer than `RINGDOWN_MIN_PEAKS`" in doc and "this many counted swings or fewer" not in doc
    sheet = open(os.path.join(HERE, "docs", "bench", "FREE_PENDULUM_ENCODER_RUN_SHEET.md"), encoding="utf-8").read()
    assert "heavily damped arm" in sheet and "after the arm has hung still" in sheet
    assert "`HEAVY_DAMPING_NOTE_MAX_SWINGS`" in doc and "not measurable on a swing this short" in doc
    for name in ("RELEASE_TOP_SPEED_MEDIAN_S", "RELEASE_TOP_SPEED_CAP", "PERIOD_ALIVE_FRAC", "PERIOD_MIN_HALF_CYCLES", "RINGDOWN_MIN_PEAKS",
                 "CLOCK_RATE_MIN_CROSSINGS"):
        assert name in V.GATING_THRESHOLD_NAMES and f"`{name}`" in doc
        assert V.constant_kind(name).startswith("PROPOSED gating threshold")
    # the limitations the fixes close are no longer listed as open
    known = doc.split("## Known limitations")[1].split("\n## ")[0]
    assert "can be refused as a wrong sample rate" not in known and "It must be\n  fixed before any leg-phantom" not in known
    assert "still breaks the release search" not in known


def test_no_acceptance_limit_moved():
    """The fixes are to estimators and gates. Every acceptance limit is the value it was, and
    all of them are still PROPOSED."""
    assert {k: getattr(V, k) for k in dir(V) if k.startswith("PROVISIONAL_")} == {
        "PROVISIONAL_A1_RMSE_EACH_DEG": 5.0, "PROVISIONAL_A1_RMSE_MEDIAN_DEG": 2.0, "PROVISIONAL_A2_BIAS_DEG": 1.0,
        "PROVISIONAL_A2_LOA_DEG": 5.0, "PROVISIONAL_A3_GAIN": (0.97, 1.03), "PROVISIONAL_A3_R_MIN": 0.995,
        "PROVISIONAL_A4_EXCURSION_DEG": 3.0, "PROVISIONAL_A4_EXCURSION_FRAC": 0.05, "PROVISIONAL_A5_F_FRAC": 0.02,
        "PROVISIONAL_A5_TAU_FRAC": 0.10, "PROVISIONAL_A5_N": 1.0, "PROVISIONAL_A7_SLOPE_DEG_PER_KG": 0.25,
        "PROVISIONAL_A9_CLOCK_PPM": 200.0, "PROVISIONAL_A1_A2_VARIANT": "lagrm", "PROVISIONAL_A3_GAIN_VARIANT": "matched",
        "PROVISIONAL_SYNC_DISAGREE_S": 0.020, "PROVISIONAL_LAG_VS_FOOTING_MS": 20.0,
        "PROVISIONAL_ZERO_POSE_FALL_MAX_DEG": 1.0}
    assert V.LIMITS_STATUS == "PROPOSED - pending supervisor confirmation before session S1"
    assert V.MIN_SWING_COVERED_S == 2.0 and V.ENCODER_PERIOD_RATIO_OK == (0.80, 1.25)
    assert not [n for n in dir(V) if "APP_FAULT" in n.upper()]


# ───────────────────────── a lightly damped swing is what it was ─────────────────────────
def test_none_of_this_moves_a_lightly_damped_swing_by_one_bit(tmp_path, monkeypatch):
    """Every fix above is a no-op on the weighted pendulum (damping ratio 0.03): nothing dies
    inside six seconds, nothing settles inside two, there are sixteen peaks, and no tap. The
    same files analysed with each estimator put back to what it was give the same row, to
    the last bit of every number."""
    _, phone, enc = _make(tmp_path, "light", 40.0, 0.03)
    now = _run(phone, enc, 40.0)
    raw_axis = V.principal_axis
    monkeypatch.setattr(V, "_top_speed", lambda r, dt: float(np.max(r)))                       # the record's maximum
    monkeypatch.setattr(V, "principal_axis", lambda gyro, dt=None: raw_axis(gyro))             # no "sustained" rule
    monkeypatch.setattr(V, "_half_period", lambda t, rate, t_release:
                        (_legacy_half_period(t, rate, t_release), 99))                         # alive or not
    then = _run(phone, enc, 40.0)
    assert now["flags"] == then["flags"] == "" and now["n_swings_encoder"] >= 14
    skip = ("peaks", "period_half_cycles")
    differ = [k for k in now if k not in skip and not (now[k] == then[k] or (
        isinstance(now[k], float) and isinstance(then[k], float) and math.isnan(now[k]) and math.isnan(then[k])))]
    assert differ == [], differ
    assert now["not_measurable_short_swing"] == "" and now["ema_expected_f_from"] == "peaks"
    assert V.heavy_damping_note([now]) is None
