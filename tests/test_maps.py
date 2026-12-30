import gemmi
import numpy as np
import pytest

from patinae_jupyter.maps import make_map, pick_labels


@pytest.fixture
def ccp4_file(tmp_path):
    grid = gemmi.FloatGrid(np.random.default_rng(0).normal(5.0, 2.0, (40, 40, 40)).astype(np.float32))
    grid.set_unit_cell(gemmi.UnitCell(40, 40, 40, 90, 90, 90))
    grid.spacegroup = gemmi.SpaceGroup("P 1")
    ccp4 = gemmi.Ccp4Map()
    ccp4.grid = grid
    ccp4.update_ccp4_header()
    path = tmp_path / "in.ccp4"
    ccp4.write_ccp4_map(str(path))
    return path


def read(path):
    m = gemmi.read_ccp4_map(str(path))
    return m, np.array(m.grid, copy=False)


def test_sigma_scaling_of_whole_map(ccp4_file, tmp_path):
    out = make_map(ccp4_file, tmp_path / "out.ccp4")
    _, arr = read(out)
    assert arr.shape == (40, 40, 40)
    assert abs(arr.mean()) < 1e-3 and abs(arr.std() - 1.0) < 1e-3


def test_box_follows_positions(ccp4_file, tmp_path):
    out = make_map(ccp4_file, tmp_path / "out.ccp4", positions=[(20, 20, 20)], margin=3.0)
    _, arr = read(out)
    assert all(6 <= n <= 9 for n in arr.shape)       # 2 x 3 A margin on a 1 A grid


def test_carve_zeroes_density_beyond_radius(ccp4_file, tmp_path):
    out = make_map(ccp4_file, tmp_path / "out.ccp4", positions=[(20, 20, 20)], carve=2.0, margin=5.0)
    m, arr = read(out)
    kept = np.count_nonzero(arr)
    assert 20 < kept < 50                             # a 2 A sphere holds 33 points of a 1 A grid
    assert m.grid.interpolate_value(gemmi.Position(20, 20, 20)) != 0.0
    assert m.grid.get_value(*[n - 1 for n in arr.shape]) == 0.0


def test_carve_needs_a_region(ccp4_file, tmp_path):
    with pytest.raises(ValueError):
        make_map(ccp4_file, tmp_path / "out.ccp4", carve=2.0)


def test_empty_selection_is_an_error(ccp4_file, tmp_path):
    with pytest.raises(ValueError):
        make_map(ccp4_file, tmp_path / "out.ccp4", positions=[])


def test_pick_labels():
    mtz = gemmi.Mtz()
    for label in ("H", "K", "L", "FWT", "PHWT", "DELFWT", "PHDELWT"):
        mtz.add_dataset("d") if not mtz.datasets else None
        mtz.add_column(label, "F")
    assert pick_labels(mtz) == ("FWT", "PHWT")
    assert pick_labels(mtz, diff=True) == ("DELFWT", "PHDELWT")
