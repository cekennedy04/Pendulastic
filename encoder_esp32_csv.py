"""Reader and writer for the pendulum fixture logger's CSV (encoder format `esp32_csv`).

The ESP32 logger on the free-pendulum fixture writes one file per recording:

    # pendulastic-encoder v1
    # firmware=0.1.0
    # counts_per_rev=8000
    # sample_rate_hz=1000
    # zero_count=0
    # rest_count_end=1
    # truncated=0
    # index_counts=
    t_us,count
    1203456,0

`t_us` is the board's microsecond clock (not reset per file; `# board_clock_ppm`, when the hub
wrote it, is how fast that clock ran against the laptop's - times are never rescaled by it); `count` is the signed quadrature
count after x4 decoding. Design: docs/plans/2026-12-04-001-design-encoder-pendulum-fixture-hardware.md.
"""
from __future__ import annotations

import os

import numpy as np

MAGIC = "# pendulastic-encoder v1"
REQUIRED_KEYS = ("counts_per_rev", "sample_rate_hz", "zero_count")
#: A hole in the board's samples longer than this is refused. Samples are joined by straight
#: lines; across 5 ms at the top of a hard swing (60 deg at 1.5 Hz) that is under 0.02 deg,
#: against 0.3 deg for the 20 ms this used to allow.
MAX_GAP_MS = 5.0


def write_esp32_csv(path, t_us, count, *, counts_per_rev, zero_count=0, rest_count_end=None,
                    truncated=False, firmware="test", sample_rate_hz=1000, index_counts=(), extra=None) -> None:
    """Write a version 1 file. Used by tests and by synthetic data; the board writes the same."""
    rest = zero_count if rest_count_end is None else rest_count_end
    head = [MAGIC, f"# firmware={firmware}", f"# counts_per_rev={int(counts_per_rev)}",
            f"# sample_rate_hz={int(sample_rate_hz)}", f"# zero_count={int(zero_count)}",
            f"# rest_count_end={int(rest)}", f"# truncated={int(bool(truncated))}",
            "# index_counts=" + ",".join(str(int(v)) for v in index_counts)]
    head += [f"# {k}={v}" for k, v in (extra or {}).items()]
    head.append("t_us,count")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(head) + "\n")
        for t, c in zip(np.asarray(t_us), np.asarray(count)):
            f.write(f"{int(t)},{int(c)}\n")


