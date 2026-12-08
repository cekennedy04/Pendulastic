"""
popovic_pt_score.py
===================
The pendulum-test (PT) score exactly as published, equation (1) of

    Popovic-Maneski L, Aleksic A, Metani A, Bergeron V, Cobeljic R, Popovic DB.
    Assessment of Spasticity by a Pendulum Test in SCI Patients Who Exercise
    FES Cycling or Receive Only Conventional Therapy.
    IEEE Trans Neural Syst Rehabil Eng 2018;26(1):181-187.
    https://doi.org/10.1109/TNSRE.2017.2771466   (source: PubMed)

    PT_i = |R2n_i - R2n_H| / (7 R2n_H)  +  |N_i - N_H| / (7 N_H)
         + |phi_i - phi_H| / (7 phi_H)
         + |wmax_i - wmax_H| / (7 wmax_H) + |wmin_i - wmin_H| / (7 wmin_H)
         + |f_i - f_H| / (7 f_H)
         + |area_i - area_H| / (7 * 100)

where each `_i` value is the MEAN OF THREE TRIALS of one subject, each `_H`
value is the MEAN OVER THE HEALTHY GROUP, and

    R2n   = A1 / (1.6 A0)                       normalised relaxation index
    N     = number of maxima of the knee angle larger than 1 degree
    phi   = first maximum of the goniogram after release           [rad]
    wmax  = maximum angular velocity of the shank (flexion)        [rad/s]
    wmin  = minimum angular velocity of the shank (extension, <0)  [rad/s]
    f     = frequency of the oscillations                          [Hz]
    area  = |P+ - P-| / P_total, in percent, the areas between the
            goniogram and the neutral line, starting from the first minimum

Every term is two-sided (an absolute difference). Six are relative to the
healthy value; the area term is NOT -- it is a difference of two percentages
divided by 7 * 100. Nothing is refused: the paper scores every subject.

What this module does not do: it detects no release, removes no drift and
chooses no window. It reads the curve `pendulastic_pt_score.compute_pt_params`
already prepared (release, drift correction, neutral angle, smoothing, active
oscillation window) and only changes WHAT IS MEASURED on it.

Choices the paper leaves open, made here and listed so they can be argued with:

  * A maximum is counted when it is more than 1 degree above the neutral line
    AND stands 1 degree clear of the curve beside it (find_peaks prominence),
    with the scorer's own minimum peak spacing. Without the second condition a
    noisy falling curve is counted as dozens of maxima.
  * Maxima are counted after the first minimum and inside the scorer's active
    oscillation window (signal handling, unchanged). That window closes where
    the swings fall under max(1 deg, 5 % of A0), so on a large swing it stops
    counting before the paper's 1 degree would. `N_no_window` is reported
    beside it, unscored, so the difference is visible.
  * The area runs from the first minimum to the end of the record, about the
    scorer's neutral angle. With no first minimum (a leg that never swings
    back) it runs from release, which reads as fully one-sided.
  * With no first minimum, A1 is taken to the lowest point the curve reaches.
  * phi_max is 0 when no maximum qualifies and f is 0 with fewer than four
    extrema (the scorer's rule); each then costs a flat 1/7.
  * The velocities are the derivative of the smoothed angle (the scorer's
    own), not a gyroscope reading as in the paper.
  * Velocity sign: the fall from extension is flexion and is reported
    positive, as in the paper's healthy ranges (wmax > 0, wmin < 0).
"""
from __future__ import annotations

from typing import Iterable, Mapping, Optional

import numpy as np
from scipy.signal import find_peaks

FORMULA_ID = "popovic2018-eq1"
CITATION_DOI = "https://doi.org/10.1109/TNSRE.2017.2771466"

#: The seven parameters of equation (1), in the paper's order.
KEYS = ("R2n", "N", "phi_max_rad", "omega_max_rad_s", "omega_min_rad_s", "f", "area_pct")
#: Terms divided by 7 * healthy value; `area_pct` is divided by 7 * 100.
RELATIVE_KEYS = KEYS[:-1]
N_TERMS = 7
#: "N was obtained by counting the maxima of the knee joint angle larger than 1 deg".
N_MIN_PEAK_DEG = 1.0

#: Healthy ranges the paper quotes from Bajd & Vodovnik (its ref. [24]). For
#: comparison only -- the paper's own healthy group measured N 6-8 and peak
#: velocities of 5-6 rad/s, and f and the area have no published healthy value.
LITERATURE_HEALTHY_RANGE = {
    "R2n": (1.0, None),
    "N": (6.0, 7.0),
    "phi_max_rad": (0.34, 0.61),
    "omega_max_rad_s": (11.0, 17.0),
    "omega_min_rad_s": (-12.0, -9.0),
}

