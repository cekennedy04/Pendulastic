//! Lateral swing: motion in step with the swing (sideways tip and twist
//! together), as a percentage of the flexion swing. This is the eighth parameter
//! of the Pendulastic Lateral app's score ([`crate::lateral_score`]). See
//! `docs/plans/2026-12-09-001-plan-pendulastic-lateral-app.md`.
//!
//! Ported from `pendulastic_lateral_score.lateral_from_capture` (repo root),
//! which composes the phone path of `lateral_swing_components.py`
//! (`components`, gravity for the long axis), `imu_optitrack_validation`'s
//! `_swing_window` and `imu_rotvecs`, and `workbench_engine`'s
//! `_release_time` and `_active_window_end`. The golden fixtures in
//! `tests/fixtures/gen_lateral_fixtures.py` pin this port to that reference.
//!
//! The quantity:
//!
//! ```text
//! locked_pct = 100 * hypot(tip_locked_rms, twist_locked_rms) / flex_osc_rms
//! ```
//!
//! The rotation of the phone from its zero pose is split into flexion about the
//! swing axis (fitted after the drop, from the rest pose), then a rotation
//! perpendicular to it. That rotation is resolved into sideways tip and twist
//! about the shank's long axis, which is taken to hang along gravity at rest.
//! Each series loses its running mean over one swing period. What is left is
//! regressed on the oscillating flexion, its square (mean removed) and its
//! rate, and the RMS of the fit is the part "in step with the swing". A tip
//! exactly proportional to flexion is a tilted swing axis. The fitted axis
//! absorbs it, so it reads zero by design.
//!
//! This is separate from [`crate::flex_axis::lateral_motion`] (the
//! capture-quality `lateral_fraction`), which is a different quantity and is
//! unchanged.
//!
//! Nothing here can panic on finite or non-finite input. Every refusal of the
//! reference (a `ValueError`) is a `None`.

use crate::ahrs::{Quat, Vec3};
use crate::params_json::fmt_f64;
use crate::scoring::{detect_release, median_dt, sg, SG_WINDOW_S};
use crate::signal::{find_peaks, gradient, nanmedian, polyfit1};

/// `lateral_swing_components.MIN_SAMPLES`.
pub const MIN_SAMPLES: usize = 40;
/// `lateral_swing_components.REST_SHARE`: the share of the window, at its
/// end, taken as "at rest".
pub const REST_SHARE: f64 = 0.2;
/// `lateral_swing_components.SWING_BAND_HZ`.
pub const SWING_BAND_HZ: (f64, f64) = (0.4, 2.5);
/// `lateral_swing_components.DEFAULT_PERIOD_S`.
pub const DEFAULT_PERIOD_S: f64 = 1.1;
/// `lateral_motion_by_group.MIN_FLEX_DEG`: below this much oscillating
/// flexion (RMS, deg) the share is not a number.
pub const MIN_FLEX_DEG: f64 = 3.0;

/// One trial's lateral swing and the parts it is made of.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct LateralSwing {
    /// The parameter: motion in step with the swing, % of the flexion swing.
    /// NaN (JSON `null`) when the flexion swing is under [`MIN_FLEX_DEG`].
    pub locked_pct: f64,
    /// Sideways tip in step with the swing, RMS (deg).
    pub tip_locked_rms: f64,
    /// Twist in step with the swing, RMS (deg).
    pub twist_locked_rms: f64,
    /// Oscillating flexion, RMS (deg): the swing the share is taken of.
    pub flex_osc_rms: f64,
    /// Swing period used for the running means (s).
    pub period_s: f64,
    /// Share of the rotation about the fitted swing axis (0 to 1).
    pub axis_share: f64,
    /// Orientation samples in the window.
    pub n_samples: usize,
    /// The swing window, in tick time (s).
    pub window_start_s: f64,
    pub window_end_s: f64,
}

