# 3D viewer

## 3D assembly viewer ("montada", "montagem 3d")
Build the HTML from the SAME shapely polygons as the DXF: `part(num, label, polygon, o, u, v, n, t, color, ex, noedge=False, badge=True, material="mdf")`, then `write_html`. `o` = 3D position of the polygon's (0,0), `u`,`v` in-plane axes, `n` extrusion, `t` thickness. Walls: OUTER face on the plane, extrude inward; right = facing x up. Tilted parts: shift `o` by `(t/2) * n`. Art = second 0.3 mm dark part (`noedge=True`, same `num`, 0.25 mm proud, mirrored in u when viewed from the other side). `simplify=0.05`.
- **Always set `material`** on what is not MDF: `"acrylic"` (see-through), `"printed"` (3D printed), `"bought"` (motors, boards, sensors, screws, bought wheels). The "Cor por material" box recolors by material with a key; check that view once.
- Printed or downloaded parts with their real shape: `mesh(num, label, stl, color, o, u, v, n, ex)` (STL point (x, y, z) goes to
  `o + x*u + y*v + z*n`, up to 150k triangles). Looks only: `collide` refuses meshes, so run the collision test on extruded
  stand-ins and say that the mesh itself was not tested.
- **Special wheels (omni, mecanum) always show their rollers**, never a plain cylinder: collision checks keep the swept cylinder, the viewer gets hub + rollers (extra pieces with `badge=False`).
- **Assembly manual**: `manual.write_manual(pdf, title, parts, [Step(text, (Move(part_numbers, path), ...))], cam_pos, cam_target)`; text
  in the user's language, new parts show at the start of their path. An impossible move writes nothing; still look at
  every page (what `assembly_order` does not cover is listed in `SKILL.md`).
- Verify in the browser pane (or `render3d.py`), orbit, check each tab meets its window, then send. Demo: `assets/exemplo_montagem_3d.html`.
