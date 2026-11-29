#!/usr/bin/env python3
"""Generate showcase.sdf: PX4's lawn world plus a helipad and a slalom course.

Usage: python3 make_showcase.py <lawn.sdf> <showcase.sdf>

The course is built from plain boxes and cylinders, which are cheap to draw with CPU
rendering (the Docker setup has no GPU), so the 3D view stays smooth.
Gazebo world frame is ENU: +x east (the drone's initial heading), +y north.
"""
import sys

COLORS = {
    'orange': '1 0.45 0.05 1',
    'blue': '0.1 0.45 1 1',
    'white': '0.95 0.95 0.95 1',
    'red': '0.9 0.12 0.12 1',
}


def box(name, x, y, z, sx, sy, sz, color, yaw=0.0):
    return f"""
    <model name="{name}">
      <static>true</static>
      <pose>{x} {y} {z} 0 0 {yaw}</pose>
      <link name="link">
        <collision name="c"><geometry><box><size>{sx} {sy} {sz}</size></box></geometry></collision>
        <visual name="v">
          <cast_shadows>true</cast_shadows>
          <geometry><box><size>{sx} {sy} {sz}</size></box></geometry>
          <material><ambient>{COLORS[color]}</ambient><diffuse>{COLORS[color]}</diffuse></material>
        </visual>
      </link>
    </model>"""


def cylinder(name, x, y, z, r, h, color):
    return f"""
    <model name="{name}">
      <static>true</static>
      <pose>{x} {y} {z} 0 0 0</pose>
      <link name="link">
        <collision name="c"><geometry><cylinder><radius>{r}</radius><length>{h}</length></cylinder></geometry></collision>
        <visual name="v">
          <cast_shadows>true</cast_shadows>
          <geometry><cylinder><radius>{r}</radius><length>{h}</length></cylinder></geometry>
          <material><ambient>{COLORS[color]}</ambient><diffuse>{COLORS[color]}</diffuse></material>
        </visual>
      </link>
    </model>"""


def gate(i, x, y, color, width=3.0, height=3.5, yaw=0.0):
    """A square gate the drone can fly through (posts + top bar), facing along x."""
    half = width / 2
    t = 0.18
    parts = [
        box(f"gate{i}_left", x, y - half, height / 2, t, t, height, color),
        box(f"gate{i}_right", x, y + half, height / 2, t, t, height, color),
        box(f"gate{i}_top", x, y, height, t, width + t, t, color),
    ]
    return ''.join(parts)


def course():
    out = []
    # Helipad at the take-off point (PX4 model, already on the resource path)
    out.append("""
    <include>
      <uri>model://helipad</uri>
      <name>helipad</name>
      <pose>0 0 0.01 0 0 0</pose>
    </include>""")
    # Slalom of gates heading east, alternating left/right
    for i, (x, y, color) in enumerate([(10, 0, 'orange'), (20, 4, 'blue'), (30, -4, 'orange'),
                                       (40, 4, 'blue'), (50, 0, 'orange')]):
        out.append(gate(i, x, y, color))
    # Pylons lining the course for a sense of speed
    for i, x in enumerate(range(5, 56, 5)):
        for side, y in (('l', -9), ('r', 9)):
            out.append(cylinder(f"pylon_{side}{i}", x, y, 0.5, 0.25, 1.0,
                                'red' if i % 2 else 'white'))
    # A landing marker at the end of the course
    out.append(box("finish_pad", 60, 0, 0.02, 4, 4, 0.04, 'white'))
    out.append(box("finish_stripe", 60, 0, 0.05, 4, 0.5, 0.02, 'red'))
    return ''.join(out)


def main(src, dst):
    sdf = open(src, encoding='utf-8-sig').read()
    sdf = sdf.replace('<world name="lawn">', '<world name="showcase">')
    sdf = sdf.replace('<grid>true</grid>', '<grid>false</grid>')
    # CPU rendering: shadow maps (several extra render passes per frame) and the animated
    # cloud sky are the most expensive per-frame costs, so turn them off for smooth motion.
    sdf = sdf.replace('<shadows>true</shadows>', '<shadows>false</shadows>')
    sdf = sdf.replace("""<sky>
        <clouds>
          <speed>12</speed>
        </clouds>
      </sky>""", '')
    sdf = sdf.replace('<background>0.3 0.3 0.3 0.3</background>', '<background>0.62 0.78 0.95 1</background>')
    # Keep shadows from the main sun only: a second shadow-casting light doubles the cost
    sdf = sdf.replace("""<light type="directional" name="sun_2">
      <cast_shadows>true</cast_shadows>""", """<light type="directional" name="sun_2">
      <cast_shadows>false</cast_shadows>""")
    sdf = sdf.replace('<spherical_coordinates>', course() + '\n    <spherical_coordinates>', 1)
    open(dst, 'w', encoding='utf-8').write(sdf)


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