/// `{"locked_pct":..,"tip_locked_rms":..,"twist_locked_rms":..,
/// "flex_osc_rms":..,"period_s":..,"axis_share":..,"n_samples":..,
/// "window_start_s":..,"window_end_s":..}`, or `null` when not measured.
/// A non-finite value is `null`.
pub fn lateral_swing_to_json(ls: Option<LateralSwing>) -> String {
    match ls {
        None => "null".to_string(),
        Some(l) => format!(
            "{{\"locked_pct\":{},\"tip_locked_rms\":{},\"twist_locked_rms\":{},\
             \"flex_osc_rms\":{},\"period_s\":{},\"axis_share\":{},\"n_samples\":{},\
             \"window_start_s\":{},\"window_end_s\":{}}}",
            fmt_f64(l.locked_pct),
            fmt_f64(l.tip_locked_rms),
            fmt_f64(l.twist_locked_rms),
            fmt_f64(l.flex_osc_rms),
            fmt_f64(l.period_s),
            fmt_f64(l.axis_share),
            l.n_samples,
            fmt_f64(l.window_start_s),
            fmt_f64(l.window_end_s),
        ),
    }
}

/// `pendulastic_lateral_score.lateral_from_capture`.
///
/// `t` are tick times (s), `angle_deg` the replayed swing angle on the same
/// ticks, `quats` the filter's orientation per tick (`[w, x, y, z]`, NaN rows
/// where it had no state yet), `q_zero` the zero pose and `g_zero` gravity in
/// the phone's frame at the zero. `None` when the trial cannot be measured.
pub fn lateral_from_capture(
    t: &[f64],
    angle_deg: &[f64],
    quats: &[Quat],
    q_zero: Quat,
    g_zero: Option<Vec3>,
) -> Option<LateralSwing> {
    if t.len() != angle_deg.len() || t.len() != quats.len() {
        return None;
    }
    let g = g_zero?;
    let (w0, w1) = swing_window(t, angle_deg)?;
    let rv = rotvecs_from_zero(quats, q_zero)?;
    let mask: Vec<bool> = t.iter().map(|&x| x >= w0 && x <= w1).collect();
    let c = components(t, &rv, &mask, g)?;
    let both = c.tip_locked_rms.hypot(c.twist_locked_rms);
    let pct = if c.flex_osc_rms.is_finite() && c.flex_osc_rms >= MIN_FLEX_DEG {
        100.0 * both / c.flex_osc_rms
    } else {
        f64::NAN
    };
    Some(LateralSwing {
        locked_pct: pct,
        tip_locked_rms: c.tip_locked_rms,
        twist_locked_rms: c.twist_locked_rms,
        flex_osc_rms: c.flex_osc_rms,
        period_s: c.period_s,
        axis_share: c.axis_share,
        n_samples: c.n_samples,
        window_start_s: w0,
        window_end_s: w1,
    })
}

// ---- the swing window ------------------------------------------------------

/// `imu_optitrack_validation._swing_window`: (release time, end of active
/// oscillation), or `None`.
pub fn swing_window(t: &[f64], y: &[f64]) -> Option<(f64, f64)> {
    let (tf, yf): (Vec<f64>, Vec<f64>) = t
        .iter()
        .zip(y)
        .filter(|(a, b)| a.is_finite() && b.is_finite())
        .map(|(a, b)| (*a, *b))
        .unzip();
    if tf.len() < 40 {
        return None;
    }
    // `workbench_engine._release_time`: the scorer's own detector on the
    // smoothed curve (its own finite filter is a no-op here).
    let ys = sg(&yf, median_dt(&tf), SG_WINDOW_S, 3);
    let rel = tf[detect_release(&tf, &ys, 0.6)];
    let end = tf[active_window_end(&tf, &yf)];
    if end <= rel {
        return None;
    }
    Some((rel, end))
}

/// `workbench_engine._active_window_end`.
pub fn active_window_end(t: &[f64], angle: &[f64]) -> usize {
    let n = t.len();
    if n < 4 {
        return n.saturating_sub(1);
    }
    let diffs: Vec<f64> = t.windows(2).map(|w| w[1] - w[0]).collect();
    let fs = 1.0 / nanmedian(&diffs);
    let (mut lo, mut hi) = (f64::INFINITY, f64::NEG_INFINITY);
    for &a in angle {
        if a.is_finite() {
            lo = lo.min(a);
            hi = hi.max(a);
        }
    }
    let span = hi - lo;
    let prom = if span > 0.0 { (0.05 * span).max(2.0) } else { 2.0 };
    // Python's int() truncates toward zero.
    let min_dist = ((fs * 0.3) as i64).max(3) as usize;
    let neg: Vec<f64> = angle.iter().map(|a| -a).collect();
    let troughs = find_peaks(&neg, None, Some(min_dist), Some(prom));
    let peaks = find_peaks(angle, None, Some(min_dist), Some(prom));
    let last = troughs.iter().chain(&peaks).copied().max();
    match last {
        None => n - 1,
        Some(i) => {
            // Saturating: a zero median dt makes fs infinite and buf
            // i64::MAX (Python raises there; the app's tick grid is uniform).
            let buf = (fs * 0.5) as i64;
            ((i as i64).saturating_add(buf) as usize).min(n - 1)
        }
    }
}

