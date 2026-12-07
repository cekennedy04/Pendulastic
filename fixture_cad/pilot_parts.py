"""Printed parts for the encoder-pendulum PILOT (phone only, no weights).

No part is longer than 250 mm (the printer's limit). The arm is two 250 mm pieces that overlap
and bolt together, so its length can be changed in 25 mm steps.

The arm hangs directly on the encoder's flange, so the encoder's own bearing carries the arm
and the phone (about 0.4 kg). That is a pilot shortcut: the approved design
(docs/plans/2026-12-04-001-design-encoder-pendulum-fixture-hardware.md) keeps the load off the
encoder with a separate shaft and bearings, and is still required before any weights go on.

Every dimension is a constant below; change it and re-run:
    python fixture_cad/pilot_parts.py            # writes fixture_cad/out/*.stl and preview SVGs
All sizes in millimetres. Values marked GUESS have not been measured on the real part.
"""
import math
import os

import cadquery as cq
from cadquery import exporters

# ── encoder (Orange 3806-OPTI-600-AB-OC) ──
ENC_BODY_D = 38.0          # the "3806" name says 38; the owner's ruler says about 35. Settle with the gauge.
ENC_BOSS_D = 20.0          # GUESS
FLANGE_HOLES = 4           # owner, 2026-12-04
FLANGE_PCD = 20.0          # owner, 2026-12-04: "2 cm apart", taken as opposite holes; ruler, check with the gauge
FLANGE_HOLE_D = 3.4        # M3 clearance, GUESS
FIT = 0.4                  # printing clearance on bores

# ── bench bracket ──
BASE = (90.0, 70.0, 8.0)   # along bench edge, into the bench, thickness
RING_W, RING_DEPTH, RING_WALL = 60.0, 30.0, 10.0
AXIS_Z = BASE[2] + 6.0 + ENC_BODY_D / 2          # shaft height above the bench top

# ── arm ──
ARM_W, ARM_T = 24.0, 10.0
MAX_PRINT = 250.0          # owner, 2026-12-04: the longest part the printer can make
HUB_D = 40.0
ARM_TIP_R = MAX_PRINT - HUB_D / 2                # upper piece: hub plus bar is exactly 250 mm
HOLE_PITCH = 25.0
ARM_HOLES_R = tuple(50.0 + HOLE_PITCH * k for k in range(7))      # 50 .. 200 mm from the pivot
EXT_LEN = MAX_PRINT                              # lower piece, bolts onto the upper one
EXT_HOLES = tuple(25.0 + HOLE_PITCH * k for k in range(9))        # 25 .. 225 mm from its top end
# The two pieces overlap and are joined by two or three M4 bolts through matching holes.
# Sliding the lower piece one hole changes the arm length by 25 mm: tip at 275 to 375 mm.
# The cradle bolts to either piece through any two holes 50 mm apart.

# ── phone cradle ──
PHONE_W = (64.0, 85.0)     # narrowest bare iPhone to widest in a case
JAW_H, JAW_LEAN_DEG = 16.0, 20.0
PLATE_T, PLATE_LEN = 6.5, 110.0
M4, M4_HEAD, M4_NUT_AF = 4.5, 8.5, 7.2

# ── release pegs ──
PEG_R, PEG_D = 40.0, 5.2   # M5 bolts as pegs; inside the cradle's innermost position so they never meet it
PEG_ANGLES = (20.0, 40.0, 60.0)


