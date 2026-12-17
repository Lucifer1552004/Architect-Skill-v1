# Scaled 2D and approved interactive 3D

Use Python 3.8 or newer with its standard library. Run the script through Claude’s code execution when available. From the skill directory:

```bash
python scripts/render_plan.py project.json draft-r1
```

This writes only `plan.svg` and `validation.json`. Save the displayed SVG, its source JSON and the report. Keep the report and its `plan_fingerprint` internally. Show the SVG, ask for approval and wait. Use a fresh output folder for each reviewed revision so older files cannot be mistaken for current output. Fix geometry errors before sharing. Check SVG labels at the intended viewing size.

After the user clearly approves that displayed revision:

```bash
python scripts/render_plan.py project.json approved-r1 --reviewed-draft draft-r1 --approved-plan SAVED_FINGERPRINT
```

Pass the fingerprint saved when the accepted 2D was drawn. Never substitute a newly computed fingerprint for stale approval. The CLI checks the saved draft report, the SVG and the source geometry against each other. The assistant must obtain the user's approval before calling it. A pass writes `viewer.html` and a validation report. Link the real exported files through Claude’s file attachment mechanism. Open the downloaded HTML in a WebGL-enabled browser. A browser or Claude preview may render HTML without enabling JavaScript. It runs offline with bundled Three.js and adapted OrbitControls (MIT, see `assets/THREE-LICENSE.txt`). Drag to orbit, right-drag or use two fingers to pan, and scroll or pinch to zoom. The controls include top view, reset, zoom buttons, floor and room selection, wall modes, furniture and dimension labels.

## Geometry

See `assets/example-plan.json` for syntax only. Use a common unit (`ft` or `m`) and numeric coordinates on all axes. Origin is top left of site in 2D. X increases right and Y down. `north` and `road` use the screen directions N/E/S/W. Omit unknown directions. The plot edge is highlighted when `road` is given. `plot` has `w`, `d`. Each floor has `name`, `height`, `envelope` and `rooms`. The envelope, rooms and furniture have `x`, `y`, `w`, `d` in site coordinates. Each room has a `name` and optional `color` (#RRGGBB). Furniture may have a `name` and `height`. Room rectangles are clear footprints. Account for real wall and circulation space in the envelope.

Each `openings` entry has `edge` (N/E/S/W), `offset` (from left/top along the edge), `width`, `type` (door/window), and optionally `height` and `sill` (door sill is zero). Coordinate paired openings (including height and sill) on both room edges at a shared wall and verify there is a usable path between them. The 3D viewer uses room-boundary wall planes, with openings cut at the stated positions and widths. It renders one floor at a time. It preserves supplied heights and sills. It fits any assumed opening height or sill inside the wall; by default a window is 40% of the room height with a sill at 35%, and a door is 80% of the room height. Furniture without a height is shown schematically. State consequential assumptions briefly during 2D review. Enter verified sizes when given. Cutaway and hidden modes alter visibility only. The SVG uses a uniform drawing scale, with a proportional graphic scale bar on every floor. Resizing it proportionally changes display or print size. To measure, use the scale bar or the declared dimensions.

Validation checks bounds, room overlaps, furniture bounds/collisions and opening dimensions. Manually check wall build-ups, door swings, clearances, usable circulation, exposure, stairs and local requirements. The supplied renderer supports rectangular footprints. For irregular shapes use a shared polygon dataset and matching 2D/3D exporters that preserve the actual outline and approval sequence. Treat exterior elevations, multi-floor assemblies and construction geometry as separate scope.
