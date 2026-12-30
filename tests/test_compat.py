from patinae_jupyter.compat import rewrite_around, translate, unsupported


def test_around_simple():
    assert rewrite_around("resi 35 around 5") == "((all within 5 of (resi 35)) and not (resi 35))"


def test_around_keeps_byres_outside():
    assert rewrite_around("byres resi 35 around 5") == "byres ((all within 5 of (resi 35)) and not (resi 35))"


def test_around_parenthesized_operand():
    assert rewrite_around("chain A and (resn HOH or resn SO4) around 4") == \
        "chain A and ((all within 4 of (resn HOH or resn SO4)) and not (resn HOH or resn SO4))"


def test_around_after_and():
    assert rewrite_around("polymer and resn LIG around 4.5") == \
        "polymer and ((all within 4.5 of (resn LIG)) and not (resn LIG))"


def test_expand():
    assert rewrite_around("resi 35 expand 3") == "(all within 3 of (resi 35))"


def test_select_line():
    assert translate("select near, byres resi 35 around 5") == \
        ["select near, byres ((all within 5 of (resi 35)) and not (resi 35))"]


def test_cbag():
    assert translate("util.cbag resi 35") == ["color green, (resi 35) and elem C",
                                              "color atomic, (resi 35) and not elem C"]
    assert translate("util.cbaw") == ["color gray90, all and elem C", "color atomic, all and not elem C"]


def test_set_color_floats_become_integers():
    assert translate("set_color mygrey, [0.5, 0.5, 0.5]") == ["set_color mygrey, [128, 128, 128]"]
    assert translate("set_color mine, [10, 20, 30]") == ["set_color mine, [10, 20, 30]"]


def test_grey():
    assert translate("color grey70, elem C") == ["color 0xb2b2b2, elem C"]
    assert translate("color grey, elem C") == ["color gray, elem C"]


def test_as():
    assert translate("as sticks, resi 35") == ["show_as sticks, resi 35"]


def test_comments_and_blank_lines():
    assert translate("# only a comment") == []
    assert translate("show sticks  # trailing") == ["show sticks"]


def test_unsupported_names_the_command():
    assert unsupported("volume v, m\nshow sticks\nutil.cbag\nh_add") == [(1, "volume"), (4, "h_add")]


def test_continuation():
    assert unsupported("set_view (1,0,0,\\\n0,1,0)\nfoo") == [(3, "foo")]


def test_semicolons():
    assert translate("show sticks; set stick_radius=0.12;") == ["show sticks", "set stick_radius, 0.12"]
    assert translate('label n. CA, "%s;%s" % (resn, resi)') == ['label n. CA, "%s;%s" % (resn, resi)']


def test_fetch_async():
    assert translate("fetch 4dgr, async=0;") == ["fetch 4dgr"]
    assert translate("fetch 4PCO, type=pdb, async=0") == ["fetch 4PCO, type=pdb"]


def test_spectrum():
    assert translate("spectrum b") == ["color b"]
    assert translate("spectrum b, blue_white_red, chain A") == ["color b, chain A"]
    assert translate("spectrum count, rainbow, name CA") == ["color index, name CA"]


def test_small_rewrites():
    assert translate("dist d1, name CA, name CB") == ["distance d1, name CA, name CB"]
    assert translate("set bg_rgb=[1, 1, 1]") == ["bg_color [1, 1, 1]"]
    assert translate("hide (name H*)") == ["hide everything, (name H*)"]
    assert translate("select g, resi 469:477") == ["select g, resi 469-477"]


def test_around_in_first_argument_keeps_the_command():
    assert translate("orient byres resi 35 around 6") == \
        ["orient byres ((all within 6 of (resi 35)) and not (resi 35))"]
    assert translate("zoom resi 35 around 4, 2") == ["zoom ((all within 4 of (resi 35)) and not (resi 35)), 2"]
    assert translate("show sticks, resi 35 around 4") == \
        ["show sticks, ((all within 4 of (resi 35)) and not (resi 35))"]
