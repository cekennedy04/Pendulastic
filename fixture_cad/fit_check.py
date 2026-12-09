"""Does the pilot fixture go together and swing free? Builds the assembly from pilot_parts.py and
measures every overlap between parts, at every arm length and through the whole swing.

    python fixture_cad/fit_check.py            # prints a table; exit code 1 if anything collides

An overlap is the volume two solids share (mm3). Parts that are meant to touch share none.
What this does and does not show. It shows that the swinging parts fit each other in every
layout the print guide allows (arm pieces, block, phone, pins). It shows little about the swing itself: everything that swings is in
front of the bracket's plate and everything that stands still is behind it, so those pairs can
only meet through something that is NOT modelled here: the metal disc and its screw heads
(never measured), the armband strap where it passes behind the arm,
the cable ties' buckles, the cable, printing error. Also not checked: the rigid cradle and its
jaw, the wedge and spacers, and gaps (a pin that is loose reads the same as one that fits). The disc decides how far the arm stands off the front plate, so every
check runs at both ends of what the shaft allows (ARM_Y_RANGE).
"""
import itertools
import os
import sys

import cadquery as cq

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pilot_parts as P

PLATE_FRONT_Y = P.PLATE_T_FRONT                 # front face of the bracket's plate (encoder face is y = 0)
SHAFT_END_Y = 5.0 + 13.0                        # platform 5 + shaft 13 (datasheet): the arm's back cannot be further out
ARM_Y_RANGE = (PLATE_FRONT_Y + 4.0, SHAFT_END_Y + 6.0)   # arm back face: a 4 mm disc hard against the plate .. a coupling
                                                # that stands 6 mm past the shaft end
PHONE = (78.0, 160.0, 12.0)                     # a large phone in a case
TOL = 1.0                                       # mm3: below this two solids are only touching


def _up(w):                                     # a part drawn flat (XY) stood up in the swing plane, front towards +y
    return w.rotate((0, 0, 0), (1, 0, 0), 90)


def _block_frame(w, arm_y, radius):             # the armband block's own frame -> on the lower arm, phone face to the front
    return (w.rotate((0, 0, 0), (1, 0, 0), -90).rotate((0, 0, 0), (0, 1, 0), 180)
            .translate((0, arm_y + P.ARM_T, P.AXIS_Z - radius)))


def moving(arm_y, ext_top_r, block_hole, joint_holes):
    """The swinging parts at rest (hanging). ext_top_r: where the lower piece's top end sits,
    measured from the pivot. block_hole: which lower-arm hole (mm from its top) the block is centred on.
    joint_holes: the upper-arm hole radii the two joint pins go through."""
    az = P.AXIS_Z
    out = {"arm": _up(P.arm()).translate((0, arm_y + P.ARM_T, az)),
           "arm_extension": _up(P.arm_extension()).translate((0, arm_y + 2 * P.ARM_T, az - ext_top_r))}
    radius = ext_top_r + block_hole
    phone = (cq.Workplane("XY").box(*PHONE, centered=(True, False, False))
             .translate((0, -P.BAND_PLATE[1] / 2 + P.BAND_LIP[1], P.BAND_PLATE[2])))      # bottom edge on the lip
    out["phone"] = _block_frame(phone, arm_y, radius)
    for k, r in enumerate(joint_holes):          # joint dowels through both arm pieces
        out[f"joint_pin_{k}"] = (P.joint_pin().rotate((0, 0, 0), (1, 0, 0), -90)
                                 .translate((0, arm_y + 0.2, az - r)))
    return out


def static(bench_thick=30.0, clamp=False):
    az = P.AXIS_Z
    enc = (cq.Workplane("XZ").center(0, az).circle(P.ENC_BODY_D / 2).extrude(35.0)
           .union(cq.Workplane("XZ").center(0, az).circle(P.ENC_BOSS_D / 2).extrude(-5.0))
           .union(cq.Workplane("XZ").center(0, az).circle(3.0).extrude(-SHAFT_END_Y)))
    bench = (cq.Workplane("XY").box(400, 300, bench_thick, centered=(True, False, False))
             .translate((0, -300 - P.WEB_BACK, -bench_thick)))            # its edge against the thickened web
    out = {"bracket": P.bracket(), "encoder": enc, "bench": bench}
    if clamp:                                    # the table clamp, tightened (screw threads: see main)
        for k, x in enumerate((-P.CLAMP_X, P.CLAMP_X)):
            out[f"clamp_pad_{k}"], out[f"clamp_screw_{k}"], out[f"clamp_nut_{k}"] = P.clamp_in_place(x, bench_thick, plain=True)
    return out


def swing(parts, deg):
    az = P.AXIS_Z
    return {k: w.rotate((0, 0, az), (0, 1, az), deg) for k, w in parts.items()}