// ---- rotations (scipy.spatial.transform.Rotation, [w, x, y, z]) ------------

fn qnorm(q: Quat) -> Option<Quat> {
    let n = (q[0] * q[0] + q[1] * q[1] + q[2] * q[2] + q[3] * q[3]).sqrt();
    if !n.is_finite() || n <= 0.0 {
        return None;
    }
    Some([q[0] / n, q[1] / n, q[2] / n, q[3] / n])
}

fn qmul(a: Quat, b: Quat) -> Quat {
    crate::ahrs::qmul(a, b)
}

fn qinv(q: Quat) -> Quat {
    [q[0], -q[1], -q[2], -q[3]]
}

/// `Rotation.from_rotvec(v).as_quat()`, as `[w, x, y, z]`.
fn from_rotvec(v: Vec3) -> Quat {
    let a = norm3(v);
    let scale = if a <= 1e-3 {
        let a2 = a * a;
        0.5 - a2 / 48.0 + a2 * a2 / 3840.0
    } else {
        (a / 2.0).sin() / a
    };
    [(a / 2.0).cos(), scale * v[0], scale * v[1], scale * v[2]]
}

/// `Rotation.as_rotvec()` of a unit quaternion.
fn as_rotvec(q: Quat) -> Vec3 {
    let q = if q[0] < 0.0 { [-q[0], -q[1], -q[2], -q[3]] } else { q };
    let v = [q[1], q[2], q[3]];
    let angle = 2.0 * norm3(v).atan2(q[0]);
    let scale = if angle <= 1e-3 {
        let a2 = angle * angle;
        2.0 + a2 / 12.0 + 7.0 * a2 * a2 / 2880.0
    } else {
        angle / (angle / 2.0).sin()
    };
    [scale * v[0], scale * v[1], scale * v[2]]
}

/// `Rotation.apply(v)`.
fn apply(q: Quat, v: Vec3) -> Vec3 {
    let p = qmul(qmul(q, [0.0, v[0], v[1], v[2]]), qinv(q));
    [p[1], p[2], p[3]]
}

/// `imu_optitrack_validation.imu_rotvecs`: the rotation vector of the phone
/// from its zero pose, in the phone's frame at zero. NaN rows where the
/// filter had no state. `None` for an unusable zero pose.
pub fn rotvecs_from_zero(quats: &[Quat], q_zero: Quat) -> Option<Vec<Vec3>> {
    let z = qnorm(q_zero)?;
    let zi = qinv(z);
    Some(
        quats
            .iter()
            .map(|q| {
                if !q.iter().all(|x| x.is_finite()) {
                    return [f64::NAN; 3];
                }
                match qnorm(*q) {
                    Some(qn) => as_rotvec(qmul(zi, qn)),
                    None => [f64::NAN; 3],
                }
            })
            .collect(),
    )
}

// ---- small linear algebra ----------------------------------------------------

fn norm3(v: Vec3) -> f64 {
    (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).sqrt()
}

fn dot3(a: Vec3, b: Vec3) -> f64 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

fn cross3(a: Vec3, b: Vec3) -> Vec3 {
    [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]
}

/// `lateral_swing_components._unit`.
fn unit(v: Vec3) -> Option<Vec3> {
    let n = norm3(v);
    if !n.is_finite() || n <= 0.0 {
        return None;
    }
    Some([v[0] / n, v[1] / n, v[2] / n])
}