def bracket():
    bx, by, bz = BASE
    base = cq.Workplane("XY").box(bx, by, bz, centered=(True, False, False)).translate((0, -by, 0))
    top = AXIS_Z + ENC_BODY_D / 2 + RING_WALL
    ring = (cq.Workplane("XY").box(RING_W, RING_DEPTH, top - bz, centered=(True, False, False))
            .translate((0, -RING_DEPTH, bz)))
    body = base.union(ring)
    bore = (cq.Workplane("XZ").center(0, AXIS_Z).circle((ENC_BODY_D + FIT) / 2).extrude(RING_DEPTH + 2)
            .translate((0, 1, 0)))
    slot = cq.Workplane("XY").box(3.0, RING_DEPTH + 2, RING_WALL + 4, centered=(True, False, False)) \
        .translate((0, -RING_DEPTH - 1, AXIS_Z + ENC_BODY_D / 2 - 2))
    pinch = (cq.Workplane("YZ").center(-RING_DEPTH / 2, top - RING_WALL / 2).circle(M4 / 2)
             .extrude(RING_W + 2).translate((-RING_W / 2 - 1, 0, 0)))
    body = body.cut(bore).cut(slot).cut(pinch)
    for x in (-24.0, 24.0):                       # peg-plate screws, M4 right through
        body = body.cut(cq.Workplane("XZ").center(x, bz + 6).circle(M4 / 2).extrude(RING_DEPTH + 2)
                        .translate((0, 1, 0)))
    for x in (-32.0, 32.0):                       # optional screws into a board
        body = body.cut(cq.Workplane("XY").center(x, -by + 14).circle(2.6).extrude(bz + 1))
    return body


def arm():
    """Upper piece: hub for the encoder flange and a bar with a hole every 25 mm."""
    a = cq.Workplane("XY").circle(HUB_D / 2).extrude(ARM_T)
    reach = ARM_TIP_R - ARM_W / 2
    bar = cq.Workplane("XY").center(0, -reach / 2).rect(ARM_W, reach).extrude(ARM_T)
    tip = cq.Workplane("XY").center(0, -reach).circle(ARM_W / 2).extrude(ARM_T)
    a = a.union(bar).union(tip)
    a = a.cut(cq.Workplane("XY").circle(3.3).extrude(ARM_T))            # shaft tip clearance
    for k in range(FLANGE_HOLES):
        t = 2 * math.pi * k / FLANGE_HOLES + math.pi / 4
        a = a.cut(cq.Workplane("XY").center(FLANGE_PCD / 2 * math.cos(t), FLANGE_PCD / 2 * math.sin(t))
                  .circle(FLANGE_HOLE_D / 2).extrude(ARM_T))
    for r in ARM_HOLES_R:
        a = a.cut(cq.Workplane("XY").center(0, -r).circle(M4 / 2).extrude(ARM_T))
    for r in (100, 200):                                                 # marks at 100 and 200 mm
        a = a.cut(cq.Workplane("XY").center(ARM_W / 2 - 2, -r).rect(4, 0.8).extrude(0.6)
                  .translate((0, 0, ARM_T - 0.6)))
    return a


def arm_extension():
    """Lower piece: a plain bar, its top end at y = 0, a hole every 25 mm."""
    half = ARM_W / 2
    e = cq.Workplane("XY").center(0, -EXT_LEN / 2).rect(ARM_W, EXT_LEN - ARM_W).extrude(ARM_T)
    for y in (-half, -(EXT_LEN - half)):
        e = e.union(cq.Workplane("XY").center(0, y).circle(half).extrude(ARM_T))
    for y in EXT_HOLES:
        e = e.cut(cq.Workplane("XY").center(0, -y).circle(M4 / 2).extrude(ARM_T))
    e = e.cut(cq.Workplane("XY").center(0, -4.0).rect(6, 0.8).extrude(0.6).translate((0, 0, ARM_T - 0.6)))  # top mark
    return e


def _jaw_profile(width, inner_at_left):
    """Cross-section of a jaw: the inner face leans over the phone and presses it onto the plate."""
    lean = JAW_H * math.tan(math.radians(JAW_LEAN_DEG))
    pts = [(0, 0), (width, 0), (width, JAW_H), (-lean, JAW_H)] if inner_at_left else \
          [(0, 0), (width, 0), (width + lean, JAW_H), (0, JAW_H)]
    return pts


