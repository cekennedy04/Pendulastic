"""Shaded preview of the pilot assembly (matplotlib; no CAD viewer needed)."""
import os
import sys

import cadquery as cq

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pilot_parts as P

ARM_Y = 18.0               # platform 5 mm + shaft 13 mm (datasheet): the disc's face cannot be further out
PHONE = (75.0, 150.0, 9.0)


def placed(radius=300.0, ext_top_hole_on=150.0, bench_thick=30.0):
    az = P.AXIS_Z
    arm = P.arm().rotate((0, 0, 0), (1, 0, 0), 90).translate((0, ARM_Y + P.ARM_T, az))
    ext_top_r = ext_top_hole_on - P.EXT_HOLES[0]
    ext = (P.arm_extension().rotate((0, 0, 0), (1, 0, 0), 90)
           .translate((0, ARM_Y + 2 * P.ARM_T, az - ext_top_r)))

    def on_arm(w):                                   # the block's channel sits over the lower arm
        return (w.rotate((0, 0, 0), (1, 0, 0), -90).rotate((0, 0, 0), (0, 1, 0), 180)
                .translate((0, ARM_Y + P.ARM_T, az - radius)))
    phone = (cq.Workplane("XY").box(*PHONE, centered=(True, True, False))
             .translate((0, 0, P.BAND_PLATE[2] + 2.0)).edges("|Z").fillet(8.0))
    enc = (cq.Workplane("XZ").center(0, az).circle(P.ENC_BODY_D / 2).extrude(35.0)
           .union(cq.Workplane("XZ").center(0, az).circle(3.0).extrude(-ARM_Y))
           .union(cq.Workplane("XZ").center(0, az).circle(15.0).extrude(-3.0).translate((0, ARM_Y, 0))))
    bench = cq.Workplane("XY").box(300, 160, bench_thick, centered=(True, False, False)).translate((0, -160 - P.WEB_BACK, -bench_thick))
    x, z = P.peg_positions()[1]
    peg = P.release_pin().rotate((0, 0, 0), (1, 0, 0), -90).translate((x, 0, az + z))
    # the two clamp bolts, screwed up until their pads meet the underside of the table
    clamp = None
    for cx in (-P.CLAMP_X, P.CLAMP_X):
        tip = -bench_thick - 4.0
        one = (P.clamp_pad().translate((cx, -P.CLAMP_Y, -bench_thick - 8.0))
               .union(cq.Workplane("XY").workplane(offset=tip - P.CLAMP_BOLT_LEN).center(cx, -P.CLAMP_Y)
                      .circle(4.0).extrude(P.CLAMP_BOLT_LEN))
               .union(P.clamp_knob().translate((cx, -P.CLAMP_Y, tip - P.CLAMP_BOLT_LEN - 6.0))))
        clamp = one if clamp is None else clamp.union(one)
    return [("bench", bench, "#d9d2c5"), ("bracket", P.bracket(), "#4c78a8"), ("encoder", enc, "#333333"),
            ("release pin", peg, "#f2cf5b"), ("table clamp", clamp, "#b279a2"), ("arm", arm, "#f58518"),
            ("arm extension", ext, "#e45756"), ("armband plate", on_arm(P.armband_plate()), "#54a24b"),
            ("phone", on_arm(phone), "#bab0ac")]


def draw(out_dir):
    """Two shaded views with real hidden-surface removal (VTK, off screen)."""
    from cadquery.vis import show
    asm = cq.Assembly()
    for name, w, colour in placed():
        asm.add(w.rotate((0, 0, 0), (0, 0, 1), 180), name=name, color=cq.Color(*[int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]))
    paths = []
    for tag, kw in (("front", dict(roll=0, elevation=-80, zoom=1.0)), ("angle", dict(roll=-25, elevation=-65, zoom=1.0))):
        path = os.path.join(out_dir, f"assembly_{tag}.png")
        show(asm, width=900, height=900, screenshot=path, interact=False, **kw)
        paths.append(path)
    return paths


if __name__ == "__main__":
    for p in draw(os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")):
        print(p)
