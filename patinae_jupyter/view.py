"""PatinaeView: the Patinae Jupyter widget with crystallography helpers."""
from __future__ import annotations

import itertools
import json
import os
import pathlib
import re
import tempfile
import threading
import time
import uuid
import warnings
import weakref

import patinae.widget._viewer as _upstream
from patinae.widget import Viewer

from . import compat
from .maps import make_map

_HERE = pathlib.Path(__file__).parent
_UPSTREAM_JS = (pathlib.Path(_upstream.__file__).parent / "_frontend.js").read_text()
_ESM = (_HERE / "_wrapper.js").read_text().replace("__UPSTREAM_SRC__", json.dumps(_UPSTREAM_JS))
_COUNTER = itertools.count(1)


class PatinaeView(Viewer):
    """Interactive Patinae viewer for a notebook cell.

    view = PatinaeView(width="900px", height="600px", picking=True)
    view                                   # display it in a cell of its own first
    view.load_model("model.pdb")
    view.load_map("model.mtz", around="resi 99", carve=2.0)
    view.cmd.show("sticks", "resi 99")     # Patinae's own cmd object
    view.run("util.cbag resi 99")          # PyMOL command language, translated
    view.snapshot()                        # PNG in the cell output

    The viewer must be on screen before any other method is called, because the
    rendering happens in the browser.
    """

    _esm = _ESM
    _last = None  # weak reference to the newest view, for the %%patinae magic

    def __init__(self, width="100%", height="500px", picking=False, strict=False, **kwargs):
        super().__init__(width=width, height=height, picking=picking, **kwargs)
        self.strict = strict            # True: run() raises on an unsupported command
        self.last_pick = None           # dict from the newest click, or None for empty space
        self._pick_callbacks = []
        self._captures = {}
        self._capture_lock = threading.Lock()
        self._tmpdir = None
        self.on_msg(self._on_capture_msg)
        PatinaeView._last = weakref.ref(self)

    # ------------------------------------------------------------------ commands

    @property
    def cmd(self):
        """Patinae's cmd object for this viewer. Nothing is translated on this path."""
        return self.get_cmd()

    def run(self, script, strict=None, report="warn"):
        """Run PyMOL command language, one command per line, through the translation layer.

        Commands that Patinae lacks or rejects are skipped, and one warning names them.
        With strict=True the first such command raises instead. report is "warn",
        "print" (a plain list without the warning banner), or "none".
        Returns the skipped commands as a list of (line number, command, reason).
        """
        strict = self.strict if strict is None else strict
        known = self._known_commands()
        skipped = []
        for n, line in compat.join_continuations(script):
            for new in compat.translate(line):
                name = compat.command_name(new)
                if name not in known:
                    if strict:
                        raise NotImplementedError(f"Patinae has no '{name}' command (line {n}: {line.strip()})")
                    skipped.append((n, name, "no such command"))
                    continue
                try:
                    self.cmd.do(new)
                except Exception as exc:
                    if strict:
                        raise
                    label = " ".join(re.split(r"[\s,]+", new.strip())[:2]) if name == "set" else name
                    skipped.append((n, label, str(exc)[:120]))
        if skipped and report == "warn":
            listing = "; ".join(f"line {n}: {label} ({why})" for n, label, why in skipped)
            warnings.warn(f"Patinae skipped {len(skipped)} command(s). {listing}", stacklevel=2)
        elif skipped and report == "print":
            print(f"Patinae skipped {len(skipped)} of the commands:")
            for n, label, why in skipped:
                print(f"  line {n}: {label} ({why})")
        return skipped

    def _known_commands(self):
        if not hasattr(self, "_known"):
            try:
                self._known = compat.known_commands(self.cmd) or compat.KNOWN_COMMANDS
            except Exception:
                self._known = compat.KNOWN_COMMANDS
        return self._known

    # ------------------------------------------------------------------ loading

    def load_model(self, path, name=None):
        """Load a coordinate file (PDB, mmCIF, and the other formats that Patinae reads)."""
        path = os.fspath(path)
        name = name or re.sub(r"\W", "_", pathlib.Path(path).stem.split(".")[0])
        self.cmd.load(path, name)
        return name

    def load_map(self, path, name=None, *, around=None, carve=None, margin=3.0, contour=1.0,
                 labels=None, diff=False, mesh=True, color=None, sigma=True, sample_rate=3.0):
        """Load an MTZ file or a CCP4 map and draw a mesh.

        around   PyMOL-style selection that defines the region, for example "resi 99".
                 The whole model is used when it is None and a model is loaded.
        carve    Radius in Angstroms. Density farther from the selected atoms is removed.
        contour  Mesh level in sigma. A difference map (diff=True) gets meshes at
                 plus and minus this level. They are meant to be green and red,
                 but Patinae 0.5.5 draws all meshes in one color (see mesh()).
        labels   "F,PHI" column labels of an MTZ file. Guessed when None.
        mesh     False loads the map without drawing a mesh.
        Returns the name of the map object.
        """
        path = os.fspath(path)
        name = name or re.sub(r"\W", "_", pathlib.Path(path).stem) + ("_diff" if diff else "_map")
        positions = None
        if around is not None or carve is not None or self.cmd.get_names():
            positions = self.get_coords(around or "all")
            if not positions:
                if around is not None or carve is not None:
                    raise ValueError(f"The selection '{around or 'all'}' contains no atoms.")
                positions = None
        out = os.path.join(self._scratch(), f"{name}_{next(_COUNTER)}.ccp4")
        make_map(path, out, positions=positions, carve=carve, margin=margin, labels=labels,
                 diff=diff, sigma=sigma, sample_rate=sample_rate)
        self.cmd.load(out, name)
        if mesh:
            if diff:
                self.mesh(name, contour, f"{name}_pos", color or "green")
                self.mesh(name, -abs(contour), f"{name}_neg", "red")
            else:
                self.mesh(name, contour, f"{name}_mesh", color or "blue")
        return name

    def fetch_map(self, pdb_id, name=None, **kwargs):
        """Download the map coefficients of a PDB entry from PDBe and load them.

        Patinae's own "fetch code, type=2fofc" loads only the model. This method
        fetches the MTZ file in the kernel, so the kernel needs a network connection.
        The keyword arguments are those of load_map (around, carve, contour, diff).
        """
        import urllib.request

        pdb_id = pdb_id.lower()
        path = os.path.join(self._scratch(), f"{pdb_id}_map.mtz")
        if not os.path.exists(path):
            url = f"https://www.ebi.ac.uk/pdbe/entry-files/download/{pdb_id}_map.mtz"
            urllib.request.urlretrieve(url, path)
        default = f"{pdb_id}_fofc" if kwargs.get("diff") else f"{pdb_id}_2fofc"
        return self.load_map(path, name or default, **kwargs)

    def mesh(self, map_name, contour=1.0, name=None, color=None):
        """Draw (or redraw at a new level) a mesh of a loaded map.

        Patinae 0.5.5 draws every mesh in the same blue and ignores mesh_color. The
        color is sent anyway, so that it takes effect once Patinae supports it.
        """
        name = name or f"{map_name}_mesh"
        if name in self.cmd.get_names():
            self.cmd.do(f"delete {name}")
        self.cmd.do(f"isomesh {name}, {map_name}, {contour}")
        if color:
            self.cmd.do(f"set mesh_color, {color}, {name}")
        return name

    # ------------------------------------------------------------------ view

    def centre_on(self, selection, zoom=None):
        """Centre the view on a selection. zoom is a buffer in Angstroms around it."""
        if zoom is None:
            self.cmd.do(f"center {compat.rewrite_around(selection)}")
        else:
            self.cmd.do(f"zoom {compat.rewrite_around(selection)}, {zoom}")

    center_on = centre_on

    def get_view(self):
        """Return the 18 numbers of the view matrix, as PyMOL's cmd.get_view does."""
        text = " ".join(m["text"] for m in self.cmd.do("get_view").get("messages", []))
        nums = re.findall(r"-?\d+\.\d+(?:[eE][-+]?\d+)?", text.split("set_view", 1)[-1])
        if len(nums) < 18:
            raise RuntimeError("Could not read the view from Patinae: " + text[:200])
        return tuple(float(x) for x in nums[:18])

    def set_view(self, view):
        """Restore a view from get_view()."""
        view = tuple(view)
        if len(view) != 18:
            raise ValueError("A view has 18 numbers.")
        self.cmd.do("set_view (" + ", ".join(f"{v:.6f}" for v in view) + ")")

    # ------------------------------------------------------------------ files back to the kernel

    def screenshot(self, path=None, width=None, height=None):
        """Render a PNG and return its bytes. Also write it to path when one is given.

        width and height are in pixels. The size of the viewer is used when both are None.
        """
        cmd = "png patinae_jupyter.png"
        if width:
            cmd += f", {int(width)}" + (f", {int(height)}" if height else "")
        data = self._capture(cmd)
        if path is not None:
            pathlib.Path(path).expanduser().write_bytes(data)
        return data

    def snapshot(self, path=None, width=None, height=None):
        """Render a PNG and return it as an image that the notebook shows and stores."""
        from IPython.display import Image

        return Image(data=self.screenshot(path, width, height), format="png")

    def save_session(self, path):
        """Write a Patinae session (.prs) to a path that the kernel can see."""
        path = pathlib.Path(path).expanduser()
        if path.suffix.lower() != ".prs":
            raise ValueError("Patinae sessions use the .prs extension.")
        path.write_bytes(self._capture("save patinae_jupyter.prs"))
        return str(path)

    def save_model(self, path, selection="all"):
        """Write the selected atoms to a coordinate file that the kernel can see.

        The extension chooses the format (.pdb, .cif, .sdf, .mol2).
        """
        path = pathlib.Path(path).expanduser()
        path.write_bytes(self._capture(f"save patinae_jupyter{path.suffix}, {compat.rewrite_around(selection)}"))
        return str(path)

    def get_structure(self, selection="all"):
        """Return the selected atoms as a gemmi.Structure."""
        import gemmi

        text = self._capture(f"save patinae_jupyter.pdb, {compat.rewrite_around(selection)}").decode()
        return gemmi.read_pdb_string(text)

    def get_coords(self, selection="all"):
        """Return [(x, y, z), ...] for the selected atoms. An unknown selection gives []."""
        try:
            if self.cmd.count_atoms(compat.rewrite_around(selection)) == 0:
                return []
        except Exception:
            return []
        st = self.get_structure(selection)
        return [(a.pos.x, a.pos.y, a.pos.z) for ch in st[0] for res in ch for a in res] if len(st) else []

    def picked(self, name="sele"):
        """Return the atoms picked with the mouse as a gemmi.Structure, or None.

        The viewer must have been made with picking=True. A click selects a whole
        residue by default (Patinae's mouse_selection_mode), and the selection is
        named "sele". view.last_pick holds the details of the newest click.
        """
        try:
            if self.cmd.count_atoms(name) == 0:
                return None
        except Exception:
            return None
        return self.get_structure(name)

    def on_pick(self, callback):
        """Call callback(pick) after each click. pick is a dict, or None for empty space."""
        self._pick_callbacks.append(callback)
        return callback

    # ------------------------------------------------------------------ internals

    def _scratch(self):
        if self._tmpdir is None:
            self._tmpdir = tempfile.TemporaryDirectory(prefix="patinae_jupyter_")
        return self._tmpdir.name

    def _on_capture_msg(self, widget, content, buffers):
        if not isinstance(content, dict) or content.get("pj") != 1:
            return
        if content.get("event") == "pick":
            self.last_pick = content.get("pick")
            for callback in list(self._pick_callbacks):
                try:
                    callback(self.last_pick)
                except Exception as exc:
                    warnings.warn(f"A pick callback failed: {exc}")
            return
        with self._capture_lock:
            slot = self._captures.get(content.get("id"))
        if slot is None:
            return
        if content.get("armed"):
            slot["armed"].set()
        elif buffers:
            slot["data"] = bytes(buffers[0])
            slot["done"].set()

    def _wait(self, event, timeout, what):
        from jupyter_ui_poll import ui_events

        deadline = time.monotonic() + timeout
        with ui_events() as poll:
            while not event.is_set():
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"{what}. Is the viewer displayed in a cell?")
                poll(10)
                event.wait(0.01)

    def _capture(self, command, timeout=120.0):
        """Run a command that makes Patinae write a file, and return the file's bytes."""
        self.cmd.get_names()  # waits until the browser side is ready
        cid = uuid.uuid4().hex
        slot = {"armed": threading.Event(), "done": threading.Event(), "data": None}
        with self._capture_lock:
            self._captures[cid] = slot
        try:
            self.send({"pj": 1, "method": "arm", "id": cid, "timeout_ms": int(timeout * 1000)})
            self._wait(slot["armed"], 10.0, "The viewer did not answer")
            self.cmd.do(command)
            self._wait(slot["done"], timeout, f"Patinae produced no file for '{command}'")
            return slot["data"]
        finally:
            self.send({"pj": 1, "method": "disarm", "id": cid})
            with self._capture_lock:
                self._captures.pop(cid, None)
