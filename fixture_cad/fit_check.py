"""Does the pilot fixture go together and swing free? Builds the assembly from pilot_parts.py.

    python fixture_cad/fit_check.py            # exit code 1 if anything is wrong

Three checks, then the same checks on a fixture spoiled on purpose, which must FAIL:
  fit     overlap (mm3) of every pair of arm, block, phone and dowels, and of bracket, encoder,
          table (15, 30 and 70 mm thick) and C-clamp, the clamp on either side
  swing   smallest air gap (mm) between anything that swings and anything that stands still,
          every 15 degrees from -90 to +90
  joint   the two arm pieces can be joined in exactly one way

The swing gap is only as good as the metal disc on the encoder, which NOBODY HAS MEASURED: how far
it holds the arm off the bracket's front plate is the gap. It is taken here as a 30 mm disc 3 thick
with 1 mm of air behind it (what the print guide asks for), at the nearest and the furthest the
shaft allows. The armband strap, the tie buckles and the C-clamp are plain boxes. The clamp is drawn
over the table's side edge, where the print guide says to put it, its spine 35 deep. Not modelled: the
cable, screw heads other than the disc's, printing error, the rigid cradle.
"""
import itertools
import math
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
DISC_D, DISC_T = 30.0, 3.0                      # GUESS, not measured
MIN_AIR = 0.9                                   # mm between anything swinging and anything standing still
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
    for k, (x, r, d) in enumerate(zip(P.JOINT_X, joint_holes, P.JOINT_D)):     # dowels through both arm pieces
        out[f"joint_pin_{k}"] = (P.joint_pin(d).rotate((0, 0, 0), (1, 0, 0), -90)
                                 .translate((x, arm_y + 0.2, az - r)))
    return out


def attached(arm_y):
    """What else swings with the arm, as plain shapes: only its nearness to the bracket matters."""
    az = P.AXIS_Z
    disc = (cq.Workplane("XZ").center(0, az).circle(DISC_D / 2).circle(3.3).extrude(-DISC_T)
            .translate((0, arm_y - DISC_T, 0)))
    buckles = None
    for r in P.TIE_R:                            # on the side edge, sticking out 5 past the arm's back
        b = cq.Workplane("XY").box(6, 10, 6).translate((P.ARM_W / 2 + 3.5, arm_y, az - r))
        buckles = b if buckles is None else buckles.union(b)
    strap = (cq.Workplane("XY").box(P.BAND_PLATE[0], 3, 60, centered=(True, False, True))
             .translate((0, arm_y + P.ARM_T - 3, az - P.EXT_TOP_R - P.PADDLE_AT)))
    return {"disc": disc, "tie_buckles": buckles, "strap": strap}


def c_clamp(side, bench_thick):
    """A roomy C-clamp over the table's side edge (side = 1 or -1), its screw below the table."""
    x, y, edge = P.LAND_X, -P.LAND_Y, P.FOOT_W / 2 + 2.0
    top, under = P.FOOT_T - P.LAND_DEPTH, -bench_thick
    c = cq.Workplane("XY").center(x, y).circle(12.0).extrude(15.0).translate((0, 0, top))           # fixed pad
    c = c.union(cq.Workplane("XY").box(edge + 35 - x + 12, 25, 25, centered=(False, True, False)).translate((x - 12, y, top + 15)))
    c = c.union(cq.Workplane("XY").box(35, 25, top + 40 - under + 60, centered=(False, True, False)).translate((edge, y, under - 60)))
    c = c.union(cq.Workplane("XY").box(edge + 35 - x + 12, 25, 25, centered=(False, True, False)).translate((x - 12, y, under - 60)))
    c = c.union(cq.Workplane("XY").center(x, y).circle(12.0).extrude(-160.0).translate((0, 0, under)))            # screw
    return c if side > 0 else c.mirror("YZ")


def static(bench_thick=30.0, clamp=False, side=1):
    az = P.AXIS_Z
    enc = (cq.Workplane("XZ").center(0, az).circle(P.ENC_BODY_D / 2).extrude(35.0)
           .union(cq.Workplane("XZ").center(0, az).circle(P.ENC_BOSS_D / 2).extrude(-5.0))
           .union(cq.Workplane("XZ").center(0, az).circle(3.0).extrude(-SHAFT_END_Y)))
    bench = cq.Workplane("XY").box(500, 300, bench_thick, centered=False).translate((P.FOOT_W / 2 - 500, -300, -bench_thick))
    if side < 0:                                 # the table's corner: its side edge level with the foot's end
        bench = bench.mirror("YZ")
    out = {"bracket": P.bracket(), "encoder": enc, "bench": bench}
    if clamp:
        out["c_clamp"] = c_clamp(side, bench_thick)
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


