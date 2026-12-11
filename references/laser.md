# Laser cutting (DXF)

## Fixed facts (laser)
1. **Sheet 280 x 200 mm** (stock 20x28 cm), 5 mm margin, several parts per sheet. A nearly empty sheet is fine, say so. Older generators hardcoding 300 must be rerun.
2. **MDF**: new projects T = 2.4 mm in one constant, never ask the thickness. Stock measured 2.3 (2026-11-19): parts keep T = 2.3 and windows are drawn 2.4 with `laserlib.widen_windows(poly, T)` in ONE place. **Acrylic T = 2.8** (measured); never mix the two; if unknown, a 2.0-3.2 coupon first (`make_coupon(path, center=2.6, step=0.1)`). Acrylic: slightly loose fit (it cracks at window corners), engrave the outer face.
3. **Fit**: window = thickness, `fit = 0`, NO kerf compensation (the laser opens 0.1-0.2: snug). Too loose: +0.05 steps, never guess.
4. **NEVER add the fit coupon / "cartão de medidas" unless the user asks in that message** (caps rule); then an opt-in flag (`make_coupon`), say which sheet carries it. Never say "cut the coupon first".
5. **Joints: closed windows, no glue** (catalog and banned joints: `joints.md`). Tabs through rectangular windows >= 4 mm from any edge, tab length = T (flush). Prove the assembly order with `assembly_order.order_problems` (no part needing two conflicting moves). Friction only, tape as fallback.
6. **No kerf-bending, living hinges, slit patterns** (one was cut, "nunca mais"). Curves = many small flat pieces, each with its own tab.

## DXF and art
1. `ezdxf` R2010, mm. Layers `CUT` (ACI 1 red) and `ENGRAVE` (ACI 5 blue). **ENGRAVE = filled areas only** (closed LWPOLYLINE + solid HATCH). Any open line, hairline, dash or unfilled outline is cut as CUT, whatever its color (no green/SCORE layer ever). Lines become 0.4 mm filled strokes, dashes short strokes, circles buffered rings, never CIRCLE on ENGRAVE; never the same path on both layers. Previews must show filled blue. **Every entity carries its color explicitly** (`laserlib.CUT_COLOR` = 1, `ENGRAVE_COLOR` = 5, set on each LWPOLYLINE and HATCH, not only on the layer): AutoLaser and RDWorks-style software map cut/engrave by ENTITY color, so BYLAYER entities all landed as cut (2026-12-03).
2. **Art safe area** = part's OUTER outline buffered -1.5 mm (assert it). Art may run over interior holes and windows, ignore them (the user likes it).
3. **Text = outlines** (`text_poly`), never TEXT entities. Avenir Next (`/System/Library/Fonts/Avenir Next.ttc`: Heavy 8, Bold 0, Medium 5, Regular 7), cap height >= 2.3 mm, shrink long strings. Rounded rects as LWPOLYLINE with bulges (`tan(pi/8)`), plain circles as CIRCLE (CUT only). Inverted look = panel minus text.
4. Engraved MDF is dark brown, low contrast on paint: paint first, engrave after. Seal handled parts.
5. **The user ALWAYS wants drawings**, on every part with a visible face (spacers too), even unasked. **Ask the theme first** with `AskUserQuestion` (multiSelect, e.g. monsters, animals, space, pirates) unless just stated or already set for the project. Say the concept in one line. Keep the art in the project's one generator.
6. **Never draw on a bottom/table-facing face.** `FOLHA n/N` and part IDs still go on every sheet.
7. **Raster engraving = the default for filled art and text** (plaques, keychains, medals). Deliver a 1-bit PNG at 254 dpi (black = burn) via `laserlib.raster(art, outline, path)` (cropped to the outline bbox so it registers with the CUT outline, rotate like the DXF) + CUT-only DXF; raster first, cut last. K40Whisperer: `laserlib.write_k40_svg(path, art, [outlines])`. The vector ENGRAVE hatch DXF is the fallback: never ship both as engrave (double burn), say which one to use.
   **AutoLaser (Windows laser software, Topwisdom): use the vector fallback.** The K40 SVG failed to import there ("erro não especificado") while the DXF (R2010) opened fine. Build with `nest_and_write(..., raster_art=False)` (with `raster_art=True` the DXF is CUT only and the art is lost). Its manual (section 1.5.1 "Layer parameter"): layers are per COLOR; double-click a color in the layer list, Processing Mode: red = "Cut", blue = "Engraving"; the list order is the processing order (engraving first, cut last). Test file first: a 50 mm square. Copy to a FAT32 pendrive, then `dot_clean -m <folder>` (removes the macOS `._*` files) and `diskutil eject`.
   `laserlib` writes a hidden `FOLHA_20x30_REF` layer in every DXF: remove it (`ezdxf`: delete its entities, `doc.layers.remove`) when the target software lists hidden layers.

## Process
1. After the brief (`intake.md`): one generator per project, one function per sheet, constants on top (the brief's measurements, with their tag). Order: outlines, `widen_windows`, joint audit, 3D collision test, assembly order, sheets, viewer. A failed check writes nothing.
2. **Render every sheet to PNG** (`render_dxf`; `nest_and_write` already does), `Read` them, fix overlaps/out-of-bounds, send with `SendUserFile` (the user can't open DXFs from chat).
3. **ALWAYS LOOK at every new/changed part**: plot it big with the nominal outline dashed and zoom insets on tabs/windows/corners, check each tab matches its window in position/size/side and is attached to the body, and open the 3D viewer for new joints. Guards in the generator: every part ONE valid `Polygon` (tabs overlap the body ~0.5 mm before union), windows >= 4 mm from edges, inside the margin, gap between parts. Report what you looked at, not only what you computed.
4. **ALWAYS audit the joints, unasked, after any geometry change**: `joint_audit` and/or `collide`. Base-window asserts alone once missed two collisions. Make sure a check can fail (move a part 1 mm and see it complain) before trusting it.
5. **Sheets get mixed up**: engraved `FOLHA n/N` + caption on each, same number in the file name, one line per sheet in the delivery, state the stock size. Before regenerating anything already cut: freeze scale/dimensions, ask which sheets were cut, build a "refazer" sheet with only missing/clipped parts.
6. Leftover stock: ask for the free rectangles (x0, y0, x1, y1 in mm from the sheet's bottom-left corner, non-overlapping) or a
   photo, then `nest_and_write(..., free=[...])`: one DXF using only them, no FOLHA label. Check the preview (and the photo,
   if any) before delivering; the origin in the laser software must be the same corner.
7. Deliver to `~/Desktop/Modelagem/<Project> DXF/` (numbered files, previews, generator). Before cutting, list: measured thickness, cut order (fit-critical sheet first), assembly order.
8. Report what was verified (previews only, no real cut) and what is assumed (thickness, kerf). Never claim a fit before a real cut.
9. When the user says how a real piece came out, record it (`fit_log.py add`) in their words, only the fields they gave; ask for
   a missing one, never fill it in. No project names, people or paths in the note: this folder may be published.

## Design defaults
Chips/plates: r 2.5-4 corners, inset 0.4 mm border at 2.5 mm, tracked Heavy caps header, Bold content. Box walls: at most 3 art pieces, 12 mm clear of joint windows. Openings as rounded rects; tie holes 4 mm at least 9 mm from other cuts; web between holes at least 10 mm. 2.4 mm MDF flexes over 250 mm: add ribs/tabs.
