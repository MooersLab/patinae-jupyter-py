"""The %%patinae cell magic.

    %load_ext patinae_jupyter

    %%patinae
    hide everything
    show sticks, resi 30-40
    util.cbag resi 30-40

The cell body is PyMOL command language. It goes to the newest PatinaeView, or to
the view named on the magic line (%%patinae view2).
"""
from .view import PatinaeView


def _target(ipython, line):
    name = line.strip()
    if name:
        view = ipython.user_ns.get(name)
        if not isinstance(view, PatinaeView):
            raise NameError(f"'{name}' is not a PatinaeView.")
        return view
    view = PatinaeView._last() if PatinaeView._last is not None else None
    if view is None:
        raise RuntimeError("Create a PatinaeView first.")
    return view


def register(ipython):
    def patinae(line, cell=None):
        view = _target(ipython, line if cell is not None else "")
        view.run(cell if cell is not None else line, report="print")

    ipython.register_magic_function(patinae, magic_kind="line_cell", magic_name="patinae")
