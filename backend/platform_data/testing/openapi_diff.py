"""Pembanding OpenAPI untuk G17: subset estate dan deteksi perubahan yang memutus kompatibilitas."""

from __future__ import annotations

import copy
import re
from collections.abc import Iterable
from datetime import date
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
                return {"$cycle": name, "x-ref": name}
            body = _resolve(doc, doc.get("components", {}).get("schemas", {}).get(name, {}), seen | {name})
            return {**body, "x-ref": name} if isinstance(body, dict) else body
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


_ANNOTATIONS = ("description", "default", "examples", "example", "title", "x-ref")


def _norm(sch: dict) -> dict:
    """Gabungkan `allOf` (anggota sudah terurai) menjadi satu skema: properti dan `required` digabung,
    tipe dari anggota; anotasi saudara diabaikan (title tetap dipakai untuk pemasangan)."""
    if not isinstance(sch, dict) or "allOf" not in sch:
        return sch
    parts = [_norm(m) for m in sch["allOf"] if isinstance(m, dict)]
    rest = {k: v for k, v in sch.items() if k != "allOf"}
    merged: dict[str, Any] = {}
    props: dict[str, Any] = {}
    required: list[str] = []
    for m in [*parts, rest]:
        for name, sub in m.get("properties", {}).items():
            props[name] = {"allOf": [props[name], sub]} if name in props else sub
        required += [r for r in m.get("required", []) if r not in required]
        for k, v in m.items():
            if k not in ("properties", "required", *_ANNOTATIONS):
                merged.setdefault(k, v)
    if props:
        merged["properties"] = props
    if required:
        merged["required"] = required
    title = sch.get("title") or next((m["title"] for m in parts if m.get("title")), None)
    if title:
        merged["title"] = title
    if len(parts) == 1 and not rest.get("properties") and parts[0].get("x-ref"):
        merged["x-ref"] = parts[0]["x-ref"]
    return merged


def _flat(sch: dict) -> list[dict]:
    """Skema -> daftar anggota; skema non-gabungan menjadi [skema]; gabungan bersarang diratakan."""
    sch = _norm(sch)
    mem = _members(sch)
    if mem is None:
        return [sch]
    return [x for m in mem for x in _flat(m)]


def _is_obj(m: dict) -> bool:
    return m.get("type") == "object" or "properties" in m


def _key(m: dict) -> str:
    if _is_obj(m):
        return "object"
    if "type" in m:
        return str(m["type"])
    return "any"


def _disc_value(m: dict, disc: dict | None) -> Any:
    """Nilai diskriminator anggota: `const`/`enum` tunggal pada properti diskriminator, atau `mapping`."""
    if not disc:
        return None
    prop = m.get("properties", {}).get(disc.get("propertyName", ""), {})
    if "const" in prop:
        return prop["const"]
    if isinstance(prop.get("enum"), list) and len(prop["enum"]) == 1:
        return prop["enum"][0]
    for val, ref in (disc.get("mapping") or {}).items():
        if isinstance(ref, str) and ref.rsplit("/", 1)[-1] == m.get("x-ref"):
            return val
    return None


def _match(olds: list[dict], news: list[dict], odisc: dict | None, ndisc: dict | None) -> dict[int, int]:
    """Pasangkan anggota lama -> baru. Objek: diskriminator, nama $ref, title, lalu overlap properti."""
    pairs: dict[int, int] = {}
    used: set[int] = set()
    for i, o in enumerate(olds):
        if not _is_obj(o):  # non-objek: cocokkan lewat nama tipe
            for j, n in enumerate(news):
                if j not in used and not _is_obj(n) and _key(o) == _key(n):
                    pairs[i] = j
                    used.add(j)
                    break
    oobj = [i for i, o in enumerate(olds) if _is_obj(o)]
    nobj = [j for j, n in enumerate(news) if _is_obj(n)]
    if len(oobj) == 1 and len(nobj) == 1:
        return {**pairs, oobj[0]: nobj[0]}
    for getter in (
        lambda m, d: _disc_value(m, d),
        lambda m, d: m.get("x-ref"),
        lambda m, d: m.get("title"),
    ):
        for i in [i for i in oobj if i not in pairs]:
            val = getter(olds[i], odisc)
            if val is None:
                continue
            for j in nobj:
                if j not in used and getter(news[j], ndisc) == val:
                    pairs[i] = j
                    used.add(j)
                    break
    rest_o = [i for i in oobj if i not in pairs]
    rest_n = [j for j in nobj if j not in used]
    cand = sorted(
        (-len(set(olds[i].get("properties", {})) & set(news[j].get("properties", {}))), i, j)
        for i in rest_o
        for j in rest_n
    )
    for neg, i, j in cand:
        if neg < 0 and i not in pairs and j not in used:
            pairs[i] = j
            used.add(j)
    return pairs