FIXED_FACE_X = -37.0       # inner face of the fixed jaw; the arm centre line is x = 0
JAW_SCREW_X = 46.0


def cradle():
    x0, x1 = FIXED_FACE_X - 10.0, 62.0
    plate = cq.Workplane("XY").box(x1 - x0, PLATE_LEN, PLATE_T, centered=(False, True, False)).translate((x0, 0, 0))
    fixed = (cq.Workplane("XZ").polyline(_jaw_profile(10.0, False)).close().extrude(PLATE_LEN)
             .translate((x0, PLATE_LEN / 2, PLATE_T)))
    stop = cq.Workplane("XY").box(FIXED_FACE_X * -1 + 20, 6.0, 10.0, centered=(False, False, False)) \
        .translate((FIXED_FACE_X, -PLATE_LEN / 2, PLATE_T))
    c = plate.union(fixed).union(stop)
    for x in (-(ARM_W + FIT) / 2 - 4.0, (ARM_W + FIT) / 2):              # rails that straddle the arm
        c = c.union(cq.Workplane("XY").box(4.0, PLATE_LEN, 6.0, centered=(False, True, False)).translate((x, 0, -6.0)))
    for y in (-25.0, 25.0):                                              # bolts to the arm, heads sunk
        c = c.cut(cq.Workplane("XY").center(0, y).circle(M4 / 2).extrude(PLATE_T))
        c = c.cut(cq.Workplane("XY").center(0, y).circle(M4_HEAD / 2).extrude(3.2).translate((0, 0, PLATE_T - 3.2)))
    for y in (-30.0, 30.0):                                              # moving-jaw screws, nut trapped below
        c = c.cut(cq.Workplane("XY").center(JAW_SCREW_X, y).circle(M4 / 2).extrude(PLATE_T))
        c = c.cut(cq.Workplane("XY").center(JAW_SCREW_X, y).polygon(6, M4_NUT_AF / math.cos(math.pi / 6)).extrude(3.4))
    c = c.cut(cq.Workplane("XY").center(x0 + 5, PLATE_LEN / 2 - 6).circle(2.5).extrude(PLATE_T + JAW_H))   # tether
    return c


JAW_W = 34.0


def moving_jaw():
    j = (cq.Workplane("XZ").polyline(_jaw_profile(JAW_W, True)).close().extrude(PLATE_LEN - 8)
         .translate((0, (PLATE_LEN - 8) / 2, 0)))
    travel = PHONE_W[1] - PHONE_W[0]
    for y in (-30.0, 30.0):
        j = j.cut(cq.Workplane("XY").center(JAW_W / 2, y).slot2D(travel + M4 + 1.0, M4).extrude(JAW_H))
        j = j.cut(cq.Workplane("XY").center(JAW_W / 2, y).slot2D(travel + M4_HEAD + 1.0, M4_HEAD).extrude(6.0)
                  .translate((0, 0, JAW_H - 6.0)))
    return j


def peg_positions():
    out = []
    off = ARM_W / 2 + PEG_D / 2                   # the arm's edge rests on the peg
    for a in PEG_ANGLES:
        t = math.radians(a)
        out.append((PEG_R * math.sin(t) + off * math.cos(t), -PEG_R * math.cos(t) + off * math.sin(t)))
    return out


def peg_plate():
    pegs = peg_positions()
    xs, zs = [p[0] for p in pegs], [p[1] for p in pegs]
    x0, x1 = -35.0, max(xs) + 10.0
    z0, z1 = min(zs) - 10.0, ENC_BOSS_D / 2 + 8.0           # relative to the shaft axis
    p = cq.Workplane("XY").box(x1 - x0, z1 - z0, 5.0, centered=False).translate((x0, z0, 0))
    p = p.cut(cq.Workplane("XY").circle((ENC_BOSS_D + 2.0) / 2).extrude(5.0))
    for x in (-24.0, 24.0):
        p = p.cut(cq.Workplane("XY").center(x, BASE[2] + 6 - AXIS_Z).circle(M4 / 2).extrude(5.0))
    for x, z in pegs:
        p = p.cut(cq.Workplane("XY").center(x, z).circle(PEG_D / 2).extrude(5.0))
    return p


