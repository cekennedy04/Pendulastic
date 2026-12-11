"""Printed parts for the encoder-pendulum PILOT (phone only, no weights).

Two parts: the bracket and the arm. The arm is ONE 250 mm piece (the printer's limit) with no joint
and no row of holes, and the block the phone's armband wraps round is printed as part of it, so the
phone has one fixed position (owner, 2026-12-11; earlier versions had a 400 mm arm in two pieces).

The arm hangs directly on the encoder's flange, so the encoder's own bearing carries the arm
and the phone (about 0.4 kg). That is a pilot shortcut: the approved design
(docs/plans/2026-12-04-001-design-encoder-pendulum-fixture-hardware.md) keeps the load off the
encoder with a separate shaft and bearings, and is still required before any weights go on.

Hardware (owner, 2026-12-07: as little as possible): four M3 screws hold the arm to the
encoder's disc, because any play there is a measurement error. The bracket sits on the table top at a
CORNER of the table and one ordinary C-clamp, over the table's side edge, holds it down (owner,
2026-12-11: no printed clamp). The clamp must not go over the front edge: the arm swings there.
Everything else is printed or strapped: armband strap, cable ties.

Every dimension is a constant below; change it and re-run:
    python fixture_cad/pilot_parts.py                     # rewrites fixture_cad/stl/*.stl
    python fixture_cad/pilot_parts.py --print-set FOLDER  # the folder that goes to the printer
Needs the packages in fixture_cad/requirements.txt.
All sizes in millimetres. Values marked GUESS have not been measured on the real part.
"""
import argparse
import math
import os
import shutil

import cadquery as cq
from cadquery import exporters

# ── encoder (Orange 3806-OPTI-600-AB-OC) ──
# Maker's datasheets (robu.in, read 2026-12-07): body 38 mm, shaft 6 x 13 mm, front platform 20 mm
# across and 5 mm high, 5-24 V, NPN open collector, shaft load radial 2 kgf / axial 1 kgf max.
# The 4-hole metal disc is NOT part of the encoder: it is a coupling someone fitted to the shaft,
# so its hole pattern is not in any encoder datasheet and rests on the owner's ruler alone.
ENC_BODY_D = 38.0          # datasheet (the owner's ruler read about 35; the gauge will show which)
ENC_BOSS_D = 20.0          # datasheet
FLANGE_HOLES = 4           # owner, 2026-12-04
FLANGE_PCD = 20.0          # owner, 2026-12-04: "2 cm apart", taken as opposite holes; ruler, check with the gauge
FLANGE_HOLE_D = 3.4        # M3 clearance, GUESS: no datasheet covers the disc
FIT = 0.4                  # printing clearance on bores

# ── bench bracket ──
FOOT_W, FOOT_D, FOOT_T = 170.0, 120.0, 12.0   # the foot on the table top: along the front edge, back from it, thick
LIP_H = 15.0               # the front plate reaches this far below the table top and stops against the table's edge
PLATE_W = 90.0             # the front plate above the foot
LAND_X, LAND_Y = 66.0, 60.0        # centre of each clamp spot: either side of the encoder, back from the table's edge
LAND_D, LAND_DEPTH = 32.0, 0.6     # the outline that marks it: a ring this far across, a groove this deep
RING_DEPTH = 30.0          # the V block under the encoder, front to back
PLATE_T_FRONT = 6.0        # front plate: encoder stop, and the lip over the table edge
V_APEX_Z = FOOT_T + 6.0                          # bottom of the V the encoder body rests in
AXIS_Z = V_APEX_Z + (ENC_BODY_D / 2) * math.sqrt(2.0)   # shaft height for a 38 mm body (35-41 mm bodies sit +/-2 mm)
SLOT_R = (6.5, 14.5)       # the hub's slots take a 4-hole disc with opposite holes 13 to 29 mm apart

# ── arm ──
ARM_W, ARM_T = 24.0, 10.0
MAX_PRINT = 250.0          # owner, 2026-12-04: the longest part the printer can make
HUB_D = 40.0
ARM_TIP_R = MAX_PRINT - HUB_D / 2                # 230: hub plus bar is exactly 250 mm

# ── armband block ──
BAND_PLATE = (93.0, 170.0, 22.0)  # 2026-12-08, was 85 x 30: same strap circumference (block plus phone about
                                  # 25 cm round), but the phone sits 8 mm closer to the encoder, which cuts the
                                  # bending on the encoder's bearing by about 15 %
