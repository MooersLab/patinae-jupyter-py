"""Translate PyMOL command language into what Patinae 0.5 understands.

The layer is deliberately small. It rewrites a few common idioms, and it names
the commands that it cannot rewrite so that nothing fails silently.

    translate("util.cbag resi 35")     -> ["color green, (resi 35) and elem C",
                                           "color atomic, (resi 35) and not elem C"]
    unsupported("spectrum b\\nshow sticks")  -> [(1, "spectrum")]
"""
from __future__ import annotations

import re

# Commands listed by "help" in Patinae 0.5.5. Refresh with known_commands(cmd).
KNOWN_COMMANDS = frozenset("""
align angle backward bg_color biounit capabilities cd center clear clip color copy
count_states create delete delete_states deselect dihedral disable distance dss enable
ending extract fetch forward frame full_screen get get_view group help hide indicate
isodot isomesh isosurface label load load_traj ls madd materialize middle morph move
mpause mplay mpng mproduce mset mstop mtoggle mview orient origin pick png pwd python
quit rebuild refresh reinitialize remove reset rewind rmsd rock rotate run save scene
select set set_color set_name set_view setup_ccd show show_as split_states state symexp
toggle transform_selection translate turn ungroup unpick unset view viewport zoom
""".split())

# Commands of PyMOL itself. Used to tell a PyMOL command that Patinae lacks from a line
# that is not command language at all (Python, or prose inside a snippet).
PYMOL_COMMANDS = frozenset("""
abort accept alias align alignto alter alter_state angle as backward bg_color bond button
cache cartoon cd cealign center centerofmass clean clip cls color commands copy
copy_to count_atoms count_frames count_states create cycle_valence decline delete deprotect
deselect dihedral dir disable distance dist drag draw dss dump edit embed enable ending
extract fab feedback fetch fit fix_chemistry flag fork forward fragment frame full_screen
fuse get get_angle get_area get_chains get_dihedral get_distance get_extent get_position
get_symmetry get_title get_type get_view gradient group h_add h_fill h_fix help hide
id_atom identify index indicate intra_fit intra_rms intra_rms_cur invert isodot isolevel
isomesh isosurface iterate iterate_state label load load_embedded load_png load_traj log
log_close log_open ls madd map_double map_halve map_new map_set map_set_border map_trim
mappend mask mclear mcopy mdelete mdo mdump mem meter_reset middle minsert mmatrix mmove
morph move movie.load mplay mpng mse2met mset mstop mtoggle multifilesave multisave mview
order orient origin overlap pair_fit phi_psi pi_interactions png pop protect pseudoatom
pwd quit ramp_new ray rebuild recolor redo reference refresh reinitialize remove
remove_picked rename replace replace_wizard reset resume rewind rms rms_cur rock rotate
run save scene sculpt_activate sculpt_deactivate sculpt_iterate select set set_bond
set_color set_dihedral set_geometry set_key set_name set_symmetry set_title set_view show
show_as skip slice_new smooth sort space spawn spectrum spheroid splash split_chains
split_states stereo super symexp symmetric system toggle torsion translate turn unbond
undo ungroup uniquify unmask unpick unprotect unset unset_bond update valence vdw_fit view
viewport volume volume_color window wizard zoom
""".split())

# Carbon colors of PyMOL's util.cba* family, with names that Patinae knows.
_CBA = {"g": "green", "c": "cyan", "m": "0xff99ff", "y": "yellow", "s": "salmon",
        "w": "gray90", "b": "slate", "o": "0xff8c00", "p": "purple", "k": "pink"}
_UNARY = ("byres", "br.", "byobject", "bo.", "bychain", "bc.", "bymolecule", "bm.", "not", "!")


def known_commands(cmd):
    """Ask a live Patinae cmd object for its command list."""
    text = " ".join(m["text"] for m in cmd.do("help").get("messages", []))
    body = text.split("commands:", 1)[-1].split("Type 'help", 1)[0]
    return frozenset(w for w in re.split(r"[\s,|]+", body) if w)


