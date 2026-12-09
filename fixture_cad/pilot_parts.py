"""Printed parts for the encoder-pendulum PILOT (phone only, no weights).

No part is longer than 250 mm (the printer's limit). The arm is two 250 mm pieces that overlap
by 80 mm and are joined at ONE fixed length: 400 mm from the shaft centre to the tip (owner,
2026-12-09: no adjustable extension; one 200 mm piece looked far too small next to the phone).
Two dowels 50 mm apart set the pieces' alignment and stop them turning against each other
(0.1 mm of hole play is 0.11 deg); two cable ties in grooves between them hold the pieces
together, so the joint can be undone without glue or bolts. One dowel is thicker and the other
sits off centre, so no other pair of holes, and no other way round, lines up. The block the phone's armband wraps round
is printed as part of the lower piece (owner, 2026-12-09: no block pins), so nothing can shift
between the phone and the arm except the armband itself.

The arm hangs directly on the encoder's flange, so the encoder's own bearing carries the arm
and the phone (about 0.4 kg). That is a pilot shortcut: the approved design
(docs/plans/2026-12-04-001-design-encoder-pendulum-fixture-hardware.md) keeps the load off the
encoder with a separate shaft and bearings, and is still required before any weights go on.

Hardware (owner, 2026-12-07: as little as possible): four M3 screws hold the arm to the
encoder's disc, because any play there is a measurement error. The table clamp (owner,
2026-12-08: a screw from below, like a table-top grinder) is printed too, screws and nuts
(owner, 2026-12-09: no metal bolts).
Everything else is printed or strapped: armband strap, cable ties. The rigid cradle (cradle + moving_jaw) is optional
and is the only other part that needs screws.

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
BASE = (90.0, 130.0, 12.0) # along bench edge, into the bench, thickness (owner 2026-12-08: longer, was 70; 12 thick, was 8,
                           # for the clamp load)
JAW_DEPTH = 110.0          # how far the lower jaw reaches under the bench (was 50)
RING_DEPTH = 30.0          # the V block under the encoder, front to back
JAW_DROP = 80.0            # bench top to the lower jaw (was 62): tables from about 10 to 70 mm thick
JAW_T = 24.0               # lower jaw thickness: an 18 mm printed nut with 6 mm of solid plastic under it
WEB_BACK = 8.0             # the hook's web is this much thicker towards the table, below the table top only
                           # (forwards would eat the arm's clearance); the table edge stops against it
# Table clamp: two printed screws, the knob part of the screw, come up through the lower jaw and
# press a pad on the underside of the table. Each turns in a separate printed nut that drops into
# a hex pocket in the top of the jaw; the load pushes the nut DOWN onto solid plastic. The nut is
# separate because the bracket prints on its side, which would leave a thread in it rough, and so
# that a bad thread costs a small nut and not the bracket.
CLAMP_X, CLAMP_Y = 24.0, 30.0      # two screws, this far either side of centre and in from the bracket's front.
# Close to the web: the bending in the hook is the screw's force x its distance to the web. The
# 32 mm pad still lands 6 mm in from the table edge.
SCREW_D, SCREW_P, SCREW_DEPTH = 18.0, 5.0, 1.5   # thread: 45 degree flanks, so it prints upright without support
SCREW_GAP = 0.4                    # clearance on the radius between screw and nut
SCREW_LEN = 94.0                   # knob to tip: the knob still clears the jaw on a 10 mm table
SPIGOT_D, SPIGOT_L = 10.0, 5.0     # plain tip that sits in the pad
KNOB_D, KNOB_H = 40.0, 14.0
LEAD_IN = 1.8                      # the thread's tapered end, below the spigot
NUT_AF, NUT_H = 28.0, 18.0         # 3.2 full turns engaged
NUT_FIT = 1.0                      # the pocket is this much wider than the nut across flats (0.5 a side). Generous:
                                   # the bracket prints on its side, so the pocket's sides come out rough, and the
                                   # nut only has to be kept from turning
POCKET_TOP = 17.0                  # the pocket's roof as printed (+x side): 45 degree slopes up to a 12 mm flat bridge
HOOK_GUSSET = 6.0                  # 45 degree fillet where the lower jaw meets the web, the hook's most loaded corner
PLATE_T_FRONT = 6.0        # front plate: encoder stop, and the web down to the lower jaw
V_APEX_Z = BASE[2] + 6.0                         # bottom of the V the encoder body rests in
AXIS_Z = V_APEX_Z + (ENC_BODY_D / 2) * math.sqrt(2.0)   # shaft height for a 38 mm body (35-41 mm bodies sit +/-2 mm)
SLOT_R = (6.5, 14.5)       # the hub's slots take a 4-hole disc with opposite holes 13 to 29 mm apart

# ── arm ──
ARM_W, ARM_T = 24.0, 10.0
MAX_PRINT = 250.0          # owner, 2026-12-04: the longest part the printer can make
HUB_D = 40.0
ARM_TIP_R = MAX_PRINT - HUB_D / 2                # upper piece: hub plus bar is exactly 250 mm
HOLE_PITCH = 25.0
ARM_HOLES_R = tuple(50.0 + HOLE_PITCH * k for k in range(5))      # 50 .. 150 mm from the pivot (cradle)
EXT_LEN = MAX_PRINT                              # lower piece, bolts onto the upper one
EXT_TOP_R = 150.0          # the lower piece's top end, from the pivot: tip at 150 + 250 = 400
JOINT_R = (162.5, 212.5)   # dowels, 50 apart (review 2026-12-09: 25 apart doubled the play's angle)
TIE_R = (175.0, 200.0)     # cable-tie grooves between the dowels (lower piece: 25 and 50 from its top)
JOINT_X = (0.0, 2.0)       # the lower dowel is 2 off centre and the upper one thicker, so that the two pieces
JOINT_D = (6.0, 4.5)       # can only be joined one way (fit_check.ways_to_join): the cradle's holes are also 50 apart
EXT_HOLES = tuple(r - EXT_TOP_R for r in JOINT_R)   # lower piece: only the two dowel holes (12.5, 62.5)
TIE_W, TIE_DEPTH = 4.2, 1.4   # for ties up to 3.6 wide and 1.3 thick: the band lies flush

# ── phone cradle ──
PHONE_W = (64.0, 85.0)     # narrowest bare iPhone to widest in a case
PHONE_T = (7.5, 12.0)      # thickness of those two
JAW_H, JAW_LEAN_DEG = 16.0, 20.0
PLATE_T, PLATE_LEN = 6.5, 110.0
M4, M4_HEAD, M4_NUT_AF = 4.5, 8.5, 7.2

# ── armband block ──
BAND_PLATE = (93.0, 170.0, 22.0)  # 2026-12-08, was 85 x 30: same strap circumference (block plus phone about
                                  # 25 cm round), but the phone sits 8 mm closer to the encoder, which cuts the
                                  # bending on the encoder's bearing by about 15 %
BAND_LIP = (70.0, 6.0, 16.0)      # owner, 2026-12-07: a raised lip at the bottom so the phone cannot slide down.
# Owner, 2026-12-08: make it large enough. It was 10 high, less than the stack it has to stop: the
# armband's back panel (about 1.5), a phone in a case (up to 12) and the clear window (about 1),
# about 14.5 in all. 16 stops the whole edge; 70 wide stays inside the block's rounded corners.
PADDLE_AT = EXT_LEN - BAND_PLATE[1] / 2   # block centre, from the lower piece's top end: its bottom
                                           # edge flush with the piece's end (165: block spans 80..250,
                                           # 230..400 from the pivot, below the ties and the upper arm)
BLOCK_TOP_MIN_R = HUB_D / 2 + 6.0  # the block's top edge stays below the arm's round hub, clear of the disc screws


def _nut_pocket():
    """What is cut out for a clamp nut, its floor at z = 0: a hexagon, with its +x end (the roof,
    when the bracket prints on its side) opened out to 45 degree slopes and a short flat top."""
    half = (NUT_AF + NUT_FIT) / 2
    side = half * math.tan(math.pi / 6)                                 # half a hexagon side
    rise = POCKET_TOP - side
    return (cq.Workplane("XY").polyline([(-2 * side, 0), (-side, -half), (side, -half), (POCKET_TOP, -half + rise),
                                         (POCKET_TOP, half - rise), (side, half), (-side, half)]).close().extrude(NUT_H))


def nut_pocket_gauge():
    """A block with one nut pocket, cut and printed the same way as the bracket's. Print it before
    the bracket: if a clamp_nut does not drop in here, it will not drop into the bracket either."""
    b = (cq.Workplane("XY").box(2 * POCKET_TOP + 8, NUT_AF + NUT_FIT + 8, NUT_H + 3, centered=(True, True, False))
         .translate((0, 0, -3.0)))
    return b.cut(_nut_pocket()).cut(cq.Workplane("XY").workplane(offset=-3).circle(SCREW_D / 2 + 1.0).extrude(3))


def bracket():
    """One piece, no screws, and no dimension of the encoder has to be exact: the body lies in a
    V (any diameter from 35 to 41 mm centres itself) with its face against the front plate, held
    down by two cable ties through the tunnels under the V. The bracket hooks over the table
    edge and is clamped from below by two printed screws. There is no release stop (2026-12-08): a
    stop near the shaft turns any push on the arm into a load on the encoder's bearing about 8
    times larger, so the arm is lifted to the angle shown live on the hub page instead.
    Print it lying on its side, the +x side up (the nut pockets' roofs are shaped for that side)."""
    bx, by, bz = BASE
    base = cq.Workplane("XY").box(bx, by, bz, centered=(True, False, False)).translate((0, -by, 0))
    vee_top = V_APEX_Z + 16.0
    clip = (cq.Workplane("XY").box(56.0, RING_DEPTH, vee_top - bz, centered=(True, False, False))
            .translate((0, -RING_DEPTH, bz)))
    front = (cq.Workplane("XY").box(bx, PLATE_T_FRONT, bz + JAW_DROP + JAW_T, centered=(True, False, False))
             .translate((0, 0, -JAW_DROP - JAW_T)))                     # web, bench edge to lower jaw
    back = (cq.Workplane("XY").box(bx, WEB_BACK, JAW_DROP + JAW_T, centered=(True, False, False))
            .translate((0, -WEB_BACK, -JAW_DROP - JAW_T)))              # the same web, thickened towards the table
    plate = (cq.Workplane("XY").box(bx, PLATE_T_FRONT, AXIS_Z + ENC_BOSS_D / 2 + 8.0 - bz, centered=(True, False, False))
             .translate((0, 0, bz)))
    jaw = (cq.Workplane("XY").box(bx, JAW_DEPTH + PLATE_T_FRONT, JAW_T, centered=(True, False, False))
           .translate((0, -JAW_DEPTH, -JAW_DROP - JAW_T)))
    gusset = (cq.Workplane("YZ").polyline([(-WEB_BACK, -JAW_DROP), (-WEB_BACK - HOOK_GUSSET, -JAW_DROP),
                                            (-WEB_BACK, -JAW_DROP + HOOK_GUSSET)]).close()
              .extrude(bx).translate((-bx / 2, 0, 0)))
    body = base.union(clip).union(front).union(back).union(plate).union(jaw).union(gusset)
    for x in (-CLAMP_X, CLAMP_X):                                       # clamp screws and their nut pockets
        body = body.cut(cq.Workplane("XY").workplane(offset=-JAW_DROP - JAW_T).center(x, -CLAMP_Y)
                        .circle(SCREW_D / 2 + 1.0).extrude(JAW_T))
        body = body.cut(_nut_pocket().translate((x, -CLAMP_Y, -JAW_DROP - NUT_H)))
    vee = (cq.Workplane("XZ").polyline([(0, V_APEX_Z), (40, V_APEX_Z + 40), (-40, V_APEX_Z + 40)]).close()
           .extrude(RING_DEPTH + 1))                                    # 90 degree V: any round body centres itself
    body = body.cut(vee)
    for dz in (-3.0, 0.0, 3.0):                                         # tall opening for the front platform
        body = body.cut(cq.Workplane("XZ").center(0, AXIS_Z + dz).circle((ENC_BOSS_D + 4.0) / 2)
                        .extrude(-PLATE_T_FRONT - 1))
    for yc in (-7.0, -23.0):                                            # two tunnels, a cable tie in each, so the
        body = body.cut(cq.Workplane("XY").box(bx + 2, 7.0, 3.0, centered=(True, False, False))   # body cannot
                        .translate((0, yc - 3.5, bz + 1.0)))            # pitch in the V as the arm swings
    return body


def joint_pin(d=JOINT_D[1]):
    """Plain dowel, as long as the two arm pieces are thick together, so nothing stands proud on
    either side. The same size as its hole: printed holes come out small, so it is a firm push
    fit, and any play here turns the phone against the encoder."""
    return cq.Workplane("XY").circle(d / 2).extrude(2 * ARM_T - 0.4).faces(">Z or <Z").chamfer(0.5)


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


def clamp_pad():
    """Sits on the tip of a clamp screw so the screw does not mark the table. Print hole-up."""
    return (cq.Workplane("XY").circle(16.0).extrude(8.0).faces(">Z").edges().chamfer(1.0)
            .cut(cq.Workplane("XY").workplane(offset=4.0).circle(SPIGOT_D / 2 + FIT).extrude(4.0)))


def _thread(z0, z1, gap=0.0):
    """A threaded rod from z0 to z1 (gap > 0: fattened all round, to cut a nut with). The helix
    always starts from a whole pitch, so any two threads are in step when moved by whole pitches."""
    rc = SCREW_D / 2 - SCREW_DEPTH + gap                                 # root radius
    ro = SCREW_D / 2 + gap
    flat = SCREW_P / 2 - SCREW_DEPTH                                    # flat on the crest
    inside = 0.4                                                        # the ridge starts inside the core
    hw_out, hw_in = flat / 2, flat / 2 + SCREW_DEPTH                    # 45 degree flanks
    start = (math.floor(z0 / SCREW_P) - 1) * SCREW_P
    height = (math.ceil((z1 - start) / SCREW_P) + 1) * SCREW_P
    corners = [(rc - inside, -hw_in), (rc, -hw_in), (ro, -hw_out), (ro, hw_out), (rc, hw_in), (rc - inside, hw_in)]
    rails = [cq.Wire.makeHelix(SCREW_P, height, rad).translate(cq.Vector(0, 0, start + dz)) for rad, dz in corners]
    faces = [cq.Face.makeRuledSurface(rails[k], rails[(k + 1) % 6]) for k in range(6)]
    for end in (0.0, 1.0):                                              # close the two ends of the ridge
        faces.append(cq.Face.makeFromWires(cq.Wire.makePolygon([w.positionAt(end) for w in rails], close=True)))
    ridge = cq.Workplane(cq.Solid.makeSolid(cq.Shell.makeShell(faces)).fix())
    if ridge.val().Volume() < 0:
        ridge = cq.Workplane(cq.Solid(ridge.val().wrapped.Reversed()))
    core = cq.Workplane("XY").workplane(offset=z0).circle(rc).extrude(z1 - z0)
    keep = cq.Workplane("XY").workplane(offset=z0).circle(ro + 1).extrude(z1 - z0)
    return core.union(ridge.intersect(keep))


def clamp_screw(length=SCREW_LEN):
    """Clamp screw and its knob in one. Knob underside at z = 0. Print standing on the knob."""
    k = cq.Workplane("XY").circle(KNOB_D / 2).extrude(KNOB_H)
    for i in range(8):
        t = 2 * math.pi * i / 8
        k = k.cut(cq.Workplane("XY").center((KNOB_D / 2 + 3) * math.cos(t), (KNOB_D / 2 + 3) * math.sin(t))
                  .circle(6.0).extrude(KNOB_H))
    top = KNOB_H + length - SPIGOT_L
    rod = _thread(KNOB_H - 1.0, top)
    lead = cq.Workplane("XY").circle(SCREW_D / 2 + 1).extrude(top).faces(">Z").chamfer(LEAD_IN + 1.0)   # lead-in
    spigot = cq.Workplane("XY").workplane(offset=top - 1).circle(SPIGOT_D / 2).extrude(SPIGOT_L + 1).faces(">Z").chamfer(1.0)
    return k.union(rod.intersect(lead)).union(spigot)


def clamp_nut():
    """Drops into the hex pocket in the lower jaw. Print flat."""
    n = cq.Workplane("XY").polygon(6, NUT_AF / math.cos(math.pi / 6)).extrude(NUT_H)
    n = n.cut(_thread(-SCREW_P, NUT_H + SCREW_P, SCREW_GAP))
    ro = SCREW_D / 2 + SCREW_GAP                                         # lead-in, both faces
    for z, h in ((0.0, 1.0), (NUT_H, -1.0)):
        n = n.cut(cq.Workplane("XY").add(cq.Solid.makeCone(ro + 0.3, ro - 0.7, 1.0, cq.Vector(0, 0, z), cq.Vector(0, 0, h))))
    return n


def clamp_in_place(x, bench_thick, plain=False):
    """One side of the table clamp, tightened on a table this thick: (pad, screw, nut). plain:
    screw and nut as solid envelopes without threads, quick and safe for collision booleans."""
    tip = -bench_thick - 4.0                                             # on the floor of the pad's hole
    foot, seat = tip - SCREW_LEN - KNOB_H, -JAW_DROP - NUT_H             # knob's underside; the nut's
    if plain:
        screw = (cq.Workplane("XY").circle(KNOB_D / 2).extrude(KNOB_H)
                 .union(cq.Workplane("XY").circle(SCREW_D / 2).extrude(KNOB_H + SCREW_LEN - SPIGOT_L))
                 .union(cq.Workplane("XY").circle(SPIGOT_D / 2).extrude(KNOB_H + SCREW_LEN)))
        nut = cq.Workplane("XY").polygon(6, NUT_AF / math.cos(math.pi / 6)).extrude(NUT_H)
    else:
        turn = 360.0 * ((foot - seat) % SCREW_P) / SCREW_P               # so the two threads mesh
        screw = clamp_screw().rotate((0, 0, 0), (0, 0, 1), turn)
        nut = clamp_nut()
    return (clamp_pad().rotate((0, 0, 0), (1, 0, 0), 180).translate((x, -CLAMP_Y, -bench_thick)),
            screw.translate((x, -CLAMP_Y, foot)), nut.translate((x, -CLAMP_Y, seat)))


def thread_engaged(bench_thick):
    """Length of full thread the screw and nut share on a table this thick."""
    tip = -bench_thick - 4.0
    return (min(-JAW_DROP - 1.0, tip - SPIGOT_L - LEAD_IN)
            - max(-JAW_DROP - NUT_H + 1.0, tip - SCREW_LEN))


def thread_test_screw():
    """A short screw to try in a clamp_nut before printing anything else."""
    return clamp_screw(35.0)


def spacer(thick):
    def make():
        return cq.Workplane("XY").box(50.0, 40.0, thick, centered=(True, True, False))
    return make


def arm(screw_d=FLANGE_HOLE_D):
    """Upper piece: hub for the encoder's disc and a bar with a hole every 25 mm. The hub has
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
    for x, r, d in [(0.0, r, M4) for r in ARM_HOLES_R] + list(zip(JOINT_X, JOINT_R, JOINT_D)):
        a = a.cut(cq.Workplane("XY").center(x, -r).circle(d / 2).extrude(ARM_T))
    for r in TIE_R:                                                      # groove on the back (top as printed)
        a = a.cut(_tie_groove(-r, on_top=True))
    return a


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
    at z = 0, joined to the upper arm by two dowels; the block's back is flush with the bar's back
    (z = ARM_T), phone face and lip to the front (-z). Prints back down, lip up, no supports."""
    half = ARM_W / 2
    e = cq.Workplane("XY").center(0, -EXT_LEN / 2).rect(ARM_W, EXT_LEN - ARM_W).extrude(ARM_T)
    for y in (-half, -(EXT_LEN - half)):
        e = e.union(cq.Workplane("XY").center(0, y).circle(half).extrude(ARM_T))
    for x, y, d in zip(JOINT_X, EXT_HOLES, JOINT_D):
        e = e.cut(cq.Workplane("XY").center(x, -y).circle(d / 2).extrude(ARM_T))
    e = e.cut(cq.Workplane("XY").center(0, -4.0).rect(6, 0.8).extrude(0.6))   # top mark, on the grooved front
    for r in TIE_R:                                                      # groove on the front (bottom as printed)
        e = e.cut(_tie_groove(-(r - EXT_TOP_R), on_top=False))
    block = _band_body().mirror("XY").translate((0, -PADDLE_AT, ARM_T))
    return e.union(block)


def _jaw_profile(width, inner_at_left):
    """Cross-section of a jaw: the inner face leans over the phone and presses it onto the plate."""
    lean = JAW_H * math.tan(math.radians(JAW_LEAN_DEG))
    pts = [(0, 0), (width, 0), (width, JAW_H), (-lean, JAW_H)] if inner_at_left else \
          [(0, 0), (width, 0), (width + lean, JAW_H), (0, JAW_H)]
    return pts


FIXED_FACE_X = -37.0       # inner face of the fixed jaw; the arm centre line is x = 0
JAW_W = 37.0
JAW_SLOT_END = 6.0         # slot centre line stops this far from the jaw's edges
# Both jaws lean in over the phone, so the gap that matters is the one at the height of the
# phone's top edge, not at the plate. At the plate the jaws must stand this far apart:
_LEAN = math.tan(math.radians(JAW_LEAN_DEG))
JAW_GAP = (PHONE_W[0] + 2 * PHONE_T[0] * _LEAN, PHONE_W[1] + 2 * PHONE_T[1] * _LEAN)   # about 69.5 to 93.7
# The screw sits where the jaw, pushed fully in, closes on the narrowest phone; the slot's travel
# then opens it to the widest.
JAW_SCREW_X = FIXED_FACE_X + JAW_GAP[0] + (JAW_W - JAW_SLOT_END)


def cradle():
    x0, x1 = FIXED_FACE_X - 10.0, JAW_SCREW_X + 13.0     # room for the trapped nut and a wall beyond it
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


def moving_jaw():
    j = (cq.Workplane("XZ").polyline(_jaw_profile(JAW_W, True)).close().extrude(PLATE_LEN - 8)
         .translate((0, (PLATE_LEN - 8) / 2, 0)))
    travel = JAW_W - 2 * JAW_SLOT_END                # how far the screw can move along the slot
    assert travel >= JAW_GAP[1] - JAW_GAP[0], "the jaw's slot is shorter than the phone range"
    for y in (-30.0, 30.0):
        j = j.cut(cq.Workplane("XY").center(JAW_W / 2, y).slot2D(travel + M4, M4).extrude(JAW_H))
        j = j.cut(cq.Workplane("XY").center(JAW_W / 2, y).slot2D(travel + M4_HEAD, M4_HEAD).extrude(6.0)
                  .translate((0, 0, JAW_H - 6.0)))
    return j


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


PARTS = {"fit_gauge": fit_gauge, "bracket": bracket, "arm": arm, "arm_M4": lambda: arm(4.4), "arm_lower": arm_extension,
         "cradle": cradle, "moving_jaw": moving_jaw, "clamp_pad": clamp_pad, "clamp_screw": clamp_screw,
         "clamp_nut": clamp_nut, "thread_test_screw": thread_test_screw, "nut_pocket_gauge": nut_pocket_gauge,
         "joint_pin": joint_pin, "joint_pin_thick": lambda: joint_pin(JOINT_D[0]),
         "spacer_10": spacer(10.0), "spacer_20": spacer(20.0)}

#: In the print set, parts that are not needed to start go in these folders.
SUBFOLDER = {"fit_gauge": "optional", "spacer_10": "optional", "spacer_20": "optional",
             "cradle": "optional_rigid_phone_holder", "moving_jaw": "optional_rigid_phone_holder"}


def printable(name):
    """A part the way up it prints, its lowest point on the bed."""
    w = PARTS[name]()
    if name in ("bracket", "nut_pocket_gauge"):
        w = w.rotate((0, 0, 0), (0, 1, 0), -90)                         # +x up
    if name == "arm_lower":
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