BAND_LIP = (70.0, 6.0, 16.0)      # owner, 2026-12-07: a raised lip at the bottom so the phone cannot slide down.
# Owner, 2026-12-08: make it large enough. It was 10 high, less than the stack it has to stop: the
# armband's back panel (about 1.5), a phone in a case (up to 12) and the clear window (about 1),
# about 14.5 in all. 16 stops the whole edge; 70 wide stays inside the block's rounded corners.
BLOCK_R = ARM_TIP_R - BAND_PLATE[1] / 2   # block centre, from the shaft (145): it spans 60 to 230, its
                                           # bottom edge level with the arm's tip
BLOCK_TOP_MIN_R = HUB_D / 2 + 6.0  # the block's top edge stays below the arm's round hub, clear of the disc screws


def bracket():
    """One piece, no screws, and no dimension of the encoder has to be exact: the body lies in a
    V (any diameter from 35 to 41 mm centres itself) with its face against the front plate, held
    down by two cable ties through the tunnels under the V. The flat foot sits on the table top, the
    lip below it stops against the table's edge, and one C-clamp presses on either outlined clamp
    spot. There is no release stop (2026-12-08): a stop near the shaft turns any push on the arm
    into a load on the encoder's bearing about 8 times larger, so the arm is lifted to the
    angle shown live on the hub page instead. Prints standing on its front plate, no supports."""
    t = PLATE_T_FRONT
    foot = cq.Workplane("XY").box(FOOT_W, FOOT_D + t, FOOT_T, centered=(True, False, False)).translate((0, -FOOT_D, 0))
    lip = cq.Workplane("XY").box(FOOT_W, t, LIP_H, centered=(True, False, False)).translate((0, 0, -LIP_H))
    clip = (cq.Workplane("XY").box(56.0, RING_DEPTH, V_APEX_Z + 16.0 - FOOT_T, centered=(True, False, False))
            .translate((0, -RING_DEPTH, FOOT_T)))
    plate = (cq.Workplane("XY").box(PLATE_W, t, AXIS_Z + ENC_BOSS_D / 2 + 8.0 - FOOT_T, centered=(True, False, False))
             .translate((0, 0, FOOT_T)))
    body = foot.union(lip).union(clip).union(plate)
    for sx in (-1, 1):
        ring = (cq.Workplane("XY").center(sx * LAND_X, -LAND_Y).circle(LAND_D / 2).circle(LAND_D / 2 - 1.2)
                .extrude(LAND_DEPTH).translate((0, 0, FOOT_T - LAND_DEPTH)))
        body = body.cut(ring)
    vee = (cq.Workplane("XZ").polyline([(0, V_APEX_Z), (40, V_APEX_Z + 40), (-40, V_APEX_Z + 40)]).close()
           .extrude(RING_DEPTH + 1))                                    # 90 degree V: any round body centres itself
    body = body.cut(vee)
    for dz in (-3.0, 0.0, 3.0):                                         # tall opening for the front platform
        body = body.cut(cq.Workplane("XZ").center(0, AXIS_Z + dz).circle((ENC_BOSS_D + 4.0) / 2)
                        .extrude(-PLATE_T_FRONT - 1))
    for yc in (-7.0, -23.0):                                            # two tunnels, a cable tie in each, so the
        body = body.cut(cq.Workplane("XY").box(60.0, 7.0, 3.0, centered=(True, False, False))   # body cannot
                        .translate((0, yc - 3.5, FOOT_T + 1.0)))            # pitch in the V as the arm swings
    return body