def command_name(line):
    """Return the command word of one line of command language, or '' for a blank line."""
    line = line.split("#", 1)[0].strip()
    if not line:
        return ""
    return re.split(r"[\s,(]", line, maxsplit=1)[0]


def _operand_start(text):
    """Index where the operand that ends at the end of text begins."""
    text = text.rstrip()
    if text.endswith(")"):
        depth = 0
        for i in range(len(text) - 1, -1, -1):
            depth += text[i] == ")"
            depth -= text[i] == "("
            if depth == 0:
                return i
        return 0
    depth, start = 0, 0
    for m in re.finditer(r"[()]|\s(and|or|&|\|)\s|,", text):
        tok = m.group(0)
        if tok == "(":
            depth += 1
            start = m.end()
        elif tok == ")":
            depth -= 1
        else:
            start = m.end()
    rest = text[start:]
    while True:  # leave unary operators such as byres in front of the rewritten group
        stripped = rest.lstrip()
        hit = next((u for u in _UNARY if stripped.startswith(u + " ") or
                    (u.endswith(".") and stripped.startswith(u))), None)
        if hit is None:
            break
        start += (len(rest) - len(stripped)) + len(hit)
        rest = text[start:]
    return start + (len(rest) - len(rest.lstrip()))


def rewrite_around(text):
    """Rewrite 'sel around N' and 'sel expand N', which Patinae does not parse."""
    while True:
        m = re.search(r"\s+(around|expand)\s+([0-9.]+)", text)
        if not m:
            return text
        head = text[:m.start()]
        i = _operand_start(head)
        operand = head[i:].strip()
        if operand.startswith("(") and operand.endswith(")"):
            operand = operand[1:-1].strip()
        if m.group(1) == "around":
            new = f"((all within {m.group(2)} of ({operand})) and not ({operand}))"
        else:
            new = f"(all within {m.group(2)} of ({operand}))"
        text = head[:i] + new + text[m.end():]


def _gray_hex(match):
    v = round(int(match.group(1)) * 255 / 100)
    return f"0x{v:02x}{v:02x}{v:02x}"


def _set_color(line):
    m = re.match(r"\s*set_color\s+([^,]+),\s*[\[(]?\s*([-0-9.eE]+)[\s,]+([-0-9.eE]+)[\s,]+([-0-9.eE]+)\s*[\])]?\s*$", line)
    if not m:
        return line
    vals = [float(v) for v in m.group(2, 3, 4)]
    if any("." in v for v in m.group(2, 3, 4)) and max(vals) <= 1.0:
        vals = [round(v * 255) for v in vals]   # PyMOL accepts 0 to 1; Patinae wants 0 to 255
    return f"set_color {m.group(1).strip()}, [{int(vals[0])}, {int(vals[1])}, {int(vals[2])}]"


def split_statements(line):
    """Split a line at semicolons that are outside quotes, brackets, and parentheses."""
    parts, buf, depth, quote = [], "", 0, ""
    for ch in line:
        if quote:
            quote = "" if ch == quote else quote
        elif ch in "\"'":
            quote = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(0, depth - 1)
        elif ch == ";" and depth == 0:
            parts.append(buf)
            buf = ""
            continue
        buf += ch
    parts.append(buf)
    return [p for p in parts if p.strip()]