#: The paper's own healthy group (Table II, n = 6, right leg, mean and SD).
#: For comparison only: the score here uses healthy values measured on our own
#: controls with our own instrument, as the paper did with its own.
PUBLISHED_HEALTHY_GROUP = {
    "R2n": (1.05, 0.07),
    "N": (7.28, 1.29),
    "phi_max_rad": (0.70, 0.05),
    "omega_max_rad_s": (5.96, 0.53),
    "omega_min_rad_s": (-4.84, 0.47),
    "f": (0.96, 0.03),
    "area_pct": (6.94, 3.55),
}
#: Table I prints PT scores of 0.38-0.93 for those six healthy subjects and
#: says "characteristic values for healthy subjects are < 1". Equation (1) as
#: printed cannot give numbers that large from Table II's spread (a subject one
#: SD off on every term scores about 0.07), so the printed scores are on some
#: other scale and the "< 1" line cannot be carried over. Bands for this score
#: have to come from our own control data.
PUBLISHED_HEALTHY_SCORES = (0.81, 0.74, 0.87, 0.47, 0.38, 0.93)


def popovic_params(p: Optional[Mapping]) -> Optional[dict]:
    """The seven published parameters of one trial, from the dict
    `pendulastic_pt_score.compute_pt_params` returns. None if `p` is None."""
    if not p:
        return None
    t = np.asarray(p["t_r"], float)
    phi = np.asarray(p["phi"], float)            # deg about neutral, extension > 0
    phi_s = np.asarray(p["phi_s"], float)
    omega = np.asarray(p["omega_s"], float)      # deg/s
    first_tr = p.get("first_trough_i")
    start = int(first_tr) if first_tr is not None else 0

    peaks, _ = find_peaks(phi_s, height=N_MIN_PEAK_DEG, prominence=N_MIN_PEAK_DEG,
                          distance=max(1, int(p["min_dist"])))
    after_first = peaks[peaks > start]
    peaks = after_first[t[after_first] <= float(p["window_end_t"])]

    seg_t, seg_phi = t[start:], phi[start:]
    if len(seg_t) > 1:
        dt = np.diff(seg_t)
        mid = (seg_phi[:-1] + seg_phi[1:]) / 2.0
        p_plus = float(np.nansum(dt * np.maximum(mid, 0.0)))
        p_minus = float(np.nansum(dt * np.maximum(-mid, 0.0)))
    else:
        p_plus = p_minus = 0.0
    total = p_plus + p_minus

    # A1 is "the difference between the starting angle and the maximum flexion
    # (the first minimum in the goniogram)": signed, so a leg whose first
    # minimum stops ABOVE neutral gets A1 < A0. The app scorer's own R2n adds
    # the trough's absolute distance from neutral instead, which cannot go
    # below 0.625 once a trough exists; that value is not used here.
    a0 = float(p["A0_deg"])
    low = float(phi[start]) if first_tr is not None else float(np.nanmin(phi_s))
    r2n = (a0 - low) / (1.6 * a0) if a0 > 1e-3 else 0.0

    return {
        "R2n": float(r2n),
        "N": float(len(peaks)),
        "phi_max_rad": float(np.deg2rad(phi[peaks[0]])) if len(peaks) else 0.0,
        "omega_max_rad_s": float(np.deg2rad(-np.nanmin(omega))),
        "omega_min_rad_s": float(np.deg2rad(-np.nanmax(omega))),
        "f": float(p["f"]),
        "area_pct": 100.0 * abs(p_plus - p_minus) / total if total > 1e-9 else 100.0,
        # Not scored. The same count with no window bound, to show what the
        # bound costs: the window closes where swings fall under 5 % of A0,
        # which on a large swing is above the paper's 1 degree.
        "N_no_window": float(len(after_first)),
    }


def mean_params(trials: Iterable[Mapping]) -> Optional[dict]:
    """The paper's bar: the mean of each parameter over one subject's trials."""
    trials = [t for t in trials if t]
    if not trials:
        return None
    return {k: float(np.mean([t[k] for t in trials])) for k in KEYS}


def healthy_reference(subject_means: Iterable[Mapping]) -> Optional[dict]:
    """The paper's hat: the mean over the healthy group of the subject means."""
    return mean_params(subject_means)


def popovic_terms(subject: Mapping, healthy: Mapping) -> dict:
    """The seven terms of equation (1). Their sum is the PT score."""
    out = {}
    for k in RELATIVE_KEYS:
        h = float(healthy[k])
        if abs(h) < 1e-12:
            raise ValueError(f"healthy value of {k} is zero; the term is undefined")
        out[k] = abs(float(subject[k]) - h) / (N_TERMS * abs(h))
    out["area_pct"] = abs(float(subject["area_pct"]) - float(healthy["area_pct"])) / (N_TERMS * 100.0)
    return out


def popovic_score(subject: Mapping, healthy: Mapping) -> float:
    """Equation (1). `subject` is a mean over trials (or one trial's
    parameters when only one exists); `healthy` is the healthy-group mean."""
    return float(sum(popovic_terms(subject, healthy).values()))