/// Eigen-decomposition of a symmetric N x N matrix by cyclic Jacobi
/// rotations. Returns (eigenvalues, eigenvectors as columns), ascending, as
/// `np.linalg.eigh` orders them. The sign of a vector is arbitrary in both,
/// and nothing here depends on it: every quantity read off the axis is a size.
fn eigh<const N: usize>(m: [[f64; N]; N]) -> Option<([f64; N], [[f64; N]; N])> {
    let mut a = m;
    let mut v = [[0.0; N]; N];
    for (i, row) in v.iter_mut().enumerate() {
        row[i] = 1.0;
    }
    for _sweep in 0..100 {
        let mut off = 0.0;
        for (p, row) in a.iter().enumerate() {
            for (q, x) in row.iter().enumerate() {
                if p != q {
                    off += x * x;
                }
            }
        }
        if !off.is_finite() {
            return None;
        }
        if off == 0.0 {
            break;
        }
        for p in 0..N {
            for q in p + 1..N {
                let apq = a[p][q];
                if apq == 0.0 {
                    continue;
                }
                let theta = (a[q][q] - a[p][p]) / (2.0 * apq);
                let t = theta.signum() / (theta.abs() + (theta * theta + 1.0).sqrt());
                let t = if theta == 0.0 { 1.0 } else { t };
                let c = 1.0 / (t * t + 1.0).sqrt();
                let s = t * c;
                for row in a.iter_mut() {
                    let akp = row[p];
                    let akq = row[q];
                    row[p] = c * akp - s * akq;
                    row[q] = s * akp + c * akq;
                }
                let (rp, rq) = (a[p], a[q]);
                for k in 0..N {
                    a[p][k] = c * rp[k] - s * rq[k];
                    a[q][k] = s * rp[k] + c * rq[k];
                }
                for row in v.iter_mut() {
                    let vkp = row[p];
                    let vkq = row[q];
                    row[p] = c * vkp - s * vkq;
                    row[q] = s * vkp + c * vkq;
                }
            }
        }
    }
    let mut order: Vec<usize> = (0..N).collect();
    order.sort_by(|&i, &j| a[i][i].total_cmp(&a[j][j]));
    let mut w = [0.0; N];
    let mut vecs = [[0.0; N]; N];
    for (col, &k) in order.iter().enumerate() {
        w[col] = a[k][k];
        for r in 0..N {
            vecs[r][col] = v[r][k];
        }
    }
    Some((w, vecs))
}

/// `Rotation.mean()` of unit quaternions: the eigenvector of the largest
/// eigenvalue of sum(q q^T).
fn quat_mean(qs: &[Quat]) -> Option<Quat> {
    if qs.is_empty() {
        return None;
    }
    let mut k = [[0.0; 4]; 4];
    for q in qs {
        for r in 0..4 {
            for c in 0..4 {
                k[r][c] += q[r] * q[c];
            }
        }
    }
    let (_, v) = eigh(k)?;
    qnorm([v[0][3], v[1][3], v[2][3], v[3][3]])
}

// ---- numpy helpers -------------------------------------------------------------

/// `np.interp(x, xp, fp)`: linear, clamped to the end values.
fn interp(x: f64, xp: &[f64], fp: &[f64]) -> f64 {
    let n = xp.len();
    if n == 0 {
        return f64::NAN;
    }
    if x <= xp[0] {
        return fp[0];
    }
    if x >= xp[n - 1] {
        return fp[n - 1];
    }
    // Largest j with xp[j] <= x.
    let j = xp.partition_point(|&v| v <= x) - 1;
    let dx = xp[j + 1] - xp[j];
    if dx == 0.0 {
        return fp[j];
    }
    let slope = (fp[j + 1] - fp[j]) / dx;
    slope * (x - xp[j]) + fp[j]
}

/// `np.arange(start, stop, step)`.
fn arange(start: f64, stop: f64, step: f64) -> Vec<f64> {
    let len = ((stop - start) / step).ceil();
    if !len.is_finite() || len <= 0.0 {
        return Vec::new();
    }
    (0..len as usize).map(|i| start + i as f64 * step).collect()
}

fn median_diff(t: &[f64]) -> f64 {
    let d: Vec<f64> = t.windows(2).map(|w| w[1] - w[0]).collect();
    nanmedian(&d)
}

/// Python's round(): half to even.
fn round_half_even(x: f64) -> f64 {
    let r = x.round();
    if (x - x.trunc()).abs() == 0.5 {
        2.0 * (x / 2.0).round()
    } else {
        r
    }
}

fn rms(y: &[f64]) -> f64 {
    if y.is_empty() {
        return f64::NAN;
    }
    (y.iter().map(|v| v * v).sum::<f64>() / y.len() as f64).sqrt()
}

// ---- splitting one series in time ----------------------------------------------

