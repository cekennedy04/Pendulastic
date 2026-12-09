"""Does the pilot fixture go together and swing free? Builds the assembly from pilot_parts.py and
measures every overlap between parts, at every arm length and through the whole swing.

    python fixture_cad/fit_check.py            # prints a table; exit code 1 if anything collides

An overlap is the volume two solids share (mm3). Parts that are meant to touch share none.
What this does and does not show. It shows that the swinging parts fit each other in every
layout the print guide allows (arm, block, phone, pins). It shows little about the swing itself: everything that swings is in
front of the bracket's plate and everything that stands still is behind it, so those pairs can
only meet through something that is NOT modelled here: the metal disc and its screw heads
(never measured), the armband strap where it passes behind the arm, the cable, printing error. Also not checked: the rigid cradle and its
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


def _block_frame(w, arm_y, radius):             # the armband block's own frame -> on the arm, phone face to the front;
    return (w.rotate((0, 0, 0), (1, 0, 0), -90).rotate((0, 0, 0), (0, 1, 0), 180)    # the arm lies in its channel,
            .translate((0, arm_y, P.AXIS_Z - radius)))                              # flush with the block's back


def moving(arm_y, block_hole):
    """The swinging parts at rest (hanging). block_hole: the arm hole (mm from the pivot) the
    block is centred on; its two pins go through the holes 25 mm either side."""
    az = P.AXIS_Z
    out = {"arm": _up(P.arm()).translate((0, arm_y + P.ARM_T, az))}
    out["armband_plate"] = _block_frame(P.armband_plate(), arm_y, block_hole)
    phone = (cq.Workplane("XY").box(*PHONE, centered=(True, False, False))
             .translate((0, -P.BAND_PLATE[1] / 2 + P.BAND_LIP[1], P.BAND_PLATE[2])))      # bottom edge on the lip
    out["phone"] = _block_frame(phone, arm_y, block_hole)
    for k, dy in enumerate((-25.0, 25.0)):       # block pins: heads sunk in the phone face, shafts towards the back
        p = P.block_pin().rotate((0, 0, 0), (1, 0, 0), 180).translate((0, dy, P.BAND_PLATE[2] - 0.2))
        out[f"block_pin_{k}"] = _block_frame(p, arm_y, block_hole)
    return out


def static(bench_thick=30.0, clamp=False):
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
    return out


def swing(parts, deg):
    az = P.AXIS_Z
    return {k: w.rotate((0, 0, az), (0, 1, az), deg) for k, w in parts.items()}


def overlap(a, b):
    # A boolean that fails must never read as "no overlap": let it stop the run.
    return a.intersect(b).val().Volume()


def block_holes():
    """Arm holes the block can be centred on: its two pins need holes 25 mm either side, and its
    top edge must hang below the arm's hub and the disc screws on it (BLOCK_TOP_MIN_R). The
    print guide gives the same rule."""
    return [h for h in P.ARM_HOLES_R
            if h - 25 in P.ARM_HOLES_R and h + 25 in P.ARM_HOLES_R
            and h - P.BAND_PLATE[1] / 2 >= P.BLOCK_TOP_MIN_R]


def main():
    problems, rows, layouts = [], 0, 0
    for arm_y in ARM_Y_RANGE:
        for block_hole in block_holes():
            if True:
                layouts += 1
                mv0 = moving(arm_y, block_hole)
                tag = f"arm {arm_y - PLATE_FRONT_Y:.0f} off plate, block on hole {block_hole:.0f}"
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
            v = overlap(a, b)
            if v > TOL:
                problems.append((f"standing parts, {thick:.0f} table", na, nb, v))
        low = -thick - 4.0 - P.CLAMP_BOLT_LEN - P.KNOB_SHANK    # underside of the knob
        if low > -P.JAW_DROP - P.JAW_T - 2.0:   # 2 mm left for fingers under the jaw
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
