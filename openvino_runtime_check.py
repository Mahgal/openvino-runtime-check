#!/usr/bin/env python3
"""Find OpenVINO code that breaks on the 2026.5 upgrade.

OpenVINO 2026.5 (2026-12-02) removed the deprecated `openvino.runtime`
namespace and `openvino.Type.undefined`. Code that still imports them fails
at import time after `pip install openvino==2026.5.0` — usually in
production, not in the upgrade test. This scanner parses Python files with
`ast` (not grep), reports every removed use with file:line and the exact
replacement, and checks your openvino pin to say whether the upgrade breaks
you today or only blocks the upgrade. Stdlib only, offline.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from dataclasses import dataclass, asdict
from pathlib import Path

REMOVED_MODULE = "openvino.runtime"
REMOVED_ENUM = "openvino.Type.undefined"
PIN_RE = re.compile(r"openvino\s*(==|>=|~=|<=|<|>)?\s*([0-9][0-9A-Za-z.\-]*)?", re.I)


@dataclass
class Finding:
    path: str
    line: int
    kind: str
    code: str
    replacement: str
    severity: str  # breaks-now, blocks-upgrade, info


def scan_python(path: Path) -> list[Finding]:
    findings: list[Finding] = []
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    except SyntaxError:
        return findings
    aliases: dict[str, str] = {}  # local name -> full module
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                aliases[a.asname or a.name.split(".")[0]] = a.name
                if a.name == REMOVED_MODULE or a.name.startswith(REMOVED_MODULE + "."):
                    findings.append(Finding(str(path), node.lineno, "removed-import",
                                            f"import {a.name}", "import openvino as ov", "breaks-now"))
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if mod == REMOVED_MODULE or mod.startswith(REMOVED_MODULE + "."):
                names = ", ".join(a.name for a in node.names)
                findings.append(Finding(str(path), node.lineno, "removed-import",
                                        f"from {mod} import {names}",
                                        f"from openvino import {names}", "breaks-now"))
            elif mod == "openvino":
                for a in node.names:
                    aliases[a.asname or a.name] = f"openvino.{a.name}"
        elif isinstance(node, ast.Attribute):
            dotted = dotted_name(node)
            if dotted == REMOVED_ENUM or dotted.endswith(".Type.undefined"):
                findings.append(Finding(str(path), node.lineno, "removed-enum",
                                        dotted, "openvino.Type.dynamic", "breaks-now"))
            elif dotted.startswith("openvino.runtime.") or ".runtime." in dotted and dotted.split(".")[0] in aliases and aliases[dotted.split(".")[0]].startswith("openvino"):
                findings.append(Finding(str(path), node.lineno, "removed-attribute",
                                        dotted, dotted.replace(".runtime.", "."), "breaks-now"))
    return findings


def dotted_name(node: ast.AST) -> str:
    parts = []
    cur = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
        return ".".join(reversed(parts))
    return ""


def scan_pin(path: Path) -> tuple[str, str] | None:
    """Return (spec, verdict) for the openvino pin in a requirements/pyproject file."""
    text = path.read_text(encoding="utf-8", errors="replace")
    for m in PIN_RE.finditer(text):
        op, ver = m.group(1) or "", m.group(2) or ""
        if not ver:
            return (m.group(0).strip(), "unpinned: resolves to latest, so removed imports break on next install")
        parts = [int(x) for x in re.findall(r"\d+", ver)[:2]]
        major_minor = tuple(parts + [0] * (2 - len(parts)))
        if op in ("==", ">=", "~=") and major_minor >= (2026, 5):
            return (m.group(0).strip(), "pin allows 2026.5: removed imports break now")
        if op in ("<", "<=") or (op == "==" and major_minor < (2026, 5)):
            return (m.group(0).strip(), "pin holds you below 2026.5: safe today, blocks the upgrade")
        return (m.group(0).strip(), "pin present; check it against 2026.5 before upgrading")
    return None


def collect(target: Path) -> tuple[list[Finding], list[tuple[str, str, str]]]:
    findings: list[Finding] = []
    pins: list[tuple[str, str, str]] = []
    files = sorted(target.rglob("*.py")) if target.is_dir() else [target]
    for f in files:
        findings.extend(scan_python(f))
    pin_files = []
    if target.is_dir():
        pin_files = sorted(target.glob("requirements*.txt")) + sorted(target.glob("pyproject.toml"))
    for pf in pin_files:
        got = scan_pin(pf)
        if got:
            pins.append((str(pf), got[0], got[1]))
    findings.sort(key=lambda x: (x.path, x.line))
    return findings, pins


def format_report(findings: list[Finding], pins: list[tuple[str, str, str]], target: str) -> str:
    lines = [f"openvino-runtime-check  {target}"]
    if pins:
        for pf, spec, verdict in pins:
            lines.append(f"pin: {spec}  ({Path(pf).name}) -> {verdict}")
    lines.append(f"{'Location':<34} {'Kind':<18} Replacement")
    lines.append("-" * 78)
    for f in findings:
        loc = f"{Path(f.path).name}:{f.line}"
        lines.append(f"{loc:<34} {f.kind:<18} {f.replacement}")
        lines.append(f"    found: {f.code}")
    if findings:
        lines.append(f"\n{len(findings)} removed use(s) found. They raise ImportError/AttributeError on openvino 2026.5.")
    else:
        lines.append("\nNo removed openvino.runtime / Type.undefined uses found. Safe to upgrade.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Find code broken by OpenVINO 2026.5 removals.")
    parser.add_argument("path", nargs="?", help="repo directory or .py file to scan")
    parser.add_argument("--demo", action="store_true", help="scan the bundled demo repo")
    parser.add_argument("--json", action="store_true", help="emit JSON")
    args = parser.parse_args(argv)

    if args.demo:
        target = Path(__file__).resolve().parent / "examples" / "demo-repo"
        display = "examples/demo-repo"
    elif args.path:
        target = Path(args.path)
        display = str(target)
    else:
        parser.error("give a path, or use --demo")
    if not target.exists():
        print(f"not found: {target}", file=sys.stderr)
        return 2

    findings, pins = collect(target)
    if args.json:
        print(json.dumps({"findings": [asdict(f) for f in findings],
                          "pins": [{"file": p, "spec": s, "verdict": v} for p, s, v in pins]}, indent=2))
    else:
        print(format_report(findings, pins, display))
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