def overlap(a, b):
    # A boolean that fails must never read as "no overlap": let it stop the run.
    p, q = a.val().BoundingBox(), b.val().BoundingBox()      # boxes that do not meet: nothing to intersect
    if (p.xmin > q.xmax or q.xmin > p.xmax or p.ymin > q.ymax or q.ymin > p.ymax or p.zmin > q.zmax or q.zmin > p.zmax):
        return 0.0
    return a.intersect(b).val().Volume()


def lengths():
    """The one way the two arm pieces go together (owner, 2026-12-09: one fixed length)."""
    yield P.EXT_TOP_R, list(P.JOINT_R)


def block_holes(joint, ext_top_r):
    """The block is part of the lower piece: one position. Its top edge must hang below the
    arm's hub and the joint's cable ties (their buckles stand proud)."""
    assert ext_top_r + P.PADDLE_AT - P.BAND_PLATE[1] / 2 >= max(P.BLOCK_TOP_MIN_R, max(P.TIE_R) + 10.0)
    return [P.PADDLE_AT]


def main():
    problems, rows, layouts = [], 0, 0
    for arm_y in ARM_Y_RANGE:
        for ext_top_r, joint in lengths():
            for block_hole in block_holes(joint, ext_top_r):
                layouts += 1
                mv0 = moving(arm_y, ext_top_r, block_hole, joint)
                tag = f"arm {arm_y - PLATE_FRONT_Y:.0f} off plate, tip {ext_top_r + P.EXT_LEN:.0f}, block on hole {block_hole:.0f}"
                for (na, a), (nb, b) in itertools.combinations(mv0.items(), 2):      # the swinging parts against each other
                    rows += 1
                    v = overlap(a, b)
                    if v > TOL:
                        problems.append((tag, na, nb, v))
                # against what stands still, through the swing
                st = static()
                for deg in range(-90, 91, 15):
                    mv = swing(mv0, deg)
                    for (na, a), (nb, b) in itertools.product(mv.items(), st.items()):
                        rows += 1
                        v = overlap(a, b)
                        if v > TOL:
                            problems.append((f"{tag}, at {deg:+.0f} deg", na, nb, v))
    for thick in (10.0, 30.0, 70.0):             # thinnest, typical and thickest table the clamp is meant for
        st = static(thick, clamp=True)
        for (na, a), (nb, b) in itertools.combinations(st.items(), 2):
            if {na[:-2], nb[:-2]} == {"clamp_screw", "clamp_nut"} and na[-1] == nb[-1]:
                continue                         # the screw is meant to be inside its nut: measured below
            rows += 1
            v = overlap(a, b)
            if v > TOL:
                problems.append((f"standing parts, {thick:.0f} table", na, nb, v))
        for arm_y in ARM_Y_RANGE:                # the arm and phone past the clamp, through the swing
            for ext_top_r, joint in lengths():
                for block_hole in block_holes(joint, ext_top_r):
                    mv0 = moving(arm_y, ext_top_r, block_hole, joint)
                    for deg in range(-90, 91, 15):
                        for (na, a), (nb, b) in itertools.product(swing(mv0, deg).items(), st.items()):
                            if nb.startswith("clamp"):
                                rows += 1
                                v = overlap(a, b)
                                if v > TOL:
                                    problems.append((f"{thick:.0f} table, at {deg:+.0f} deg", na, nb, v))
        _, screw, nut = P.clamp_in_place(0.0, thick)
        # A boolean between two threads can wrongly come out empty, so measure the gap instead.
        gap, engaged = screw.val().distance(nut.val()), P.thread_engaged(thick)
        knob = -thick - 4.0 - P.SCREW_LEN        # top of the knob, below the jaw: room for fingers
        print(f"{thick:.0f} table: thread gap {gap:.2f}, {engaged / P.SCREW_P:.1f} full turns engaged, "
              f"knob {-P.JAW_DROP - P.JAW_T - knob:.0f} below the jaw")
        if gap < 0.2 or engaged < 3 * P.SCREW_P or knob > -P.JAW_DROP - P.JAW_T - 2.0:
            problems.append((f"{thick:.0f} table", "clamp_screw", "clamp_nut", 0.0))
    for name, make in P.PARTS.items():
        bb = make().val().BoundingBox()
        if max(bb.xlen, bb.ylen, bb.zlen) > P.MAX_PRINT + 0.01:
            problems.append(("longer than the printer", name, "", 0.0))
    print(f"{layouts} layouts, {rows} part pairs checked")
    if layouts == 0:
        print("no layout was generated: nothing was checked")
        return 1
    for tag, na, nb, v in problems:
        print(f"OVERLAP {v:9.1f} mm3  {na:14s} x {nb:14s}  [{tag}]")
    print("no overlaps" if not problems else f"{len(problems)} overlaps")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
