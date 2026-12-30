"""Crystallography helpers for the Patinae molecular viewer in Jupyter.

Quick start in a notebook::

    from patinae_jupyter import PatinaeView

    view = PatinaeView()
    view                      # shows the viewer; run this in a cell of its own
    view.load_model("model.pdb")
    view.load_map("model.mtz", around="resi 99", carve=2.0)
    view.snapshot()           # PNG in the cell output and in the kernel

Patinae (https://github.com/zmactep/patinae) does the rendering. This package adds
map preparation with gemmi, the return of images and files to the kernel, and a
small translation layer for PyMOL commands that Patinae does not have yet.
"""
from ._version import __version__
from .compat import check_script, translate, unsupported
from .maps import make_map

__all__ = ["PatinaeView", "make_map", "translate", "check_script", "unsupported",
           "load_ipython_extension", "__version__"]


def __getattr__(name):
    # PatinaeView needs patinae[widget]. Import it on first use so that the map
    # and compatibility helpers work in a plain Python session.
    if name == "PatinaeView":
        from .view import PatinaeView

        return PatinaeView
    raise AttributeError(name)


def load_ipython_extension(ipython):
    """Register the %%patinae cell magic (``%load_ext patinae_jupyter``)."""
    from .magics import register

    register(ipython)