def air(a, b, beyond):
    """Smallest gap between two parts (0 if they meet); `beyond` if their boxes are further apart."""
    p, q = a.val().BoundingBox(), b.val().BoundingBox()
    away = max(p.xmin - q.xmax, q.xmin - p.xmax, p.ymin - q.ymax, q.ymin - p.ymax, p.zmin - q.zmax, q.zmin - p.zmax)
    if away >= beyond:
        return beyond
    if a.intersect(b).val().Volume() > TOL:      # one inside the other: their surfaces may still be apart
        return 0.0
    return a.val().distance(b.val())


def fit_problems(parts, skip=()):
    out = []
    for (na, a), (nb, b) in itertools.combinations(parts.items(), 2):
        if (na, nb) not in skip and (nb, na) not in skip:
            v = overlap(a, b)
            if v > TOL:
                out.append(f"{na} and {nb} overlap by {v:.1f} mm3")
    return out


def swing_gap(swinging, standing):
    """(smallest gap through the swing, where, how many pairs were near enough to need measuring)."""
    best, where, measured = 50.0, "none under 50 mm", 0
    for deg in range(-90, 91, 15):
        for (na, a), (nb, b) in itertools.product(swing(swinging, deg).items(), standing.items()):
            if nb == "encoder" and na in ("arm", "disc"):
                continue                         # these are fixed to the encoder's shaft, which is drawn with it
            gap = air(a, b, 50.0)
            measured += gap < 50.0
            if gap < best:
                best, where = gap, f"{na} to {nb}, at {deg:+d} deg"
    return best, where, measured


def ways_to_join(joint_x=P.JOINT_X, joint_d=P.JOINT_D):
    """Every way both dowel holes of the lower piece meet holes of the same size in the upper one:
    [(distance from the shaft to the lower piece's top end, 'turned' / 'back to front' / '')]."""
    upper = [(0.0, r, P.M4) for r in P.ARM_HOLES_R] + list(zip(joint_x, P.JOINT_R, joint_d))
    lower = list(zip(joint_x, P.EXT_HOLES, joint_d))
    ways = []
    for flip, turn in itertools.product((1, -1), (1, -1)):               # back to front; end for end
        for (ux0, ur0, ud0), (ux1, ur1, ud1) in itertools.permutations(upper, 2):
            (x0, r0, d0), (x1, r1, d1) = [(flip * turn * x, turn * r, d) for x, r, d in lower]
            if (abs(ud0 - d0) < 0.5 and abs(ud1 - d1) < 0.5
                    and math.hypot((ux1 - ux0) - (x1 - x0), (ur1 - ur0) - (r1 - r0)) < 0.5):
                ways.append((ur0 - r0, " ".join(w for w, on in (("back to front", flip < 0), ("turned", turn < 0)) if on)))
    return ways


def overhang(name):
    """Area (mm2) of faces that hang over nothing at under 45 degrees when the part prints, the bed aside."""
    import numpy as np
    v, f = P.printable(name).val().tessellate(0.1)
    v = np.array([p.toTuple() for p in v])
    a = v[np.array(f)]
    n = np.cross(a[:, 1] - a[:, 0], a[:, 2] - a[:, 0])
    size = np.linalg.norm(n, axis=1)
    down = (n[:, 2] < -0.72 * size) & (a[:, :, 2].min(axis=1) > 0.3)
    return float(size[down].sum() / 2)


