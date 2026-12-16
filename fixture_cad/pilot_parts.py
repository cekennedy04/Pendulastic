"""Printed parts for the encoder-pendulum PILOT (phone only, no weights).

The arm is two 240 mm pieces that overlap by 70 mm and are joined at ONE fixed length: 390 mm
from the shaft centre to the tip (owner, 2026-12-11: the point of the design is a long arm; a 250 mm
arm was too short). 240, not the printer's 250, so a brim still fits on the bed (review 2026-12-11).
Nothing to drill and no pins (owner, 2026-12-14: no drill): a V-shaped ridge printed on the upper
piece seats in a matching V groove in the lower one, and the two cable ties in grooves across both
pieces pull it home. At the drawn size the V's sloped sides and its 45 degree ends all touch, with the
flat faces 0.2 mm apart. A real print is never exactly that size, so only one pair will touch: printed
short, the ends touch and the ridge rides up to leave about +/-0.15 mm sideways; printed long, the ends
do not touch. Either way it is the ties' grip that holds the joint, about 20 times what a 40 degree
swing pulls on it (review 2026-12-14). The lower piece only seats one way: turned back to front, its
flat face meets the ridge.
The block the phone's armband wraps round is printed as part of the lower piece,
at its tip: one fixed phone position. No other holes in the arm.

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
PIECE_LEN = 240.0          # each arm piece: 10 under the bed, so a brim fits (review 2026-12-11)
ARM_TIP_R = PIECE_LEN - HUB_D / 2                # upper piece: hub plus bar is 240 mm (tip 220 from the shaft)
EXT_LEN = PIECE_LEN                              # lower piece
EXT_TOP_R = 150.0          # the lower piece's top end, from the pivot: tip at 150 + 240 = 390
TIE_R = (175.0, 200.0)     # cable-tie grooves across both pieces (lower piece: 25 and 50 from its top)
KEY_R = (160.0, 210.0)     # the ridge runs from 160 to 210 mm from the shaft, at its base (50 long)
KEY_H = 3.5                # ridge height; 90 degree V, so 7 wide at its base; 45 degree ends
KEY_GAP = 0.2              # the groove is this much smaller each way, so the flanks touch and the faces do not
KEY_RELIEF = (1.2, 0.8)    # slot under the groove's apex (wide, deep): the ridge's tip never bottoms out
TIE_W, TIE_DEPTH = 4.2, 1.4   # for ties up to 3.6 wide and 1.3 thick: the band lies flush

# ── armband block ──
BAND_PLATE = (93.0, 170.0, 22.0)  # 2026-12-08, was 85 x 30: same strap circumference (block plus phone about
                                  # 25 cm round), but the phone sits 8 mm closer to the encoder, which cuts the
                                  # bending on the encoder's bearing by about 15 %
BAND_LIP = (70.0, 6.0, 16.0)      # owner, 2026-12-07: a raised lip at the bottom so the phone cannot slide down.
# Owner, 2026-12-08: make it large enough. It was 10 high, less than the stack it has to stop: the
# armband's back panel (about 1.5), a phone in a case (up to 12) and the clear window (about 1),
# about 14.5 in all. 16 stops the whole edge; 70 wide stays inside the block's rounded corners.
PADDLE_AT = EXT_LEN - BAND_PLATE[1] / 2   # block centre, from the lower piece's top end (155): its bottom
                                           # edge flush with the piece's end, so it spans 220..390 from the pivot
BLOCK_R = EXT_TOP_R + PADDLE_AT            # 315 from the shaft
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


def _hip(length, h, centre_y):
    """A 90 degree V ridge `h` high on z = 0 pointing to -z, `length` long at its base along y,
    with 45 degree ends (a hipped roof)."""
    v = (cq.Workplane("XZ").polyline([(-h, 0), (h, 0), (0, -h)]).close()
         .extrude(length / 2 + 1, both=True))
    ends = (cq.Workplane("YZ").polyline([(-length / 2, 0), (length / 2, 0), (length / 2 - h, -h),
                                         (-length / 2 + h, -h)]).close().extrude(h + 1, both=True))
    return v.intersect(ends).translate((0, centre_y, 0))


def key_ridge():
    """The ridge on the upper arm's front face (z = 0), pointing to the front (-z)."""
    return _hip(KEY_R[1] - KEY_R[0], KEY_H, -(KEY_R[0] + KEY_R[1]) / 2)


