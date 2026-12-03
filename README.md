# openvino-runtime-check

![openvino-runtime-check demo](demo.png)

**Find every line that breaks when you upgrade to OpenVINO 2026.5 — before production does.** OpenVINO 2026.5 (2026-12-02) removed the deprecated `openvino.runtime` namespace and `openvino.Type.undefined`; code still using them dies at import time. This scanner parses your Python with `ast` (not grep), reports each removed use with file:line and the exact replacement, and reads your openvino pin to say whether the upgrade breaks you today or only blocks it — in **0.0911 s** (median of 7 `--demo` runs, measured 2026-12-03). Stdlib only, offline.

## Why now

Intel's 2026.5 release notes (2026-12-02) list two removals under "Support change and deprecation notices": `openvino.runtime` is gone ("use the `openvino` namespace directly") and `openvino.Type.undefined` is gone ("use `openvino.Type.dynamic`"). The `openvino.runtime` import style is in years of tutorials, samples, and production code, and it fails the moment `pip install openvino==2026.5.0` lands — `ModuleNotFoundError: No module named 'openvino.runtime'`. A grep finds the string in comments and docs too; this tool finds only real imports and attribute uses, and tells you the replacement for each.

## Quick start (30 seconds, zero setup)

```bash
git clone https://github.com/Mahgal/openvino-runtime-check.git
cd openvino-runtime-check
python3 openvino_runtime_check.py --demo     # bundled demo repo
python3 openvino_runtime_check.py ~/my-app   # your repo
```

## What it shows

Real output of `python3 openvino_runtime_check.py --demo` (captured verbatim to `demo.txt`):

```text
openvino-runtime-check  examples/demo-repo
pin: openvino==2026.5.0  (requirements.txt) -> pin allows 2026.5: removed imports break now
Location                           Kind               Replacement
------------------------------------------------------------------------------
app.py:1                           removed-import     from openvino import Core
    found: from openvino.runtime import Core
model.py:4                         removed-enum       openvino.Type.dynamic
    found: ov.Type.undefined

2 removed use(s) found. They raise ImportError/AttributeError on openvino 2026.5.
```

Before: an upgrade PR that passes review and fails at deploy. After: the two lines to change, the replacement for each, and a pin verdict — `==2026.5.0` means "breaks now", an older pin means "safe today, blocks the upgrade", no pin means "breaks on next install". The demo repo's `clean.py` (modern `from openvino import Core`) is correctly not flagged, and mentions in comments or strings never count.

Exit codes: `0` when nothing removed is found, `1` when any removed use exists (the demo exits 1 by design), `2` on a missing path. Add `--json` for CI.

Honest boundary: this covers the two 2026.5 removals, statically. It does not run your code, and dynamic imports (`importlib.import_module("openvino.runtime")`) are out of scope for the AST pass — grep for those if you build import names at runtime.

## Tests

```bash
python3 tests/test_openvino_runtime_check.py   # 17/17, stdlib only
```

Covers every import form, aliased `ov.Type.undefined`, comment/string false-positive guards, line numbers, all pin verdicts, JSON output, and exit codes.

## License

MIT
