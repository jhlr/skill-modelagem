# Joint catalog (encaixes)

The user's rules for laser parts: closed windows, no glue, nothing that flexes. Friction or a wedge holds the part; tape is the
fallback. "Status" says what we really know. Never present an untested joint as working.

**Real results live in the fit log** (`fit_log.csv`, through `fit_log.py`; names in bold below are the joint names it accepts).
Before choosing a fit: `fit_log.py show --material ...`. After the user reports how a real cut or print came out: `fit_log.py add`,
then update the "Status" here. An empty log means nothing was recorded, not that something failed or worked.

## Laser (MDF 2.3-2.4, acrylic 2.8)

`T` = stock thickness, `WIN` = drawn window width (2.4 for 2.3 stock, via `widen_windows`).

| Joint | How | Starting dimensions | Status |
|---|---|---|---|
| **Aba em janela** (tab and window) | tab goes through a rectangular window and ends flush | window short side = `WIN`, tab length = `T`, window >= 4 mm from any edge | cut: snug press fit. The default |
| **Plaquinha em pé** (standing plaque) | two bottom tabs into a separate flat foot | tabs 24 wide, foot 140 x 40 | designed for plaques; cut result not recorded |
| **Aba lateral que desliza** (slide-in gusset) | part drops into a longer base slot, then slides its side tab into a wall window | base slot = tab + 3 mm | passes `joint_audit` and `assembly_order` (`exemplo_projeto.py`); not confirmed on a cut |
| **Aba com cunha** (through tab + wedge) | tab crosses the plate, a tapered wedge through a window in the tab locks it from behind; removable | tab width 13 = wedge 5 + 4 each side; tab length `T + T + 4`; wedge 4.6 to 5.4 taper, 16 long, head 9 x 4; two tabs 24 apart | digital only, never cut (modular robot chassis) |
| **Travessa** (bridge) | spacer between two plates one pitch apart, flush tabs on both ends, the base holds the plates | length = pitch - `T` | digital only |
| **Peça travada pelas vizinhas** (captured plate) | a plate has tabs into all the parts around it, instead of a ledge | as tab and window | design rule; check the assembly order |
| **Facetas** (curved wall) | many small flat pieces, each with its own tab into a base slot | one tab per facet | the user's replacement for bending; cut result not recorded |
| **Pivô** (axle through round holes) | round axle through aligned holes, loose washers/spacers, stopper at each end | hole = axle + 0.2 to 0.4 | general practice, untested here |
| **Camadas empilhadas** (stacked layers) | thick part from layers aligned by through pins in windows | pin length = n x `T` | general practice, untested here |
| **Abraçadeira** (zip tie) | tie through two holes around a part (motor, servo, cable) | 4 mm holes, >= 9 mm from other cuts | usual for servos; check the tie head clears neighbours |
| **Parafuso e porca** (screw and nut) | through holes, optionally standoffs | M3 clearance hole 3.2 | general practice, untested here |

### Do not use
- **Kerf bending, living hinge, slit patterns**: cut once, failed. Never again.
- **Open finger joints**, open **cross-lap / half-lap** slots, **T-slot captive nuts**: all need an open notch; only if the user asks.
- **Snap fits** in MDF or acrylic: they break. **Glue** as the design's retention.

### Declare the joint once
New designs use `joinery`: `Plate` (bare body + 3D frame) and `Joint(guest, host, at, width)`; `cut_joints` draws both sides
and applies the fit, `joint_problems` checks the final outlines. Then run `collide.Collider` on `solids(...)`: a tab through
solid material shows up only there. `caixa.py` is the worked case (box; digital only, never cut). Then prove the assembly order (`assembly_order`; `caixa.steps` is the worked case).

### Checking a laser joint
1. `widen_windows(poly, T, WIN)` once, for every part; oblique slots and round holes get `+ (WIN - T)` by hand, and guards that
   measure bridges between windows must allow the 0.1 mm loss.
2. `joint_audit.audit(...)` for a flat base with standing parts: each tab against its window, empty windows, interference.
   Other layouts: check tab by tab on the drawing and run `collide.Collider` on the 3D parts.
3. Look at the sheet PNG and the 3D viewer.
4. Fit too loose or tight: change in 0.05 mm steps after a real cut; the coupon only when the user asks. Log both results.

## 3D printing (FDM, PLA/PETG/TPU)

Nothing here has been printed by us. Values are common starting points: print a small test of the joint first.

| Joint | How | Starting point |
|---|---|---|
| **Folga deslizante** (clearance fit) | parts that move | 0.2 to 0.3 mm per side |
| **Pressão** (press fit) | parts that stay | 0.0 to 0.1 mm per side |
| **Eixo D / eixo chato** (D bore) | hub on a flat shaft (TT yellow motor) | measure the real shaft; +0.1 to 0.2 |
| **Parafuso auto-atarraxante** | screw cuts its thread in plastic | pilot about 0.8 x screw diameter |
| **Inserto a quente** (heat-set insert) | brass insert melted into a boss | hole from the insert's datasheet |
| **Porca cativa** (nut pocket) | hex pocket holds the nut | flat-to-flat + 0.2 |
| **Pino metálico** | steel pin as roller or hinge axle | buy the pin; printed thin pins tend to break |
| **Clique** (snap fit) | flexing hook | PETG over PLA; print the hook lying flat |
| **Rabo de andorinha** (dovetail) | sliding lock | 0.2 per side, slide direction along the layers |

## Printed part in a laser window
The printed tab follows the tab rule (length = sheet `T`), with its thickness set from a test print, since a printed 2.4 is not
a cut 2.4. Printing is also the way to get what the laser cannot: wedges with a sharp ramp, round bosses, 3D hubs.
