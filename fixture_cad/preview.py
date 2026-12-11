"""Shaded preview of the pilot assembly (matplotlib; no CAD viewer needed)."""
import os
import sys

import cadquery as cq

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pilot_parts as P

ARM_Y = 18.0               # platform 5 mm + shaft 13 mm (datasheet): the disc's face cannot be further out
PHONE = (75.0, 150.0, 9.0)


def placed(radius=None, bench_thick=30.0):
    az = P.AXIS_Z
    arm = P.arm().rotate((0, 0, 0), (1, 0, 0), 90).translate((0, ARM_Y + P.ARM_T, az))
    ext_top_r = P.EXT_TOP_R
    radius = radius or ext_top_r + P.PADDLE_AT       # the block is part of the lower piece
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
    import fit_check as F
    st = F.static(bench_thick, clamp=True)
    return [("bench", st["bench"], "#d9d2c5"), ("bracket", P.bracket(), "#4c78a8"), ("encoder", enc, "#333333"),
            ("c-clamp", st["c_clamp"], "#b279a2"), ("arm", arm, "#f58518"),
            ("arm extension", ext, "#e45756"), 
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
