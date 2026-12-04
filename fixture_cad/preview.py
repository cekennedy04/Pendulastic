"""Shaded preview of the pilot assembly (matplotlib; no CAD viewer needed)."""
import os
import sys

import cadquery as cq

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pilot_parts as P

ARM_Y = 22.0               # GUESS: how far the flange face stands off the bracket front
PHONE = (75.0, 150.0, 9.0)


def placed(radius=300.0, ext_top_hole_on=150.0):
    az = P.AXIS_Z
    arm = P.arm().rotate((0, 0, 0), (1, 0, 0), 90).translate((0, ARM_Y + P.ARM_T, az))
    # the lower piece lies in front of the upper one; its first hole sits on the chosen upper hole
    ext_top_r = ext_top_hole_on - P.EXT_HOLES[0]
    ext = (P.arm_extension().rotate((0, 0, 0), (1, 0, 0), 90)
           .translate((0, ARM_Y + 2 * P.ARM_T, az - ext_top_r)))
    plate = P.peg_plate().rotate((0, 0, 0), (1, 0, 0), 90).translate((0, 5.0, az))

    def on_arm(w):
        return (w.rotate((0, 0, 0), (1, 0, 0), -90).rotate((0, 0, 0), (0, 1, 0), 180)
                .translate((0, ARM_Y + 2 * P.ARM_T, az - radius)))
    jaw = P.moving_jaw().translate((P.FIXED_FACE_X + PHONE[0], 0, P.PLATE_T))
    phone = (cq.Workplane("XY").box(*PHONE, centered=(False, True, False))
             .translate((P.FIXED_FACE_X, 26.0, P.PLATE_T)).edges("|Z").fillet(8.0))
    enc = (cq.Workplane("XZ").center(0, az).circle(P.ENC_BODY_D / 2).extrude(35.0)
           .union(cq.Workplane("XZ").center(0, az).circle(3.0).extrude(-ARM_Y))
           .union(cq.Workplane("XZ").center(0, az).circle(15.0).extrude(-3.0).translate((0, ARM_Y, 0))))
    bench = cq.Workplane("XY").box(360, 200, 30, centered=(True, False, False)).translate((0, -200, -30))
    return [("bench", bench, "#d9d2c5"), ("bracket", P.bracket(), "#4c78a8"), ("encoder", enc, "#333333"),
            ("peg plate", plate, "#9ecae9"), ("arm", arm, "#f58518"), ("arm extension", ext, "#e45756"), ("cradle", on_arm(P.cradle()), "#54a24b"),
            ("jaw", on_arm(jaw), "#88d27a"), ("phone", on_arm(phone), "#bab0ac")]


def draw(out_dir):
    """Two shaded views with real hidden-surface removal (VTK, off screen)."""
    from cadquery.vis import show
    asm = cq.Assembly()
    for name, w, colour in placed():
        if name == "bench":
            continue                      # drawn only in the first view; it hides the parts otherwise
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