def _cmp(where: str, old: Any, new: Any, out: list[str], *, request: bool) -> None:
    """Bandingkan skema terurai. Setiap anggota lama harus punya padanan baru, kalau tidak: tipe berubah.

    Respons: anggota `null` lama diabaikan, properti tak boleh hilang. Request: field wajib baru memutus.
    Pasangan cocok diperiksa rekursif (properti kedalaman bebas, `items`)."""
    if not isinstance(old, dict) or not isinstance(new, dict):
        return
    old, new = _norm(old), _norm(new)
    olds, news = _flat(old), _flat(new)
    pairs = _match(olds, news, old.get("discriminator"), new.get("discriminator"))
    for i, o in enumerate(olds):
        k = _key(o)
        if k == "any":
            continue
        if i not in pairs:
            if k == "null" and not request:
                continue
            out.append(f"{where}: tipe berubah {k} -> {sorted({_key(n) for n in news})}")
            continue
        n = news[pairs[i]]
        oprops, nprops = o.get("properties", {}), n.get("properties", {})
        if request:
            for name in n.get("required", []):
                if name not in o.get("required", []) or name not in oprops:
                    out.append(f"{where}: field wajib baru: {name}")
        for name, osub in oprops.items():
            if name in nprops:
                _cmp(f"{where}.{name}", osub, nprops[name], out, request=request)
            elif not request:
                out.append(f"{where}: properti respons dihapus: {name}")
        if "items" in o and "items" in n:
            _cmp(f"{where}[]", o["items"], n["items"], out, request=request)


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


# ---- Log perubahan yang memutus (G17 di CI) ----

BREAKING_LOG = "quality/openapi-breaking-log.md"
_LOG_HEADER = """# Log perubahan OpenAPI estate yang memutus kompatibilitas

Ditulis oleh `backend/tests_estate/test_g17_openapi_snapshot.py` saat `UPDATE_SNAPSHOTS=1` dan
`OPENAPI_ALLOW_BREAKING=<alasan>`, atau oleh `scripts/gates/g17_openapi_breaking.py --write-log <alasan>`.
Job CI `contract` (skrip yang sama) menolak perubahan yang memutus bila barisnya tidak ditambahkan di
perubahan yang sama, dan menolak bila entri lama diubah atau dihapus. Penjaga data menyetujui lewat
CODEOWNERS (`/quality/`).

Format: `- <tanggal UTC> · <alasan> · <perubahan>`.

"""
_NOT_A_REASON = {"", "0", "false", "no", "tidak", "off"}
_LOG_DATE_REASON = re.compile(r"- (\d{4}-\d{2}-\d{2}) · (\S.*?) · ")  # awal baris log sebelum <perubahan>


def _log_prefix_ok(line: str, end: int) -> bool:
    """`- <tanggal sah> · <alasan berisi huruf/angka> · ` tepat sampai `end`."""
    m = _LOG_DATE_REASON.fullmatch(line, 0, end)
    if not m or not any(ch.isalnum() for ch in m.group(2)):
        return False
    try:
        date.fromisoformat(m.group(1))
    except ValueError:
        return False
    return True


def allow_reason(value: str | None) -> str | None:
    """Alasan dari env `OPENAPI_ALLOW_BREAKING`, dirapikan jadi satu baris.

    None bila kosong atau berarti 'tidak' (`0`, `false`, `no`, ...)."""
    if value is None:
        return None
    reason = " ".join(value.split())
    return None if reason.lower() in _NOT_A_REASON else reason


def log_entries(day: str, reason: str, changes: Iterable[str]) -> list[str]:
    return [f"- {day} · {reason} · {c}" for c in changes]


def append_log(path: Any, day: str, reason: str, changes: Iterable[str]) -> None:
    """Tambahkan baris log di `path` (objek Path); buat berkas berikut kepalanya bila belum ada."""
    text = path.read_text(encoding="utf-8") if path.exists() else _LOG_HEADER
    if not text.endswith("\n"):
        text += "\n"
    path.write_text(text + "".join(ln + "\n" for ln in log_entries(day, reason, changes)), encoding="utf-8")


def unlogged(changes: Iterable[str], added_lines: Iterable[str]) -> list[str]:
    """Perubahan yang tidak punya baris log di antara `added_lines`.

    `added_lines` = baris yang ditambahkan di perubahan ini, bukan seluruh log."""
    lines = [ln.rstrip() for ln in added_lines]

    def logged(c: str) -> bool:
        tail = f" · {c}"
        return any(ln.endswith(tail) and _log_prefix_ok(ln, len(ln) - len(c)) for ln in lines)

    return [c for c in changes if not logged(c)]
