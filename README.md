# Module to support the use of the molecular graphics viewer Patinae in Jupyter

[Patinae](https://github.com/zmactep/patinae) is a molecular viewer written in Rust that renders with WebGPU and understands much of the PyMOL command language. It ships its own Jupyter widget. This package, `patinae_jupyter`, is a thin layer on top of that widget for crystallographers. It does not render anything itself.

| Need | Patinae 0.5.5 widget | With `patinae_jupyter` |
|------|----------------------|------------------------|
| Map from an MTZ file | Not read | `view.load_map("model.mtz")` converts with gemmi in the kernel |
| Density carved around a selection | `carve` is not implemented | `view.load_map(..., around="resi 99", carve=2.0)` |
| Contour level in sigma | Level applies to the file's values | Map is normalized, so the level is in sigma |
| Map coefficients for a PDB entry | `fetch, type=2fofc` loads only the model | `view.fetch_map("193l")` |
| PNG in the kernel and in the cell output | `png` becomes a browser download | `view.screenshot()` returns bytes, `view.snapshot()` shows the image |
| Sessions and coordinates in the kernel | `save` becomes a browser download | `view.save_session()`, `view.save_model()`, `view.get_structure()` |
| View matrix as numbers | Message text | `view.get_view()` returns a tuple, `view.set_view()` restores it |
| Picking an atom with the mouse | A click has no effect in the widget | Works. `view.picked()` and `view.last_pick` return the result |
| PyMOL idioms that Patinae lacks | Error | `view.run()` and `%%patinae` translate some and name the rest |

![Carved 2Fo-Fc density around residues 30 to 40 of lysozyme 193L, rotating in a JupyterLab cell](images/rotateDensity.gif)

*Carved 2Fo-Fc density from an MTZ file, in a JupyterLab cell. The two cells shown are all the code that is needed.*

## Status

Version 0.1.1, alpha. Tested with Patinae 0.5.5 and JupyterLab 4.7 in headless Chrome with a software WebGPU adapter, and by hand in JupyterLab on macOS. It has not yet been tested in Safari or Firefox. Patinae itself is alpha software, so the dependency is pinned to `patinae>=0.5.5,<0.6`.

## Requirements

- Python 3.9 or later
- A browser with WebGPU (Chrome or Edge)
- JupyterLab, Jupyter Notebook, or VS Code

## Installation

With venv:

```bash
git clone https://github.com/MooersLab/patinae-jupyter-py.git
cd patinae-jupyter-py
python3 -m venv ~/venvs/patinae
source ~/venvs/patinae/bin/activate
pip install -e ".[test]" jupyterlab ipykernel
python -m ipykernel install --user --name patinae --display-name "Python (patinae)"
```

With conda:

```bash
conda create -n patinae python=3.12
conda activate patinae
pip install -e ".[test]" jupyterlab ipykernel
python -m ipykernel install --user --name patinae --display-name "Python (patinae)"
```

Then start JupyterLab, open `examples/patinae_demo.ipynb`, and choose the kernel `Python (patinae)`.

## Quick start

Show the viewer in a cell of its own first. The rendering happens in the browser, so the other methods wait for the viewer to be on screen.

```python
from patinae_jupyter import PatinaeView

view = PatinaeView(width="900px", height="600px", picking=True)
view
```

```python
view.load_model("model.pdb")
view.load_map("model.mtz", around="resi 99", carve=2.0, contour=1.0)
view.run("""
hide everything
show sticks, byres resi 99 around 5
util.cbag resi 99
bg_color white
orient resi 99
""")
view.snapshot("resi99.png", width=1200, height=900)
```

Redraw the mesh at other contour levels with `view.mesh`:

```python
for level in (0.6, 1.0, 1.5, 2.0, 3.0):
    view.mesh("model_map", level)
```

![The same density at contour levels from 0.6 to 3.0 sigma](images/contourLevels.gif)

Pick a residue with the mouse and use it from Python. The selection is named `sele`:

![A click on Glu35 is reported by view.last_pick, and the picked residue is then colored magenta](images/picking.gif)

In the live viewer, Patinae also marks the picked residue. Those markers are not part of an exported PNG.

The cell magic takes PyMOL command language:

```python
%load_ext patinae_jupyter
```

```
%%patinae
show sticks, resi 30-40
color grey70, elem C
```

## The Python interface

| Call | Purpose |
|------|---------|
| `view.cmd` | Patinae's own `cmd` object. Nothing is translated on this path |
| `view.run(script, strict=False)` | Run command language through the translation layer. Returns the skipped commands |
| `view.load_model(path, name=None)` | Load coordinates |
| `view.load_map(path, name=None, around=, carve=, contour=, labels=, diff=)` | Load an MTZ file or CCP4 map and draw a mesh |
| `view.fetch_map(pdb_id, ...)` | Download map coefficients from PDBe in the kernel and load them |
| `view.mesh(map_name, contour)` | Redraw a mesh at a new level |
| `view.centre_on(selection, zoom=None)` | Centre or zoom the view |
| `view.get_view()`, `view.set_view(v)` | Save and restore the 18 numbers of the view |
| `view.screenshot(path=None, width=None, height=None)` | PNG bytes, optionally written to a file |
| `view.snapshot(...)` | The same PNG as an image in the cell output |
| `view.save_session(path)`, `view.save_model(path, selection)` | Write files where the kernel can see them |
| `view.get_structure(selection)`, `view.get_coords(selection)` | Atoms as a `gemmi.Structure` or a list of positions |
| `view.picked()` | The picked atoms (selection `sele`) as a `gemmi.Structure`, or `None` |
| `view.last_pick` | Details of the newest click: object, chain, residue, and selection expression |
| `view.on_pick(callback)` | Call a function after each click |
| `make_map(source, out, positions=, carve=, ...)` | The map preparation without a viewer |
| `translate(line)`, `unsupported(script)` | The translation layer without a viewer |

## What the translation layer does

| PyMOL | Sent to Patinae |
|-------|-----------------|
| `sel around 5`, `sel expand 5` | `(all within 5 of (sel)) and not (sel)` |
| `util.cbag sel` and the other `util.cba*` | Two `color` commands |
| `util.cnc`, `util.cbc`, `util.ss` | `color atomic`, `color chain`, `color ss` |
| `spectrum b`, `spectrum count` | `color b`, `color index`. The palette is dropped |
| `grey70`, `gray85` | Hexadecimal color |
| `set_color name, [0.5, 0.5, 0.5]` | `set_color name, [128, 128, 128]` |
| `set name=value` | `set name, value` |
| `set bg_rgb, [1, 1, 1]` | `bg_color [1, 1, 1]` |
| `as sticks, sel` | `show_as sticks, sel` |
| `hide (sel)` | `hide everything, (sel)` |
| `dist` | `distance` |
| `fetch code, async=0` | `fetch code` |
| `resi 10:20` | `resi 10-20` |
| `a; b; c` on one line | Three commands |

Everything else passes through unchanged. A command that Patinae lacks or rejects is skipped, and the output lists the line numbers and reasons. The other lines still run.

## Known limits

These come from Patinae 0.5.5 and are candidates for upstream issues.

- Every mesh is drawn in the same blue. `mesh_color` is accepted but has no visible effect, so the positive and negative meshes of a difference map cannot be told apart by color.
- `iterate`, `alter`, and `get_model` are not available in the widget. `view.get_structure()` covers the read-only cases.
- Settings apply to objects, not to selections.
- Several nucleic acid cartoon settings are missing, including `cartoon_ring_mode` and `cartoon_ladder_mode`.
- There is no `ray` command in the widget.
- A carved mesh is closed at the cut surface where density continues beyond the radius. PyMOL leaves it open.

`docs/snippetCompatibility.org` reports how the 257 snippets of [pymolsnips](https://github.com/MooersLab/pymolsnips) fare.

## How it works

`PatinaeView` subclasses Patinae's `Viewer`. Its front end loads the Patinae front end as shipped in the installed wheel and adds two things around it. No Patinae file is copied or edited on disk.

**Files back to the kernel.** Patinae writes a PNG or a saved file by making a blob URL and clicking a hidden download link. The wrapper watches for that sequence while Python is waiting for a file, sends the bytes to the kernel, and cancels the download.

**Picking.** The widget front end of Patinae 0.5.5 creates the viewer without the picking target and never collects finished picks, so a click does nothing. The wrapper appends a few lines to the WebAssembly glue code in memory, so that the viewer is created with picking and the selection overlay switched on. It then collects finished picks on every frame and sends them to Python. This part depends on Patinae internals and may need attention after a Patinae release. If it cannot attach, the viewer still works and a console message says that picking is unavailable.

## Tests

```bash
make test
```

`make help` lists the other targets.

The tests cover the translation layer and the map preparation. The widget itself needs a browser. `examples/patinae_demo.ipynb` exercises it.

To repeat the snippet survey:

```bash
python tools/snippet_survey.py ../pymolsnips/jupyterclippingspymolsnips 193l.pdb results.json
python tools/snippet_report.py results.json docs/snippetCompatibility.org
```

## About the animations

The GIFs were recorded in JupyterLab in headless Chrome. A headless browser cannot capture a WebGPU canvas, so each frame is a screenshot of the notebook with the image from `view.screenshot()` placed in the viewer's rectangle. The pictures of the molecule are Patinae's own output.

## License

MIT. Patinae is licensed under BSD-3-Clause and is installed as a dependency.

## Acknowledgments

Patinae is the work of Pavel Yakovlev. Map handling uses [gemmi](https://gemmi.readthedocs.io).
