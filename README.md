# SKÅDIS Pegs (Blender 5.3)

Place printable IKEA SKÅDIS hook tabs on a selected mesh face, aligned to the real board grid.

## Requirements

- Blender **5.3+**
- Metric scene units recommended (mesh coordinates are real millimeters converted to meters)

## Install

1. Zip this folder so the zip root contains `blender_manifest.toml` and `__init__.py`.
2. In Blender: **Edit → Preferences → Extensions → Install from Disk…**
3. Select the zip and enable **SKÅDIS Pegs**.

For local development you can also install the folder via **Install from Disk** without zipping (Blender 5.x), or symlink the repo into your extensions path.

## Usage

1. Model your accessory with a flat mount face.
2. Select the object, enter **Edit Mode**, select **exactly one face**.
3. Open the sidebar (**N**) → **SKÅDIS** tab.
4. Tweak grid / hook settings if needed.
5. Click **Place Pegs on Selected Face**.
6. Optionally click **Boolean Union into Object** to merge pegs into the host mesh for export.
7. Use **Clear Pegs** to remove generated peg objects.

## SKÅDIS defaults

| Parameter | Default |
|-----------|---------|
| Pitch | 40 mm |
| Stagger | 20 mm (second lattice) |
| Slot (reference) | 5 × 15 mm |
| Board thickness | 5 mm |
| Stem width | 4.5 mm |
| Stem height | 12 mm |
| Anti-rotation offset | 40 mm |

## Swapping / improving the hanging mechanism

Peg geometry is not baked forever — it comes from a **peg system** module.

1. Copy `peg_systems/skadis.py` (or subclass `PegSystem` in `peg_systems/base.py`).
2. Give it a new `id` / `label`, implement `grid_points_mm` and `build_peg_mesh_data`.
3. Register it in `peg_systems/__init__.py` via `registry.register(...)`.
4. Choose it from the **Peg System** dropdown in the sidebar.

## Project layout

```text
blender_skadis_peg_plugin/
  blender_manifest.toml
  __init__.py
  props.py
  ui.py
  operators/
  peg_systems/
  geom/
  README.md
```

## License

GPL-3.0-or-later
