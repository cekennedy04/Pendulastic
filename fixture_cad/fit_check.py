"""Does the pilot fixture go together and swing free? Builds the assembly from pilot_parts.py.

    python fixture_cad/fit_check.py            # exit code 1 if anything is wrong

Two checks, then the same checks on a fixture spoiled on purpose, which must FAIL:
  fit     overlap (mm3) of every pair of arm pieces and phone, and of every pair of bracket, encoder,
          table (15, 30 and 70 mm thick) and C-clamp, the clamp on either side
  swing   smallest air gap (mm) between anything that swings and anything that stands still,
          every 15 degrees from -90 to +90 (the strap's buckle: every 10 from -50 to +50), and
          the C-clamp at least MIN_CLAMP_AIR away, because real clamps and handles differ
  joint   the ridge seats in the groove with its flanks touching and the faces KEY_GAP apart

The swing gap is only as good as the metal disc on the encoder, which NOBODY HAS MEASURED: how far
it holds the arm off the bracket's front plate is the gap. It is taken here as a 30 mm disc 3 thick
with 1 mm of air behind it (what the print guide asks for), at the nearest and the furthest the
shaft allows. The armband strap, its buckle and the C-clamp are plain boxes. The clamp is drawn
over the table's side edge, where the print guide says to put it, its spine 35 deep, its screw on top. Not modelled: the
cable, screw heads other than the disc's, printing error.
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
MIN_CLAMP_AIR = 40.0                            # mm between anything swinging and the C-clamp
BUCKLE_DEG = range(-50, 51, 10)
BRIM = 5.0                                      # mm of brim round each part on the bed (print guide)
MIN_AIR = 0.9                                   # mm between anything swinging and anything standing still
TOL = 1.0                                       # mm3: below this two solids are only touching


def _up(w):                                     # a part drawn flat (XY) stood up in the swing plane, front towards +y
    return w.rotate((0, 0, 0), (1, 0, 0), 90)


def moving(arm_y, ext_top_r=P.EXT_TOP_R, flipped=False):
    """The swinging parts at rest (hanging), the upper arm's back face at y = arm_y. The lower piece
    lies on the upper one's front, KEY_GAP off it (the V seats on its flanks); the block's back is in
    that plane. flipped: the lower piece turned back to front (a mistake)."""
    az, back = P.AXIS_Z, arm_y + P.ARM_T + P.KEY_GAP
    ext = P.arm_extension()
    if flipped:
        ext = ext.mirror("XY", basePointVector=(0, 0, P.ARM_T / 2))
    out = {"arm": _up(P.arm()).translate((0, arm_y + P.ARM_T, az)),
           "arm_extension": _up(ext).translate((0, back + P.ARM_T, az - ext_top_r))}
    phone = (cq.Workplane("XY").box(*PHONE, centered=(True, False, False))
             .translate((0, -P.BAND_PLATE[1] / 2 + P.BAND_LIP[1], P.BAND_PLATE[2])))      # bottom edge on the lip
    out["phone"] = (phone.rotate((0, 0, 0), (1, 0, 0), 90).rotate((0, 0, 0), (0, 0, 1), 180)
                    .translate((0, back, az - ext_top_r - P.PADDLE_AT)))
    return out


def key_seat(arm_y):
    """(air between the pieces' flat faces, air between ridge and groove, overlap mm3) as assembled.
    The face gap is KEY_GAP by construction (moving() puts it there); what this can catch is a groove
    that does not take the ridge (overlap) or does not reach it (air between ridge and groove)."""
    m = moving(arm_y)
    face = m["arm_extension"].val().distance(_up(P.arm().cut(P.key_ridge())).translate((0, arm_y + P.ARM_T, P.AXIS_Z)).val())
    return face, m["arm"].val().distance(m["arm_extension"].val()), overlap(m["arm"], m["arm_extension"])


def behind(arm_y, thick, centre_r=P.BLOCK_R):
    """The armband (60 high) where it passes behind the block, `thick` deep, on the upper arm's front plane."""
    return (cq.Workplane("XY").box(P.BAND_PLATE[0], thick, 60, centered=(True, False, True))
            .translate((0, arm_y + P.ARM_T + P.KEY_GAP - thick, P.AXIS_Z - centre_r)))


def attached(arm_y):
    """What else swings with the arm, as plain shapes: only its nearness to the bracket matters."""
    disc = (cq.Workplane("XZ").center(0, P.AXIS_Z).circle(DISC_D / 2).circle(3.3).extrude(-DISC_T)
            .translate((0, arm_y - DISC_T, 0)))
    return {"disc": disc, "strap": behind(arm_y, 3.0), "tie_buckles": tie_buckles(arm_y, P.ARM_W / 2 + 3.5)}


def tie_buckles(arm_y, x, y_off=0.0):
    """The joint's two cable-tie buckles, 6 x 10 x 6, centred x from the arm's centre line."""
    b = None
    for r in P.TIE_R:
        k = cq.Workplane("XY").box(6, 10, 6).translate((x, arm_y + y_off, P.AXIS_Z - r))
        b = k if b is None else b.union(k)
    return b


def c_clamp(side, bench_thick, y=-P.LAND_Y):
    """A roomy C-clamp over the table's side edge (side = 1 or -1), its screw on top, handle along the edge of the table."""
    x, edge, top, under = P.LAND_X, P.FOOT_W / 2 + 2.0, P.FOOT_T, -bench_thick
    reach = edge + 35 - x + 12
    c = cq.Workplane("XY").center(x, y).circle(12.0).extrude(140.0).translate((0, 0, top))                      # pad, screw
    c = c.union(cq.Workplane("XY").box(reach, 25, 25, centered=(False, True, False)).translate((x - 12, y, top + 60)))
    c = c.union(cq.Workplane("XY").box(35, 25, top + 85 - under + 25, centered=(False, True, False)).translate((edge, y, under - 25)))
    c = c.union(cq.Workplane("XY").box(reach, 25, 25, centered=(False, True, False)).translate((x - 12, y, under - 25)))
    c = c.union(cq.Workplane("XY").box(80, 10, 10).translate((x, y, top + 135)))                                 # handle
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


def swing_gap(swinging, standing, degrees=range(-90, 91, 15)):
    """(smallest gap through the swing, where, how many pairs were near enough to need measuring)."""
    best, where, measured = 50.0, "none under 50 mm", 0
    for deg in degrees:
        for (na, a), (nb, b) in itertools.product(swing(swinging, deg).items(), standing.items()):
            if nb == "encoder" and na in ("arm", "disc"):
                continue                         # these are fixed to the encoder's shaft, which is drawn with it
            gap = air(a, b, 50.0)
            measured += gap < 50.0
            if gap < best:
                best, where = gap, f"{na} to {nb}, at {deg:+d} deg"
    return best, where, measured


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
    y = ARM_Y_RANGE[0]
    st = static(30.0, clamp=True)
    out = []

    def must_hit(mistake, swinging, standing, least=MIN_AIR, **kw):
        gap, where, _ = swing_gap(swinging, standing, **kw)
        out.append((mistake, gap < least, f"gap {gap:.2f}, {where}"))

    must_hit("arm mounted 5 mm too far back", {**moving(y - 5), **attached(y - 5)}, st)
    tip = cq.Workplane("XZ").center(13.0, P.AXIS_Z).circle(1.5).extrude(-3.0).translate((0, y - DISC_T - 3.0, 0))
    must_hit("disc screw 3 mm too long, poking out behind", {"screw_tip": tip}, st)
    must_hit("table top sticking out 15 mm past the lip", moving(y), {"bench": st["bench"].translate((0, 15, 0))})
    wrong = moving(y)
    must_hit("lower piece fitted BEHIND the upper arm instead of in front",
             {"arm_extension": wrong["arm_extension"].translate((0, -2 * P.ARM_T, 0)),
              "phone": wrong["phone"].translate((0, -2 * P.ARM_T, 0))}, st)
    front = cq.Workplane("XY").box(35, 35, 130, centered=(True, False, True)).translate((70, 1, -25))
    must_hit("C-clamp put over the FRONT edge of the table", moving(y), {"c_clamp": front})
    must_hit("C-clamp 40 mm from the front edge", {**moving(y), "strap": behind(y, 8.0)},
             {"c_clamp": c_clamp(1, 30.0, y=-40.0)}, least=MIN_CLAMP_AIR)
    said = fit_problems({"bracket": st["bracket"], "c_clamp": st["c_clamp"].translate((-40, 60, 0))})
    out.append(("C-clamp pushed in against the encoder's block", bool(said), "; ".join(said)))
    low = moving(y)
    said = fit_problems({"arm_extension": low["arm_extension"], "phone": low["phone"].translate((0, 0, -5))})
    out.append(("phone pushed down through the lip", bool(said), "; ".join(said)))
    said = fit_problems(moving(y, P.EXT_TOP_R - 10))
    out.append(("lower arm joined 10 mm too high", bool(said), "; ".join(said[:2])))
    said = fit_problems({k: v for k, v in moving(y, flipped=True).items() if k != "phone"})
    out.append(("lower piece turned back to front", bool(said), "; ".join(said[:1])))
    return out


def main():
    problems = []
    for arm_y in ARM_Y_RANGE:
        parts = moving(arm_y)
        problems += fit_problems(parts)
        swinging = {**parts, **attached(arm_y)}
        gap, where, n = swing_gap(swinging, static(30.0, clamp=True))
        near = min(swing_gap(swinging, {"c_clamp": c_clamp(side, 30.0)})[0] for side in (1, -1))
        off = f"swing, arm {arm_y - PLATE_FRONT_Y:.0f} off the plate:"
        print(f"{off} nearest to the C-clamp {near:.1f} mm")
        print(f"{off} smallest gap {gap:.2f} mm ({where}); {n} pairs measured")
        for thick in (3.0, 8.0):                 # the armband behind the block, flat or with its buckle there (v11's risk)
            g, w, _ = swing_gap({"strap": behind(arm_y, thick)}, static(30.0), degrees=BUCKLE_DEG)
            print(f"{off} {thick:.0f} mm thick strap behind the block, within 50 degrees: {g:.2f} mm ({w})")
            if g < MIN_AIR:
                problems.append(f"{thick:.0f} mm strap: gap {g:.2f} mm, {w}")
        if near < MIN_CLAMP_AIR:
            problems.append(f"only {near:.1f} mm between the swing and the C-clamp")
        if gap < MIN_AIR or n == 0:
            problems.append(f"swing gap {gap:.2f} mm, {where}; {n} pairs measured")
    assert P.BLOCK_R - P.BAND_PLATE[1] / 2 >= max(P.BLOCK_TOP_MIN_R, max(P.TIE_R) + 10.0)
    for thick, side in itertools.product((15.0, 30.0, 70.0), (1, -1)):
        problems += [f"{thick:.0f} table: {t}" for t in fit_problems(static(thick, clamp=True, side=side))]
    print(f"C-clamp needed: opens to the table's thickness + {P.FOOT_T:.1f} mm, throat at least "
          f"{P.FOOT_W / 2 - P.LAND_X:.0f} mm with the foot's end level with the table's side edge")
    face, key, ov = key_seat(ARM_Y_RANGE[0])
    print(f"joint: flat faces {face:.2f} mm apart, ridge to groove {key:.3f} mm, overlap {ov:.1f} mm3")
    if abs(face - P.KEY_GAP) > 0.02 or key > 0.02 or ov > TOL:
        problems.append(f"the ridge does not seat on its flanks: faces {face:.2f}, ridge {key:.3f}, overlap {ov:.1f}")
    for name in ("bracket", "arm", "arm_lower"):
        print(f"unsupported overhang when printed: {name} {overhang(name):.0f} mm2")
    for name in P.PARTS:
        w = P.printable(name).val()
        bb = w.BoundingBox()
        if max(bb.xlen, bb.ylen) + 2 * BRIM > P.MAX_PRINT + 0.01 or bb.zlen > P.MAX_PRINT or not w.isValid() or len(P.printable(name).solids().vals()) != 1:
            problems.append(f"{name}: too long for the printer with a {BRIM:.0f} mm brim, or not one valid solid")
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