def spoiled():
    """The same checks on deliberate mistakes. Returns [(mistake, caught?, what the check said)]."""
    y, joint = ARM_Y_RANGE[0], list(P.JOINT_R)
    st = static(30.0, clamp=True)
    out = []
    gap, where, _ = swing_gap({**moving(y - 5, P.EXT_TOP_R, P.PADDLE_AT, joint), **attached(y - 5)}, st)
    out.append(("arm mounted 5 mm too far back", gap < MIN_AIR, f"gap {gap:.2f}, {where}"))
    tip = cq.Workplane("XZ").center(13.0, P.AXIS_Z).circle(1.5).extrude(-3.0).translate((0, y - DISC_T - 3.0, 0))
    gap, where, _ = swing_gap({"screw_tip": tip}, st)
    out.append(("disc screw 3 mm too long, poking out behind", gap < MIN_AIR, f"gap {gap:.2f}, {where}"))
    front = cq.Workplane("XY").box(35, 35, 130, centered=(True, False, True)).translate((70, 1, -25))
    gap, where, _ = swing_gap(moving(y, P.EXT_TOP_R, P.PADDLE_AT, joint), {"c_clamp": front})
    out.append(("C-clamp put over the FRONT edge of the table", gap < MIN_AIR, f"gap {gap:.2f}, {where}"))
    ledge = {"bench": st["bench"].translate((0, 15, 0))}
    gap, where, _ = swing_gap(moving(y, P.EXT_TOP_R, P.PADDLE_AT, joint), ledge)
    out.append(("table top sticking out 15 mm past the lip", gap < MIN_AIR, f"gap {gap:.2f}, {where}"))
    bad = moving(y, P.EXT_TOP_R - 10, P.PADDLE_AT, joint)
    said = fit_problems(bad)
    out.append(("lower arm joined 10 mm too high", bool(said), "; ".join(said[:2])))
    said = fit_problems({"bracket": st["bracket"], "c_clamp": st["c_clamp"].translate((-30, 0, 0))})
    out.append(("C-clamp pushed in onto the rib", bool(said), "; ".join(said)))
    n = len(ways_to_join(joint_x=(0.0, 0.0), joint_d=(4.5, 4.5)))
    out.append(("joint as it was in v8, both dowels alike", n != 1, f"{n} ways to join the arm pieces"))
    return out


def main():
    problems = []
    for arm_y in ARM_Y_RANGE:
        parts = moving(arm_y, P.EXT_TOP_R, P.PADDLE_AT, list(P.JOINT_R))
        problems += fit_problems(parts)
        gap, where, n = swing_gap({**parts, **attached(arm_y)}, static(30.0, clamp=True))
        near, what, _ = swing_gap({**parts, **attached(arm_y)}, {"c_clamp": c_clamp(1, 30.0)})
        print(f"swing, arm {arm_y - PLATE_FRONT_Y:.0f} off the plate: nearest to the C-clamp {near:.1f} mm ({what})")
        print(f"swing, arm {arm_y - PLATE_FRONT_Y:.0f} off the plate: smallest gap {gap:.2f} mm ({where}); {n} pairs measured")
        if gap < MIN_AIR or n == 0:
            problems.append(f"swing gap {gap:.2f} mm, {where}; {n} pairs measured")
    assert P.EXT_TOP_R + P.PADDLE_AT - P.BAND_PLATE[1] / 2 >= max(P.BLOCK_TOP_MIN_R, max(P.TIE_R) + 10.0)
    for thick, side in itertools.product((15.0, 30.0, 70.0), (1, -1)):
        problems += [f"{thick:.0f} table: {t}" for t in fit_problems(static(thick, clamp=True, side=side))]
    print(f"C-clamp needed: opens to the table's thickness + {P.FOOT_T - P.LAND_DEPTH:.1f} mm, throat at least "
          f"{P.FOOT_W / 2 - P.LAND_X:.0f} mm with the foot's end level with the table's side edge")
    print(f"unsupported overhang when printed: bracket {overhang('bracket'):.0f} mm2")
    ways = ways_to_join()
    print(f"ways to join the arm pieces: {len(ways)} {ways}")
    if ways != [(P.EXT_TOP_R, "")]:
        problems.append(f"the arm pieces join {len(ways)} ways: {ways}")
    for name in P.PARTS:
        w = P.printable(name).val()
        bb = w.BoundingBox()
        if max(bb.xlen, bb.ylen, bb.zlen) > P.MAX_PRINT + 0.01 or not w.isValid() or len(P.printable(name).solids().vals()) != 1:
            problems.append(f"{name}: too long for the printer, or not one valid solid")
    print("\nSpoiled on purpose; each must be caught:")
    for mistake, caught, said in spoiled():
        print(f"  {'caught' if caught else 'MISSED':7s} {mistake}: {said}")
        if not caught:
            problems.append(f"the check missed: {mistake}")
    print()
    for t in problems:
        print("PROBLEM", t)
    print("all checks passed" if not problems else f"{len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