/// `lateral_swing_components.swing_period`.
pub fn swing_period(t: &[f64], flex: &[f64]) -> f64 {
    let n_t = t.len();
    if n_t < MIN_SAMPLES {
        return DEFAULT_PERIOD_S;
    }
    let span = t[n_t - 1] - t[0];
    if span <= 2.0 / SWING_BAND_HZ.1 {
        return DEFAULT_PERIOD_S;
    }
    let dt = median_diff(t);
    if !(dt.is_finite() && dt > 0.0) {
        return DEFAULT_PERIOD_S;
    }
    let grid = arange(t[0], t[n_t - 1], dt);
    if grid.len() < 2 {
        return DEFAULT_PERIOD_S;
    }
    let mut y: Vec<f64> = grid.iter().map(|&g| interp(g, t, flex)).collect();
    if let Some((slope, icept)) = polyfit1(&grid, &y) {
        for (yi, g) in y.iter_mut().zip(&grid) {
            *yi -= slope * g + icept;
        }
    }
    let m = y.len();
    // np.hanning(M)
    let win: Vec<f64> = if m == 1 {
        vec![1.0]
    } else {
        (0..m)
            .map(|k| 0.5 - 0.5 * (2.0 * std::f64::consts::PI * k as f64 / (m - 1) as f64).cos())
            .collect()
    };
    let yw: Vec<f64> = y.iter().zip(&win).map(|(a, b)| a * b).collect();
    let n = m.max(round_half_even(40.0 / dt) as usize);
    // Only the bins inside the band are needed: a direct DFT over those.
    let mut best: Option<(f64, f64)> = None; // (magnitude, frequency)
    for k in 0..=n / 2 {
        let freq = k as f64 / (n as f64 * dt);
        if freq < SWING_BAND_HZ.0 || freq > SWING_BAND_HZ.1 {
            continue;
        }
        let (mut re, mut im) = (0.0, 0.0);
        for (j, v) in yw.iter().enumerate() {
            // (j * k) mod n keeps the phase argument small and exact.
            let ph = 2.0 * std::f64::consts::PI * ((j * k) % n) as f64 / n as f64;
            re += v * ph.cos();
            im -= v * ph.sin();
        }
        let mag = re.hypot(im);
        if best.is_none_or(|(b, _)| mag > b) {
            best = Some((mag, freq));
        }
    }
    match best {
        Some((mag, freq)) if mag > 0.0 => 1.0 / freq,
        _ => DEFAULT_PERIOD_S,
    }
}

/// `lateral_swing_components.running_mean`.
pub fn running_mean(t: &[f64], y: &[f64], width_s: f64) -> Vec<f64> {
    let n_t = t.len();
    if n_t < 2 {
        return y.to_vec();
    }
    let dt = median_diff(t);
    let grid = arange(t[0], t[n_t - 1] + dt / 2.0, dt);
    if grid.is_empty() {
        return y.to_vec();
    }
    let g: Vec<f64> = grid.iter().map(|&x| interp(x, t, y)).collect();
    let half = (round_half_even(width_s / dt / 2.0) as i64).max(1);
    let len = g.len() as i64;
    let mut c = vec![0.0; g.len() + 1];
    for (i, v) in g.iter().enumerate() {
        c[i + 1] = c[i] + v;
    }
    let means: Vec<f64> = (0..len)
        .map(|i| {
            let lo = (i - half).clamp(0, len) as usize;
            let hi = (i + half + 1).clamp(0, len) as usize;
            (c[hi] - c[lo]) / (hi - lo) as f64
        })
        .collect();
    t.iter().map(|&x| interp(x, &grid, &means)).collect()
}

/// The `locked_rms` of `lateral_swing_components.split_series`: RMS of the
/// least-squares fit of the de-meaned series on the oscillating flexion, its
/// square (mean removed) and its rate, each column scaled to unit RMS.
pub fn locked_rms(t: &[f64], y: &[f64], flex: &[f64], period_s: f64) -> f64 {
    let n = t.len();
    if n == 0 {
        return f64::NAN;
    }
    let slow = running_mean(t, y, period_s);
    let fast: Vec<f64> = y.iter().zip(&slow).map(|(a, b)| a - b).collect();
    let fm = running_mean(t, flex, period_s);
    let f_osc: Vec<f64> = flex.iter().zip(&fm).map(|(a, b)| a - b).collect();
    let rate = gradient(&f_osc, t);
    let sq_mean = f_osc.iter().map(|v| v * v).sum::<f64>() / n as f64;
    let cols: [Vec<f64>; 3] = [
        f_osc.clone(),
        f_osc.iter().map(|v| v * v - sq_mean).collect(),
        rate,
    ];
    let mut kept: Vec<Vec<f64>> = Vec::new();
    for col in cols.iter() {
        let scale = (col.iter().map(|v| v * v).sum::<f64>() / n as f64).sqrt();
        if scale > 1e-9 {
            kept.push(col.iter().map(|v| v / scale).collect());
        }
    }
    if kept.is_empty() {
        return 0.0;
    }
    let fitted = project(&kept, &fast);
    rms(&fitted)
}