def key_groove():
    """What is cut from the lower piece's back face, in the upper arm's frame (that face at z = 0):
    the ridge's V made KEY_GAP smaller, plus a relief slot under its apex."""
    h, (rw, rd) = KEY_H - KEY_GAP, KEY_RELIEF
    centre = -(KEY_R[0] + KEY_R[1]) / 2
    g = _hip(KEY_R[1] - KEY_R[0] - 2 * KEY_GAP, h, centre)
    slot = (cq.Workplane("XY").center(0, centre).rect(rw, KEY_R[1] - KEY_R[0] - 2 * KEY_H)
            .extrude(-(h + rd)))
    return g.union(slot)


def _tie_groove(y, on_top):
    """A cable tie's path round a bar at y: a notch in each long edge and a groove across the
    outer face, so the band lies flush and cannot slide along the arm."""
    g = None
    for sx in (-1, 1):
        n = (cq.Workplane("XY").center(sx * (ARM_W / 2 - TIE_DEPTH / 2 + 0.5), y)
             .rect(TIE_DEPTH + 1.0, TIE_W).extrude(ARM_T))
        g = n if g is None else g.union(n)
    z0 = ARM_T - TIE_DEPTH if on_top else 0.0
    return g.union(cq.Workplane("XY").center(0, y).rect(ARM_W + 2, TIE_W).extrude(TIE_DEPTH)
                   .translate((0, 0, z0)))


def arm(screw_d=FLANGE_HOLE_D):
    """Upper piece: hub for the encoder's disc and a bar with the V ridge on its front. The hub has
    slots, not holes, so it fits whatever the spacing of the disc's four holes turns out to be.
    Two versions are exported: slots for M3 screws (arm.stl) and for M4 (arm_M4.stl)."""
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
    for r in TIE_R:                                                      # groove on the back (bed side as printed)
        a = a.cut(_tie_groove(-r, on_top=True))
    return a.union(key_ridge())


def _band_body():
    """The armband block's outer shape, its back at z = 0, phone face at z = t, lip at -y."""
    w, l, t = BAND_PLATE
    lw, lt, lh = BAND_LIP
    c = cq.Workplane("XY").box(w, l, t, centered=(True, True, False)).edges("|Z").fillet(10.0)
    c = c.edges(">Z").fillet(1.5).edges("<Z").fillet(1.5)               # no sharp edge under the strap
    lip = (cq.Workplane("XY").box(lw, lt, t + lh, centered=(True, False, False)).translate((0, -l / 2, 0))
           .edges("|Z").fillet(2.0).faces(">Z").edges().fillet(1.5))
    return c.union(lip)


def arm_extension():
    """Lower piece, one part with the armband block: a bar, its top end at y = 0 and its front
    at z = 0, keyed to the upper arm by the V groove in its back; the block's back is flush with the bar's back
    (z = ARM_T), phone face and lip to the front (-z). Prints back down, lip up, no supports."""
    half = ARM_W / 2
    e = cq.Workplane("XY").center(0, -EXT_LEN / 2).rect(ARM_W, EXT_LEN - ARM_W).extrude(ARM_T)
    for y in (-half, -(EXT_LEN - half)):
        e = e.union(cq.Workplane("XY").center(0, y).circle(half).extrude(ARM_T))
    # the groove, cut into the back (z = ARM_T); key_groove() is drawn in the upper arm's frame
    e = e.cut(key_groove().translate((0, EXT_TOP_R, ARM_T)))
    e = e.cut(cq.Workplane("XY").center(0, -4.0).rect(6, 0.8).extrude(0.6))   # top mark, on the grooved front
    for r in TIE_R:                                                      # groove on the front (bottom as printed)
        e = e.cut(_tie_groove(-(r - EXT_TOP_R), on_top=False))
    block = _band_body().mirror("XY").translate((0, -PADDLE_AT, ARM_T))
    return e.union(block)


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


PARTS = {"fit_gauge": fit_gauge, "bracket": bracket, "arm": arm, "arm_M4": lambda: arm(4.4), "arm_lower": arm_extension}

#: In the print set, parts that are not needed to start go in these folders.
SUBFOLDER = {"fit_gauge": "optional"}


def printable(name):
    """A part the way up it prints, its lowest point on the bed."""
    w = PARTS[name]()
    if name == "bracket":
        w = w.rotate((0, 0, 0), (1, 0, 0), -90)                         # on its front plate, the foot standing up
    if name in ("arm", "arm_M4", "arm_lower"):
        w = w.rotate((0, 0, 0), (1, 0, 0), 180)                         # back down: ridge up / lip up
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