BAND_PLATE = (85.0, 170.0, 6.5)   # GUESS: wide and long enough for a running armband's pocket


def armband_plate():
    """A stiff paddle the owner's running armband wraps around (owner, 2026-12-06). It bolts to
    the arm like the cradle. The band, not the plate, holds the phone, so the phone can shift a
    little against the arm: record which mount was used for every swing."""
    w, l, t = BAND_PLATE
    c = cq.Workplane("XY").box(w, l, t, centered=(True, True, False)).edges("|Z").fillet(10.0)
    c = c.edges(">Z").fillet(1.5)                                        # no sharp edge under the strap
    for x in (-(ARM_W + FIT) / 2 - 4.0, (ARM_W + FIT) / 2):              # rails that straddle the arm
        c = c.union(cq.Workplane("XY").box(4.0, l - 30.0, 6.0, centered=(False, True, False)).translate((x, 0, -6.0)))
    for y in (-50.0, 0.0, 50.0):                                         # bolts to the arm, heads sunk
        c = c.cut(cq.Workplane("XY").center(0, y).circle(M4 / 2).extrude(t))
        c = c.cut(cq.Workplane("XY").center(0, y).circle(M4_HEAD / 2).extrude(3.2).translate((0, 0, t - 3.2)))
    return c


def fit_gauge():
    """Ten-minute print to settle the guesses before the real parts: three bores for the encoder
    body (the one it just slides into is the size) and the flange bolt pattern."""
    bores = (35.4, 36.4, 38.4)
    g = cq.Workplane("XY").box(172.0, 48.0, 3.0, centered=(False, True, False))
    x = 5.0
    for d in bores:
        x += d / 2
        g = g.cut(cq.Workplane("XY").center(x, 0).circle(d / 2).extrude(3.0))
        g = g.cut(cq.Workplane("XY").center(x, 21.5).rect(1.0, (d - 34.0) * 1.5).extrude(0.6).translate((0, 0, 2.4)))
        x += d / 2 + 5.0
    cx = x + 17.0
    g = g.cut(cq.Workplane("XY").center(cx, 0).circle(3.3).extrude(3.0))
    for k in range(FLANGE_HOLES):
        t = 2 * math.pi * k / FLANGE_HOLES + math.pi / 4
        g = g.cut(cq.Workplane("XY").center(cx + FLANGE_PCD / 2 * math.cos(t), FLANGE_PCD / 2 * math.sin(t))
                  .circle(FLANGE_HOLE_D / 2).extrude(3.0))
    return g


PARTS = {"fit_gauge": fit_gauge, "bracket": bracket, "arm": arm, "arm_extension": arm_extension, "cradle": cradle, "moving_jaw": moving_jaw, "armband_plate": armband_plate, "peg_plate": peg_plate}


def main(out=None):
    out = out or os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
    os.makedirs(out, exist_ok=True)
    rows = []
    for name, fn in PARTS.items():
        solid = fn()
        bb = solid.val().BoundingBox()
        exporters.export(solid, os.path.join(out, f"{name}.stl"))
        exporters.export(solid, os.path.join(out, f"{name}.svg"),
                         opt={"projectionDir": (1.0, -1.2, 0.9), "showHidden": False, "width": 700, "height": 500})
        rows.append((name, bb.xlen, bb.ylen, bb.zlen, solid.val().Volume() / 1000.0, solid.val().isValid()))
    for r in rows:
        print(f"{r[0]:11s} {r[1]:6.1f} x {r[2]:6.1f} x {r[3]:5.1f} mm  {r[4]:6.1f} cm3  valid={r[5]}")
    return rows


if __name__ == "__main__":
    main()