/// Projection of `y` onto the span of `cols` (the fitted values of
/// `np.linalg.lstsq` with its default cut-off): the pseudo-inverse of the
/// Gram matrix, dropping directions whose singular value is under
/// eps * max(M, N) * the largest.
fn project(cols: &[Vec<f64>], y: &[f64]) -> Vec<f64> {
    let k = cols.len();
    let n = y.len();
    let mut gram = [[0.0; 3]; 3];
    let mut xty = [0.0; 3];
    for i in 0..k {
        for j in 0..k {
            gram[i][j] = cols[i].iter().zip(&cols[j]).map(|(a, b)| a * b).sum();
        }
        xty[i] = cols[i].iter().zip(y).map(|(a, b)| a * b).sum();
    }
    // Unused rows and columns are zero; they come out as zero eigenvalues and
    // are cut below.
    let Some((w, v)) = eigh(gram) else {
        return vec![f64::NAN; n];
    };
    let smax = w.iter().cloned().fold(0.0_f64, f64::max).max(0.0).sqrt();
    let cut = f64::EPSILON * (n.max(k) as f64) * smax;
    let mut beta = [0.0; 3];
    for e in 0..3 {
        let s = w[e].max(0.0).sqrt();
        if s <= cut || s == 0.0 {
            continue;
        }
        let proj: f64 = (0..3).map(|r| v[r][e] * xty[r]).sum::<f64>() / w[e];
        for (r, b) in beta.iter_mut().enumerate() {
            *b += v[r][e] * proj;
        }
    }
    (0..n)
        .map(|i| (0..k).map(|c| cols[c][i] * beta[c]).sum())
        .collect()
}

// ---- the components -------------------------------------------------------------

struct Components {
    n_samples: usize,
    axis_share: f64,
    period_s: f64,
    flex_osc_rms: f64,
    tip_locked_rms: f64,
    twist_locked_rms: f64,
}

/// `_axis_from_rest`: the principal axis of the rotation from the mean rest
/// pose, over the rows `use_rows` selects, and its share.
fn axis_from_rest(rots: &[Quat], rest: &[bool], use_rows: &[bool]) -> Option<(Vec3, f64)> {
    let rest_q: Vec<Quat> = rots
        .iter()
        .zip(rest)
        .filter(|(_, &r)| r)
        .map(|(q, _)| *q)
        .collect();
    let mean_inv = qinv(quat_mean(&rest_q)?);
    let mut m = [[0.0; 3]; 3];
    for (q, &u) in rots.iter().zip(use_rows) {
        if !u {
            continue;
        }
        let r = as_rotvec(qmul(*q, mean_inv));
        for i in 0..3 {
            for j in 0..3 {
                m[i][j] += r[i] * r[j];
            }
        }
    }
    let (w, v) = eigh(m)?;
    let total = w[0] + w[1] + w[2];
    if !total.is_finite() || total <= 0.0 {
        return None;
    }
    Some(([v[0][2], v[1][2], v[2][2]], w[2] / total))
}

fn rest_mask(t: &[f64]) -> Vec<bool> {
    let (t0, t1) = (t[0], t[t.len() - 1]);
    t.iter().map(|&x| x >= t1 - REST_SHARE * (t1 - t0)).collect()
}

