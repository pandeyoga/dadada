"""G6: env rahasia tanpa nilai bawaan. Kode baru + compose = blocking; legacy = ratchet."""
from __future__ import annotations

import ast
import re
from pathlib import Path

from scripts.gates.common import GateResult, Violation, legacy_py, new_py, parse, rel

GATE = "G6"
SECRET_RE = re.compile(r"(?i)SECRET|KEY|PASSWORD|OTP|PEPPER|TOKEN")
COMPOSE_RE = re.compile(r"\$\{([A-Z0-9_]*(?:SECRET|KEY|PASSWORD|OTP|PEPPER|TOKEN)[A-Z0-9_]*):-([^}]+)\}")
ENV_CALLS = {("os", "getenv"), ("environ", "get"), ("environ", "setdefault")}


def _env_func(f: ast.expr) -> bool:
    if not isinstance(f, ast.Attribute):
        return False
    v = f.value
    if isinstance(v, ast.Name):
        return (v.id, f.attr) in ENV_CALLS
    if isinstance(v, ast.Attribute) and isinstance(v.value, ast.Name):  # os.environ.get
        return v.value.id == "os" and (v.attr, f.attr) in ENV_CALLS
    return False


def violations(tree: ast.Module) -> list[int]:
    out: list[int] = []
    for n in ast.walk(tree):
        if not (isinstance(n, ast.Call) and _env_func(n.func) and n.args):
            continue
        first = n.args[0]
        if not (isinstance(first, ast.Constant) and isinstance(first.value, str) and SECRET_RE.search(first.value)):
            continue
        default = n.args[1] if len(n.args) > 1 else next((k.value for k in n.keywords if k.arg == "default"), None)
        if isinstance(default, ast.Constant) and default.value not in (None, ""):
            out.append(n.lineno)
    return out


def check(root: Path) -> GateResult:
    res = GateResult(GATE)
    for p in new_py(root):
        for line in violations(parse(p)):
            res.blocking.append(Violation(GATE, rel(root, p), line, "env rahasia tidak boleh punya nilai bawaan"))
    for p in legacy_py(root):
        n = len(violations(parse(p)))
        if n:
            res.ratchet[rel(root, p)] = n
    deploy = Path(root) / "deploy"
    if deploy.is_dir():
        for p in sorted(list(deploy.glob("*.yml")) + list(deploy.glob("*.yaml"))):
            for i, text in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                for m in COMPOSE_RE.finditer(text):
                    res.blocking.append(Violation(GATE, rel(root, p), i, f"${{{m.group(1)}:-...}} memberi nilai bawaan pada rahasia"))
    return res
