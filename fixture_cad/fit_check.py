"""Does the pilot fixture go together and swing free? Builds the assembly from pilot_parts.py and
measures every overlap between parts, at every arm length and through the whole swing.

    python fixture_cad/fit_check.py            # prints a table; exit code 1 if anything collides

An overlap is the volume two solids share (mm3). Parts that are meant to touch share none.
What this does and does not show. It shows that the swinging parts fit each other in every
layout the print guide allows (arm pieces, block, phone, pins) and that the block and phone
clear the release pin. It shows little about the swing itself: everything that swings is in
front of the bracket's plate and everything that stands still is behind it, so those pairs can
only meet through something that is NOT modelled here: the metal disc and its screw heads
(never measured), the armband strap where it passes behind the arm, joint bolts if they are
used instead of glue, the cable, printing error. Also not checked: the rigid cradle and its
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
    out["armband_plate"] = _block_frame(P.armband_plate(), arm_y, radius)
    phone = (cq.Workplane("XY").box(*PHONE, centered=(True, False, False))
             .translate((0, -P.BAND_PLATE[1] / 2 + P.BAND_LIP[1], P.BAND_PLATE[2])))      # bottom edge on the lip
    out["phone"] = _block_frame(phone, arm_y, radius)
    for k, dy in enumerate((-25.0, 25.0)):       # block pins: heads sunk in the phone face, shafts towards the back
        p = P.block_pin().rotate((0, 0, 0), (1, 0, 0), 180).translate((0, dy, P.BAND_PLATE[2] - 0.2))
        out[f"block_pin_{k}"] = _block_frame(p, arm_y, radius)
    for k, r in enumerate(joint_holes):          # joint dowels through both arm pieces
        out[f"joint_pin_{k}"] = (P.joint_pin().rotate((0, 0, 0), (1, 0, 0), -90)
                                 .translate((0, arm_y + 0.2, az - r)))
    return out


def static(peg_index, bench_thick=30.0, clamp=False):
    az = P.AXIS_Z
    enc = (cq.Workplane("XZ").center(0, az).circle(P.ENC_BODY_D / 2).extrude(35.0)
           .union(cq.Workplane("XZ").center(0, az).circle(P.ENC_BOSS_D / 2).extrude(-5.0))
           .union(cq.Workplane("XZ").center(0, az).circle(3.0).extrude(-SHAFT_END_Y)))
    bench = (cq.Workplane("XY").box(400, 300, bench_thick, centered=(True, False, False))
             .translate((0, -300 - P.WEB_BACK, -bench_thick)))            # its edge against the thickened web
    out = {"bracket": P.bracket(), "encoder": enc, "bench": bench}
    if clamp:                                    # the two clamp bolts, screwed up until their pads meet the table
        for k, x in enumerate((-P.CLAMP_X, P.CLAMP_X)):
            pad_z = -bench_thick - 8.0
            out[f"clamp_pad_{k}"] = P.clamp_pad().translate((x, -P.CLAMP_Y, pad_z))
            tip = pad_z + 4.0
            out[f"clamp_bolt_{k}"] = (cq.Workplane("XY").workplane(offset=tip - P.CLAMP_BOLT_LEN)
                                      .center(x, -P.CLAMP_Y).circle(4.0).extrude(P.CLAMP_BOLT_LEN))
    if peg_index is not None:
        x, z = P.peg_positions()[peg_index]
        out["release_pin"] = P.release_pin().rotate((0, 0, 0), (1, 0, 0), -90).translate((x, 0, az + z))
    return out


def swing(parts, deg):
    az = P.AXIS_Z
    return {k: w.rotate((0, 0, az), (0, 1, az), deg) for k, w in parts.items()}


def overlap(a, b):
    # A boolean that fails must never read as "no overlap": let it stop the run.
    return a.intersect(b).val().Volume()


def lengths():
    """Every way the two arm pieces go together with at least two holes shared."""
    for top_hole_on in P.ARM_HOLES_R:                       # lower piece's first hole on this upper-arm hole
        shared = [r for r in P.ARM_HOLES_R if r >= top_hole_on]
        if len(shared) >= 2:
            yield top_hole_on - P.EXT_HOLES[0], shared[:2]


def block_holes(joint, ext_top_r):
    """Lower-arm holes the block can be centred on: its two pins need holes of their own, 25 mm
    either side, that the joint dowels are not already in, and its top edge must hang below the
    release pin (BLOCK_TOP_MIN_R). The print guide gives the same two rules."""
    taken = {r - ext_top_r for r in joint}
    return [h for h in P.EXT_HOLES
            if h - 25 in P.EXT_HOLES and h + 25 in P.EXT_HOLES and not {h - 25, h + 25} & taken
            and ext_top_r + h - P.BAND_PLATE[1] / 2 >= P.BLOCK_TOP_MIN_R]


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
                # against what stands still: resting on each release pin, and free through the swing
                poses = [(peg, -P.PEG_ANGLES[peg]) for peg in range(len(P.PEG_ANGLES))]
                poses += [(None, deg) for deg in range(-90, 91, 15)]
                for peg, deg in poses:
                    mv = swing(mv0, deg)
                    for (na, a), (nb, b) in itertools.product(mv.items(), static(peg).items()):
                        rows += 1
                        v = overlap(a, b)
                        if v > TOL:
                            problems.append((f"{tag}, at {deg:+.0f} deg" + ("" if peg is None else " on its pin"), na, nb, v))
    for thick in (10.0, 30.0, 70.0):             # thinnest, typical and thickest table the clamp is meant for
        st = static(None, thick, clamp=True)
        for (na, a), (nb, b) in itertools.combinations(st.items(), 2):
            v = overlap(a, b)
            if v > TOL:
                problems.append((f"standing parts, {thick:.0f} table", na, nb, v))
        low = -thick - 4.0 - P.CLAMP_BOLT_LEN    # underside of the bolt head
        if low > -P.JAW_DROP - P.JAW_T:
            problems.append((f"{thick:.0f} table", "clamp_bolt", "too short", 0.0))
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