/// `swing_axis`.
fn swing_axis(t: &[f64], rots: &[Quat]) -> Option<(Vec3, f64)> {
    if t.len() < 8 {
        return None;
    }
    let rest = rest_mask(t);
    let everything = vec![true; t.len()];
    let (axis, share) = axis_from_rest(rots, &rest, &everything)?;
    let (flex_rad, _) = swing_twist(rots, axis)?;
    let flex: Vec<f64> = flex_rad.iter().map(|f| f.to_degrees()).collect();
    let start = t[0] + swing_period(t, &flex);
    let later: Vec<bool> = t.iter().map(|&x| x >= start).collect();
    let n_later = later.iter().filter(|&&b| b).count();
    let (mut lo, mut hi) = (f64::INFINITY, f64::NEG_INFINITY);
    for (f, &l) in flex.iter().zip(&later) {
        if l {
            lo = lo.min(*f);
            hi = hi.max(*f);
        }
    }
    if n_later >= MIN_SAMPLES && hi - lo >= 2.0 * MIN_FLEX_DEG {
        return axis_from_rest(rots, &rest, &later);
    }
    Some((axis, share))
}

/// `swing_twist`: (flexion about `axis` in rad, then the perpendicular
/// rotation as a rotation vector), R = R_perp * R_axis(flex).
fn swing_twist(rots: &[Quat], axis: Vec3) -> Option<(Vec<f64>, Vec<Vec3>)> {
    let a = unit(axis)?;
    let mut flex = Vec::with_capacity(rots.len());
    let mut perp = Vec::with_capacity(rots.len());
    for q in rots {
        let along = q[1] * a[0] + q[2] * a[1] + q[3] * a[2];
        let f = 2.0 * along.atan2(q[0]);
        let pi = std::f64::consts::PI;
        let f = (f + pi).rem_euclid(2.0 * pi) - pi;
        let r_axis = from_rotvec([f * a[0], f * a[1], f * a[2]]);
        perp.push(as_rotvec(qmul(*q, qinv(r_axis))));
        flex.push(f);
    }
    Some((flex, perp))
}

fn components(t: &[f64], rv: &[Vec3], mask: &[bool], gravity: Vec3) -> Option<Components> {
    let mut tt = Vec::new();
    let mut rots = Vec::new();
    for ((&ti, r), &m) in t.iter().zip(rv).zip(mask) {
        if m && r.iter().all(|x| x.is_finite()) {
            tt.push(ti);
            // `Rotation.from_rotvec`, as the reference rebuilds them.
            rots.push(from_rotvec(*r));
        }
    }
    if tt.len() < MIN_SAMPLES {
        return None;
    }
    let (axis, share) = swing_axis(&tt, &rots)?;
    let a = unit(axis)?;
    let (flex_rad, _) = swing_twist(&rots, a)?;
    let flex_deg: Vec<f64> = flex_rad.iter().map(|f| f.to_degrees()).collect();
    let rest = rest_mask(&tt);

    // long_axis_from_gravity
    let g = unit([
        gravity[0] - dot3(gravity, a) * a[0],
        gravity[1] - dot3(gravity, a) * a[1],
        gravity[2] - dot3(gravity, a) * a[2],
    ])?;
    let rest_flex: Vec<f64> = flex_deg
        .iter()
        .zip(&rest)
        .filter(|(_, &r)| r)
        .map(|(f, _)| *f)
        .collect();
    let f_rest = nanmedian(&rest_flex).to_radians();
    let long0 = apply(from_rotvec([-f_rest * a[0], -f_rest * a[1], -f_rest * a[2]]), g);

    // tip_and_twist
    let l0 = unit([
        long0[0] - dot3(long0, a) * a[0],
        long0[1] - dot3(long0, a) * a[1],
        long0[2] - dot3(long0, a) * a[2],
    ])?;
    let (flex2, perp) = swing_twist(&rots, a)?;
    let mut flex = Vec::with_capacity(tt.len());
    let mut tip = Vec::with_capacity(tt.len());
    let mut twist = Vec::with_capacity(tt.len());
    for (f, p) in flex2.iter().zip(&perp) {
        let carried = apply(from_rotvec([f * a[0], f * a[1], f * a[2]]), l0);
        let side = cross3(a, carried);
        flex.push(f.to_degrees());
        tip.push(dot3(*p, side).to_degrees());
        twist.push(dot3(*p, carried).to_degrees());
    }

    let period = swing_period(&tt, &flex);
    let fm = running_mean(&tt, &flex, period);
    let osc: Vec<f64> = flex.iter().zip(&fm).map(|(a, b)| a - b).collect();
    Some(Components {
        n_samples: tt.len(),
        axis_share: share,
        period_s: period,
        flex_osc_rms: rms(&osc),
        tip_locked_rms: locked_rms(&tt, &tip, &flex, period),
        twist_locked_rms: locked_rms(&tt, &twist, &flex, period),
    })
}
