"""Pembanding OpenAPI untuk G17: subset estate dan deteksi perubahan yang memutus kompatibilitas."""

from __future__ import annotations

import copy
from collections.abc import Iterable
from typing import Any

_METHODS = ("get", "put", "post", "delete", "patch", "options", "head")


def _refs(node: Any, out: set[str]) -> None:
    if isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/components/schemas/"):
            out.add(ref.rsplit("/", 1)[-1])
        for v in node.values():
            _refs(v, out)
    elif isinstance(node, list):
        for v in node:
            _refs(v, out)


def estate_subset(openapi: dict, prefixes: Iterable[str]) -> dict:
    """Path berprefiks estate + `components.schemas` yang dirujuk (transitif); tanpa `info`."""
    prefixes = tuple(prefixes)
    paths = {p: copy.deepcopy(v) for p, v in openapi.get("paths", {}).items() if p.startswith(prefixes)}
    all_schemas = openapi.get("components", {}).get("schemas", {})
    needed: set[str] = set()
    _refs(paths, needed)
    frontier = set(needed)
    while frontier:
        found: set[str] = set()
        for n in frontier:
            _refs(all_schemas.get(n, {}), found)
        frontier = found - needed
        needed |= found
    out: dict[str, Any] = {"paths": paths}
    if needed:
        out["components"] = {
            "schemas": {n: copy.deepcopy(all_schemas[n]) for n in sorted(needed) if n in all_schemas}
        }
    return out


def _resolve(doc: dict, sch: Any, seen: frozenset[str] = frozenset()) -> Any:
    """Urai `$ref` secara mendalam; siklus dipotong."""
    if isinstance(sch, dict):
        ref = sch.get("$ref")
        if isinstance(ref, str):
            name = ref.rsplit("/", 1)[-1]
            if name in seen:
                return {"$cycle": name}
            return _resolve(doc, doc.get("components", {}).get("schemas", {}).get(name, {}), seen | {name})
        return {k: _resolve(doc, v, seen) for k, v in sch.items()}
    if isinstance(sch, list):
        return [_resolve(doc, v, seen) for v in sch]
    return sch


def _type_of(sch: dict) -> Any:
    if "type" in sch:
        return sch["type"]
    for k in ("anyOf", "oneOf"):
        if k in sch:
            return sorted(str(_type_of(x) if isinstance(x, dict) else x) for x in sch[k])
    return None


def _members(sch: dict) -> list[dict] | None:
    """Anggota `anyOf`/`oneOf` (dict saja), atau None bila bukan gabungan."""
    for k in ("anyOf", "oneOf"):
        if k in sch:
            return [m for m in sch[k] if isinstance(m, dict)]
    return None


def _key(sch: dict) -> str:
    return str(sch.get("type")) if "type" in sch else ("union" if _members(sch) is not None else "any")


def _cmp(where: str, old: Any, new: Any, out: list[str], *, request: bool) -> None:
    """Bandingkan skema terurai. Respons: properti tak boleh hilang. Request: field wajib baru memutus.

    Keduanya: tipe tak boleh berubah; turun ke properti (kedalaman bebas), `items`, dan anggota gabungan."""
    if not isinstance(old, dict) or not isinstance(new, dict):
        return
    om, nm = _members(old), _members(new)
    if om is not None or nm is not None:
        olds = om if om is not None else [old]
        news = nm if nm is not None else [new]
        nmap = {_key(m): m for m in news}
        for o in olds:
            n = nmap.get(_key(o))
            if n is None:
                if request:
                    out.append(f"{where}: tipe berubah {_key(o)} -> {sorted(nmap)}")
                continue
            _cmp(where, o, n, out, request=request)
        return
    ot, nt = _type_of(old), _type_of(new)
    if ot is not None and ot != nt:
        out.append(f"{where}: tipe berubah {ot} -> {nt}")
        return
    oprops, nprops = old.get("properties", {}), new.get("properties", {})
    if request:
        for name in new.get("required", []):
            if name not in old.get("required", []) or name not in oprops:
                out.append(f"{where}: field wajib baru: {name}")
    for name, osub in oprops.items():
        if name in nprops:
            _cmp(f"{where}.{name}", osub, nprops[name], out, request=request)
        elif not request:
            out.append(f"{where}: properti respons dihapus: {name}")
    if "items" in old and "items" in new:
        _cmp(f"{where}[]", old["items"], new["items"], out, request=request)


def _params(op: dict) -> dict[tuple[str, str], dict]:
    return {(p.get("in", ""), p.get("name", "")): p for p in op.get("parameters", []) if isinstance(p, dict)}


def _json_schema(doc: dict, container: dict) -> Any:
    sch = container.get("content", {}).get("application/json", {}).get("schema")
    return None if sch is None else _resolve(doc, sch)


def breaking_changes(old: dict, new: dict) -> list[str]:
    """Daftar alasan perubahan yang memutus kompatibilitas dari `old` ke `new`; kosong bila aman."""
    out: list[str] = []
    for path, oitem in old.get("paths", {}).items():
        nitem = new.get("paths", {}).get(path)
        if nitem is None:
            out.append(f"path dihapus: {path}")
            continue
        for method in _METHODS:
            oop = oitem.get(method)
            if oop is None:
                continue
            nop = nitem.get(method)
            if nop is None:
                out.append(f"method dihapus: {method.upper()} {path}")
                continue
            where = f"{method.upper()} {path}"
            oparams, nparams = _params(oop), _params(nop)
            for key, p in nparams.items():
                if p.get("required") and not oparams.get(key, {}).get("required"):
                    out.append(f"{where}: parameter wajib baru: {key[1]} ({key[0]})")
            for key, p in oparams.items():
                if key in nparams:
                    ot = _type_of(_resolve(old, p.get("schema", {})))
                    nt = _type_of(_resolve(new, nparams[key].get("schema", {})))
                    if ot is not None and ot != nt:
                        out.append(f"{where}: tipe berubah parameter {key[1]}: {ot} -> {nt}")
            osch = _json_schema(old, oop.get("requestBody", {}))
            nsch = _json_schema(new, nop.get("requestBody", {}))
            if osch is not None and nsch is not None:
                _cmp(f"{where} body", osch, nsch, out, request=True)
            if nop.get("requestBody", {}).get("required") and not oop.get("requestBody", {}).get("required"):
                out.append(f"{where}: body wajib baru")
            for code, oresp in oop.get("responses", {}).items():
                if not str(code).startswith("2"):
                    continue
                nresp = nop.get("responses", {}).get(code)
                if nresp is None:
                    out.append(f"{where}: respons {code} dihapus")
                    continue
                o2, n2 = _json_schema(old, oresp), _json_schema(new, nresp)
                if o2 is not None:
                    if n2 is None:
                        out.append(f"{where}: body respons {code} dihapus")
                    else:
                        _cmp(f"{where} {code}", o2, n2, out, request=False)
    return out