def read_esp32_csv(path, *, counts_per_rev=None, sample_rate_hz=None, allow_truncated=False,
                   allow_signal_errors=False):
    """Return an `EncoderTrace`. `counts_per_rev` and `sample_rate_hz` are optional cross-checks
    against the file's own header (the session sheet's values): a disagreement is refused.

    A file whose board counted invalid encoder transitions is refused, because its angle is
    uncertain by two counts per event; so is one whose board did not report the count.
    `allow_signal_errors` reads it anyway (timing work, where
    a fraction of a degree does not matter); the figure is in `meta["invalid_transitions"]`."""
    from encoder_pendulum_validation import EncoderTrace, ValidationError

    name = os.path.basename(str(path))
    header: dict[str, str] = {}
    with open(path, encoding="utf-8-sig") as f:      # a byte-order mark, if an editor added one, is dropped
        first = f.readline().strip()
        if first != MAGIC:
            raise ValidationError(f"{name}: not a fixture logger file (first line is not '{MAGIC}')")
        n_head = 1
        for line in f:
            n_head += 1
            line = line.strip()
            if not line:
                continue
            if not line.startswith("#"):
                break
            key, _, value = line[1:].partition("=")
            header[key.strip()] = value.strip()
        else:
            line = ""
    if line != "t_us,count":
        raise ValidationError(f"{name}: expected the column line 't_us,count', found {line!r}")
    missing = [k for k in REQUIRED_KEYS if k not in header]
    if missing:
        raise ValidationError(f"{name}: header lacks {', '.join(missing)}")
    try:
        cpr, fs, zero = int(header["counts_per_rev"]), float(header["sample_rate_hz"]), int(header["zero_count"])
        rest = int(header.get("rest_count_end", zero))
        index = [int(v) for v in header.get("index_counts", "").split(",") if v.strip()]
    except ValueError as ex:
        raise ValidationError(f"{name}: a header value is not a number ({ex})") from ex
    if cpr <= 0 or fs <= 0:
        raise ValidationError(f"{name}: counts_per_rev and sample_rate_hz must be positive")
    for label, given, own in (("counts_per_rev", counts_per_rev, cpr), ("sample_rate_hz", sample_rate_hz, fs)):
        if given is not None and float(given) != float(own):
            raise ValidationError(f"{name}: {label} is {own:g} in the file but {given:g} was given "
                                  f"(session.json disagrees with the logger)")
    health = {}
    for key in ("missed_samples", "invalid_transitions", "damaged_lines", "board_clock_ppm"):
        try:
            health[key] = int(header[key])
        except (KeyError, ValueError):
            health[key] = None                    # an older file, or the board did not say
    # "unknown" is what the hub writes when the board did not answer: not the same as clean.
    health["health_unknown"] = "unknown" in (header.get("missed_samples"), header.get("invalid_transitions"))
    if health["health_unknown"] and not allow_signal_errors:
        raise ValidationError(f"{name}: the board did not report its signal counters for this recording (it "
                              f"restarted, or did not answer), so lost edges cannot be ruled out. Record again; "
                              f"pass allow_signal_errors to read it anyway")
    if health["invalid_transitions"] and not allow_signal_errors:
        raise ValidationError(f"{name}: the board counted {health['invalid_transitions']} invalid encoder "
                              f"transition(s) (a lost edge or noise): the angle may be off by up to "
                              f"{health['invalid_transitions'] * 2 * 360.0 / cpr:.1f} deg. Fix the signal and record "
                              f"again; pass allow_signal_errors to read it anyway")
    truncated = header.get("truncated", "0").lower() not in ("0", "false", "")
    if truncated and not allow_truncated:
        raise ValidationError(f"{name}: the recording is marked truncated (it ran to the logger's limit); "
                              f"pass allow_truncated to read it anyway")
    rows, partial = [], False
    with open(path, encoding="utf-8-sig") as f:
        lines = f.read().splitlines()[n_head:]
    for k, raw in enumerate(lines):
        raw = raw.strip()
        if not raw:
            continue
        parts = raw.split(",")
        try:
            if len(parts) != 2:
                raise ValueError(f"{len(parts)} columns")
            rows.append((int(parts[0]), int(parts[1])))
        except ValueError as ex:
            if k == len(lines) - 1:          # power was cut mid-row: keep the rest, say so
                partial = True
                break
            raise ValidationError(f"{name}: data row {k + 1} is not 't_us,count' ({ex}): {raw[:40]!r}") from ex
    if len(rows) < 2:
        raise ValidationError(f"{name}: no samples")
    data = np.asarray(rows, dtype=np.int64)
    t_us, count = data[:, 0], data[:, 1]
    dt_ms = np.diff(t_us) / 1000.0
    if dt_ms.min() <= 0:
        i = int(np.argmin(dt_ms))
        raise ValidationError(f"{name}: board time goes backwards or repeats at row {i + 2} "
                              f"({t_us[i]} then {t_us[i + 1]}): a clock wrap or a corrupt file")
    if dt_ms.max() > MAX_GAP_MS:
        i = int(np.argmax(dt_ms))
        raise ValidationError(f"{name}: a gap of {dt_ms[i]:.0f} ms in the samples at "
                              f"{(t_us[i] - t_us[0]) / 1e6:.2f} s (limit {MAX_GAP_MS:g} ms): the logger dropped data")
    measured_fs = 1000.0 / float(np.median(dt_ms))
    if abs(measured_fs - fs) > 0.02 * fs:
        raise ValidationError(f"{name}: the header says sample_rate_hz={fs:g} but the time stamps run at "
                              f"{measured_fs:.1f} Hz")
    return EncoderTrace(
        t_s=(t_us - t_us[0]) / 1e6, angle_deg=(count - zero) * 360.0 / cpr, fs_hz=fs, source=str(path),
        meta={"format": "esp32_csv", "firmware": header.get("firmware", ""), "counts_per_rev": cpr,
              "zero_count": zero, "rest_drift_counts": rest - zero,
              "max_dt_ms": float(dt_ms.max()), "index_counts": index,
              "t0_us": int(t_us[0]), "truncated": truncated, "partial_last_row": partial, **health})