def translate(line):
    """Translate one line of PyMOL command language into a list of Patinae lines.

    A line may hold several commands separated by semicolons.
    """
    code = line.split("#", 1)[0].rstrip()
    statements = split_statements(code)
    if len(statements) > 1:
        return [new for part in statements for new in translate(part)]
    code = statements[0].strip() if statements else ""
    name = command_name(code)
    if not name:
        return []
    m = re.match(r"set\s+(\w+)\s*=\s*(.+)$", code)
    if m:                                   # "set name=value" is legal PyMOL
        code, name = f"set {m.group(1)}, {m.group(2)}", "set"
    args = code.strip()[len(name):].lstrip(" ,")

    m = re.fullmatch(r"util\.cba([a-z])", name)
    if m and m.group(1) in _CBA:
        sel = f"({rewrite_around(args)})" if args else "all"
        return [f"color {_CBA[m.group(1)]}, {sel} and elem C", f"color atomic, {sel} and not elem C"]
    if name == "util.cnc":
        sel = f"({rewrite_around(args)})" if args else "all"
        return [f"color atomic, {sel} and not elem C"]
    if name == "util.cbc":
        return [f"color chain, {rewrite_around(args)}" if args else "color chain"]
    if name == "util.ss":
        return [f"color ss, {rewrite_around(args)}" if args else "color ss"]
    if name == "as":
        return ["show_as " + rewrite_around(args)]
    if name == "set_color":
        return [_set_color(code)]
    if name == "fetch":                     # Patinae's fetch always waits and has no async argument
        code = re.sub(r",\s*async\s*=\s*\w+", "", code)
    if name == "spectrum":                  # the palette argument is dropped
        parts = [a.strip() for a in args.split(",")]
        scheme = "b" if parts[0] in ("b", "") else "index"
        sel = rewrite_around(parts[2]) if len(parts) > 2 and parts[2] else ""
        return [f"color {scheme}, {sel}" if sel else f"color {scheme}"]

    if name == "dist":
        code, name = "distance" + code.strip()[4:], "distance"
    if name == "set" and re.match(r"set\s+bg_rgb\b", code):
        return ["bg_color " + code.split(",", 1)[-1].strip()] if "," in code else []
    if name in ("hide", "show") and args.startswith("("):    # "hide (sel)" means everything
        code = f"{name} everything, {args}"

    out = re.sub(r"\bgr[ae]y(\d\d)\b", _gray_hex, code.strip())      # gray00 to gray99 as hex
    out = re.sub(r"\bgrey\b", "gray", out)
    out = re.sub(r"\b(resi?\.?\s+\d+):(\d+)\b", r"\1-\2", out)       # old range syntax 10:20
    head, sep, tail = out.partition(name)                              # keep the command word out of the operand
    return [head + sep + rewrite_around(tail)]


def join_continuations(script):
    """Yield (line number, logical line) with backslash continuations joined."""
    buf, first = "", None
    for n, raw in enumerate(script.splitlines(), 1):
        if first is None:
            first = n
        if raw.rstrip().endswith("\\"):
            buf += raw.rstrip()[:-1] + " "
            continue
        yield first, buf + raw
        buf, first = "", None
    if buf:
        yield first, buf


def unsupported(script, known=KNOWN_COMMANDS):
    """Return [(line number, command)] for commands that Patinae lacks after translation."""
    bad = []
    for n, line in join_continuations(script):
        for new in translate(line):
            name = command_name(new)
            if name and name not in known:
                bad.append((n, name))
    return bad


def check_script(script, cmd, stop=False):
    """Run a script line by line and report what happened.

    Returns a list of dicts with keys line, source, sent, status, and message.
    status is 'ok', 'unknown' (Patinae has no such command), or 'error'
    (the command exists but Patinae rejected the arguments).
    """
    rows = []
    for n, line in join_continuations(script):
        for new in translate(line):
            row = {"line": n, "source": line.strip(), "sent": new, "status": "ok", "message": ""}
            try:
                reply = cmd.do(new)
                row["message"] = " ".join(m["text"].strip() for m in reply.get("messages", []))[:200]
            except Exception as exc:  # Patinae raises CommandError with the reason
                text = str(exc)
                row["status"] = "unknown" if "nknown command" in text else "error"
                row["message"] = text[:200]
                if stop:
                    rows.append(row)
                    return rows
            rows.append(row)
    return rows