def arm(screw_d=FLANGE_HOLE_D):
    """The whole arm, one part: hub for the encoder's disc, bar, and the armband block with its lip.
    The hub has slots, not holes, so it fits whatever the spacing of the disc's four holes turns out
    to be. Back at z = ARM_T, the same plane for hub, bar and block; phone face and lip to the front
    (-z). Prints back down, lip up, no supports. Two versions: M3 (arm.stl) and M4 (arm_M4.stl)."""
    a = cq.Workplane("XY").circle(HUB_D / 2).extrude(ARM_T)
    reach = ARM_TIP_R - ARM_W / 2
    bar = cq.Workplane("XY").center(0, -reach / 2).rect(ARM_W, reach).extrude(ARM_T)
    tip = cq.Workplane("XY").center(0, -reach).circle(ARM_W / 2).extrude(ARM_T)
    a = a.union(bar).union(tip)
    a = a.cut(cq.Workplane("XY").circle(3.3).extrude(ARM_T))            # shaft tip clearance
    for k in range(FLANGE_HOLES):                                        # radial slots: the hole spacing
        t = 360.0 * k / FLANGE_HOLES + 45.0                              # of the disc need not be known
        mid, length = (SLOT_R[0] + SLOT_R[1]) / 2, SLOT_R[1] - SLOT_R[0] + screw_d
        a = a.cut(cq.Workplane("XY").transformed(rotate=(0, 0, t)).center(mid, 0).slot2D(length, screw_d)
                  .extrude(ARM_T))
    return a.union(_band_body().mirror("XY").translate((0, -BLOCK_R, ARM_T)))


def _band_body():
    """The armband block's outer shape, its back at z = 0, phone face at z = t, lip at -y."""
    w, l, t = BAND_PLATE
    lw, lt, lh = BAND_LIP
    c = cq.Workplane("XY").box(w, l, t, centered=(True, True, False)).edges("|Z").fillet(10.0)
    c = c.edges(">Z").fillet(1.5).edges("<Z").fillet(1.5)               # no sharp edge under the strap
    lip = (cq.Workplane("XY").box(lw, lt, t + lh, centered=(True, False, False)).translate((0, -l / 2, 0))
           .edges("|Z").fillet(2.0).faces(">Z").edges().fillet(1.5))
    return c.union(lip)


# Owner, 2026-12-07: no measurement of the armband; size it from ones sold online. Adjustable
# running armbands are listed for arms from about 8-9 in (20-23 cm) up to 16 in. A block 93 wide
# and 22 thick with a phone on it is about 25 cm round, inside that range with room to tighten.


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


PARTS = {"fit_gauge": fit_gauge, "bracket": bracket, "arm": arm, "arm_M4": lambda: arm(4.4)}

#: In the print set, parts that are not needed to start go in these folders.
SUBFOLDER = {"fit_gauge": "optional"}


def printable(name):
    """A part the way up it prints, its lowest point on the bed."""
    w = PARTS[name]()
    if name == "bracket":
        w = w.rotate((0, 0, 0), (1, 0, 0), -90)                         # on its front plate, the foot standing up
    if name in ("arm", "arm_M4"):
        w = w.rotate((0, 0, 0), (1, 0, 0), 180)                         # back down, lip up
    return w.translate((0, 0, -w.val().BoundingBox().zmin))


def export(stl_dir, print_set=False):
    """Every part as stl_dir/<name>.stl. print_set: sorted into the folders the print guide
    describes, with the guide, and an editable folder holding this code and a .step of each part."""
    for name in PARTS:
        w = printable(name)
        folder = os.path.join(stl_dir, SUBFOLDER.get(name, "") if print_set else "")
        os.makedirs(folder, exist_ok=True)
        exporters.export(w, os.path.join(folder, f"{name}.stl"))
        if print_set:
            edit = os.path.join(stl_dir, "editable")
            os.makedirs(edit, exist_ok=True)
            exporters.export(w, os.path.join(edit, f"{name}.step"))     # opens in any CAD program
        bb = w.val().BoundingBox()
        print(f"{name:18s} {bb.xlen:6.1f} x {bb.ylen:6.1f} x {bb.zlen:5.1f} mm  {w.val().Volume() / 1000.0:6.1f} cm3  "
              f"valid={w.val().isValid()}")
    if print_set:
        here = os.path.dirname(os.path.abspath(__file__))
        shutil.copy(os.path.join(here, "PRINT_GUIDE.txt"), stl_dir)
        for f in ("pilot_parts.py", "fit_check.py", "preview.py", "requirements.txt"):
            shutil.copy(os.path.join(here, f), os.path.join(stl_dir, "editable"))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--print-set", metavar="FOLDER", help="write the folder that goes to the printer, instead of stl/")
    x = ap.parse_args()
    export(x.print_set or os.path.join(os.path.dirname(os.path.abspath(__file__)), "stl"), bool(x.print_set))


if __name__ == "__main__":
    main()
