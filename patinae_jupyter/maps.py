"""Prepare electron density maps for Patinae with gemmi.

Patinae 0.5 reads CCP4 maps but not MTZ files, and its isomesh command does not
carve. The function here reads either kind of file, scales the map to sigma units,
cuts the density to a radius around chosen atoms, and writes a small CCP4 map.
"""
from __future__ import annotations

import os
import tempfile

# Column pairs to try, in order, when the caller does not name the labels.
MAP_LABELS = [("2FOFCWT", "PH2FOFCWT"), ("FWT", "PHWT"), ("2FOFCWT_no_fill", "PH2FOFCWT_no_fill"),
              ("F-model", "PHIF-model")]
DIFF_LABELS = [("FOFCWT", "PHFOFCWT"), ("DELFWT", "PHDELWT"), ("mFo-DFc", "PHImFo-DFc")]


def pick_labels(mtz, diff=False):
    """Return the first amplitude and phase column pair that the MTZ file contains."""
    present = {c.label for c in mtz.columns}
    for f, phi in (DIFF_LABELS if diff else MAP_LABELS):
        if f in present and phi in present:
            return f, phi
    kind = "difference map" if diff else "map"
    raise ValueError(f"No known {kind} coefficients found. Pass labels='F,PHI'. "
                     f"The columns are: {', '.join(sorted(present))}")


def read_grid(source, labels=None, diff=False, sample_rate=3.0):
    """Read an MTZ file or a CCP4/MRC map and return a gemmi grid that covers the unit cell."""
    import gemmi

    ext = os.path.splitext(str(source))[1].lower()
    if ext == ".mtz":
        mtz = gemmi.read_mtz_file(str(source))
        if labels is None:
            f, phi = pick_labels(mtz, diff)
        else:
            f, phi = [s.strip() for s in (labels.split(",") if isinstance(labels, str) else labels)]
        return mtz.transform_f_phi_to_map(f, phi, sample_rate=sample_rate)
    if ext in (".ccp4", ".map", ".mrc"):
        ccp4 = gemmi.read_ccp4_map(str(source))
        ccp4.setup(float("nan"))
        return ccp4.grid
    raise ValueError(f"Unknown map file type '{ext}'. Use .mtz, .ccp4, .map, or .mrc.")


def make_map(source, out=None, *, positions=None, model=None, selection=None, carve=None,
             margin=3.0, labels=None, diff=False, sigma=True, sample_rate=3.0):
    """Write a CCP4 map that Patinae can load, and return its path.

    source      MTZ file with map coefficients, or a CCP4/MRC map.
    out         Output path. A temporary file is used when it is None.
    positions   Atom positions [(x, y, z), ...] in Angstroms that define the region.
    model, selection
                Alternative to positions: a coordinate file and a gemmi selection
                such as '/1/A/30-40'. PatinaeView.load_map supplies positions from a
                PyMOL-style selection, so most users never pass these.
    carve       Radius in Angstroms. Density farther than this from every position
                is set to zero. None keeps all density inside the box.
    margin      Padding in Angstroms around the positions for the map box.
    labels      'F,PHI' column labels for an MTZ file. Guessed when None.
    diff        Guess difference map labels instead of 2Fo-Fc labels.
    sigma       Scale the map to mean 0 and r.m.s. 1 over the unit cell, so that
                contour levels are in sigma units.
    """
    import gemmi
    import numpy as np

    grid = read_grid(source, labels=labels, diff=diff, sample_rate=sample_rate)
    if sigma:
        grid.normalize()

    if positions is None and model is not None:
        st = gemmi.read_structure(str(model))
        sel = gemmi.Selection(selection or "*")
        positions = [(a.pos.x, a.pos.y, a.pos.z)
                     for ch in sel.chains(st[0]) for res in sel.residues(ch) for a in sel.atoms(res)]
    if positions is not None:
        positions = [gemmi.Position(*p) for p in positions]
        if not positions:
            raise ValueError("The selection for the map region contains no atoms.")

    if carve is not None:
        if positions is None:
            raise ValueError("carve needs a region: pass positions, or model and selection.")
        mask = gemmi.Int8Grid(grid.nu, grid.nv, grid.nw)
        mask.set_unit_cell(grid.unit_cell)
        mask.spacegroup = grid.spacegroup
        for pos in positions:
            mask.set_points_around(pos, radius=float(carve), value=1)
        mask.symmetrize_max()
        np.array(grid, copy=False)[np.array(mask, copy=False) == 0] = 0.0

    ccp4 = gemmi.Ccp4Map()
    ccp4.grid = grid
    ccp4.update_ccp4_header()
    if positions is not None:
        box = gemmi.PositionBox()
        for pos in positions:
            box.extend(pos)
        box.add_margin(float(margin))
        fbox = gemmi.FractionalBox()
        lo, hi = box.minimum, box.maximum
        for x in (lo.x, hi.x):
            for y in (lo.y, hi.y):
                for z in (lo.z, hi.z):
                    fbox.extend(grid.unit_cell.fractionalize(gemmi.Position(x, y, z)))
        ccp4.set_extent(fbox)

    if out is None:
        fd, out = tempfile.mkstemp(prefix="patinae_map_", suffix=".ccp4")
        os.close(fd)
    ccp4.write_ccp4_map(str(out))
    return str(out)
