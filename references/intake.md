# New object: idea and measurements

## Start here: the idea and the measurements (new object, before any geometry)
Design nothing until the idea and the sizes are known. Small change to an existing project: skip this and ask only what the change needs.
Ask with `AskUserQuestion` (multiSelect), at most 4 questions per round, concrete options plus free text. Never re-ask what the
user already said, what the project files show, or the fixed facts in `laser.md` (sheet, MDF thickness).

1. **Idea.** What is it and what problem does it solve? Who handles it, where does it stay (table, wall, robot, outdoors)?
   What must it do, what would be nice? Opens, moves or comes apart? Style and art theme? Laser, print or both? Deadline,
   and how many units?
2. **Concepts.** Offer 2-3 really different ones (say one bold, one simplest to make), each in one line with a rough sketch
   (PNG or `AskUserQuestion` preview) and its trade-off: sheets or print time, hardware to buy, assembly difficulty. Bring one
   idea the user did not ask for. Let them pick or mix.
3. **Measurements**, only the ones the chosen concept uses. Say what to measure, from where to where, and with what
   (calipers below 100 mm, tape above); ask for a photo with a ruler when the shape is not obvious.

   | Object | Ask for |
   |---|---|
   | Box, holder, furniture | what goes inside (largest item L x W x H), room for hands and cables, available space outside, load |
   | Electronics mount | exact board or module, hole spacing and diameter, connector sides, height of the tallest part, wires, battery |
   | Robot or moving part | motor/servo model, shaft shape and size, wheel diameter and width, ground clearance, range of motion, size limit of the rules |
   | Plaque, keychain, sign | final size, exact text, logo file, hanging or standing |
   | Part that fits something existing | mating dimensions, hole distances centre to centre, what must not be touched or covered |
   | Leftover stock | free rectangles on the sheet (photo with a ruler) |

   A datasheet or listing value may stand in, marked **MEDIR** until the user measures it. Never invent a dimension.
4. **Brief.** Write back one short paragraph (idea and chosen concept) and a table of measurements, each tagged measured,
   datasheet or assumed. Get a yes, then generate. Keep the brief in the project folder and update it when something changes.
5. **Iterate**: first a 3D viewer or preview of the whole object, adjust, only then the final sheets or STL.
