#!/usr/bin/env python3
"""Run a folder of PyMOL snippets through Patinae and record what happens.

    python tools/snippet_survey.py SNIPPET_DIR MODEL.pdb results.json

SNIPPET_DIR holds the .pml files of pymolsnips/jupyterclippingspymolsnips. Each
file has a template with tab stops between two '\"\"\"\"' markers, followed by the
plain snippet. Only the plain snippet is used.

Each command is run twice in the headless Patinae session of the kernel: once as
written and once after patinae_jupyter.compat.translate. The test is whether
Patinae accepts the command. It cannot tell whether the picture matches PyMOL.
"""
import json
import pathlib
import re
import sys

from patinae import cmd

from patinae_jupyter import compat

# Judged by name only, because they write files, need a display, or leave the session.
STATIC = {"png", "mpng", "save", "quit", "cd", "run", "load", "load_traj", "full_screen", "python",
          "mplay", "rock", "mproduce"}
SHORTCUT = re.compile(r"^cmd\.do\(\s*['\"]\w+['\"]\s*\)\s*;?$")


def plain_text(path):
    parts = path.read_text(errors="replace").split('""""')
    return parts[-1].strip("\n") if len(parts) >= 3 else parts[-1]


def is_python(stmt):
    """True for a line that is not PyMOL command language (Python code or prose)."""
    name = compat.command_name(stmt)
    if name.startswith("util."):
        return False
    if name not in compat.KNOWN_COMMANDS and name not in compat.PYMOL_COMMANDS:
        return True
    return bool(re.match(r"^\w+(\s*=[^=]|\s*\+=|\()", stmt.strip())) or stmt.startswith((" ", "\t"))


def run_one(stmt):
    name = compat.command_name(stmt)
    if name in STATIC:
        return "ok", "not run; the command exists"
    if name not in compat.KNOWN_COMMANDS:
        return "unknown", f"no '{name}' command"
    try:
        cmd.do(stmt)
        return "ok", ""
    except BaseException as exc:
        text = str(exc)
        return ("unknown" if "nknown command" in text else "error"), text[:160]


def survey(snippet, model):
    text = plain_text(snippet)
    stripped = [l for l in text.splitlines() if l.strip()]
    if stripped and all(SHORTCUT.match(l.strip()) for l in stripped):
        return {"name": snippet.stem, "kind": "shortcut", "commands": []}
    rows = []
    in_python_block = False
    for n, line in compat.join_continuations(text):
        code = line.split("#", 1)[0].rstrip()
        for stmt in compat.split_statements(code):
            s = stmt.strip()
            if s in ("python", "python end"):
                in_python_block = s == "python"
                continue
            if in_python_block or is_python(stmt):
                rows.append({"line": n, "source": s, "kind": "python"})
                continue
            rows.append({"line": n, "source": s, "kind": "pml"})
    for passname in ("raw", "translated"):
        cmd.do("reinitialize")
        cmd.load(model, "model")
        for row in rows:
            if row["kind"] != "pml":
                continue
            stmts = [row["source"]] if passname == "raw" else compat.translate(row["source"])
            results = [run_one(s) for s in stmts]
            bad = [r for r in results if r[0] != "ok"]
            row[passname] = bad[0][0] if bad else "ok"
            row[passname + "_msg"] = bad[0][1] if bad else ""
            if passname == "translated":
                row["sent"] = stmts
    pml = [r for r in rows if r["kind"] == "pml"]
    kind = "python" if not pml else "pml"
    return {"name": snippet.stem, "kind": kind, "commands": rows}


def main():
    folder, model, out = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3]
    results = []
    for path in sorted(folder.glob("*.pml")):
        try:
            results.append(survey(path, model))
        except BaseException as exc:  # keep going; one bad snippet must not end the survey
            results.append({"name": path.stem, "kind": "crash", "commands": [], "message": str(exc)[:200]})
        print(path.stem, results[-1]["kind"], flush=True)
        json.dump(results, open(out, "w"), indent=1)


if __name__ == "__main__":
    main()
