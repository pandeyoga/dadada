from helpers import add_optional_property, drop_property
from platform_data.testing import openapi_diff

OLD = {
    "paths": {
        "/api/manager/v1/x": {
            "get": {
                "responses": {
                    "200": {
                        "content": {
                            "application/json": {
                                "schema": {"type": "object", "properties": {"a": {"type": "string"}}}
                            }
                        }
                    }
                }
            }
        }
    }
}


def test_openapi_breaking_changes():
    assert openapi_diff.breaking_changes(OLD, {"paths": {}})
    assert openapi_diff.breaking_changes(OLD, drop_property(OLD, "a"))
    assert openapi_diff.breaking_changes(OLD, add_optional_property(OLD, "b")) == []


def test_openapi_method_removed_and_type_changed_and_new_required_param():
    no_method = {"paths": {"/api/manager/v1/x": {}}}
    assert any("method" in m for m in openapi_diff.breaking_changes(OLD, no_method))
    import copy

    t = copy.deepcopy(OLD)
    t["paths"]["/api/manager/v1/x"]["get"]["responses"]["200"]["content"]["application/json"]["schema"][
        "properties"
    ]["a"]["type"] = "integer"
    assert any("tipe" in m for m in openapi_diff.breaking_changes(OLD, t))
    p = copy.deepcopy(OLD)
    p["paths"]["/api/manager/v1/x"]["get"]["parameters"] = [{"name": "q", "in": "query", "required": True}]
    assert any("wajib" in m for m in openapi_diff.breaking_changes(OLD, p))


def test_openapi_resolves_refs_and_required_body_field():
    old = {
        "paths": {
            "/api/manager/v1/y": {
                "post": {
                    "requestBody": {
                        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/B"}}}
                    },
                    "responses": {
                        "200": {
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/R"}}}
                        }
                    },
                }
            }
        },
        "components": {
            "schemas": {
                "B": {"type": "object", "properties": {"a": {"type": "string"}}},
                "R": {"type": "object", "properties": {"k": {"type": "string"}}},
            }
        },
    }
    import copy

    new = copy.deepcopy(old)
    new["components"]["schemas"]["B"]["properties"]["n"] = {"type": "string"}
    new["components"]["schemas"]["B"]["required"] = ["n"]
    assert any("wajib" in m for m in openapi_diff.breaking_changes(old, new))
    new2 = copy.deepcopy(old)
    del new2["components"]["schemas"]["R"]["properties"]["k"]
    assert any("dihapus" in m for m in openapi_diff.breaking_changes(old, new2))


def test_estate_subset_filters_and_keeps_refs():
    doc = {
        "info": {"t": 1},
        "paths": {
            "/api/manager/v1/y": {
                "get": {
                    "responses": {
                        "200": {
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/R"}}}
                        }
                    }
                }
            },
            "/api/auth/login": {"post": {}},
        },
        "components": {"schemas": {"R": {"type": "object"}, "Other": {"type": "object"}}},
    }
    sub = openapi_diff.estate_subset(doc, ("/api/manager/v1",))
    assert list(sub["paths"]) == ["/api/manager/v1/y"] and list(sub["components"]["schemas"]) == ["R"]
    assert "info" not in sub


def _post(body=None, resp=None, params=None, body_required=None):
    op: dict = {
        "responses": {"200": {"content": {"application/json": {"schema": resp or {"type": "object"}}}}}
    }
    if body is not None:
        op["requestBody"] = {"content": {"application/json": {"schema": body}}}
        if body_required is not None:
            op["requestBody"]["required"] = body_required
    if params is not None:
        op["parameters"] = params
    return {"paths": {"/api/manager/v1/z": {"post": op}}}


def _obj(props, required=()):
    d = {"type": "object", "properties": {k: {"type": "string"} for k in props}}
    if required:
        d["required"] = list(required)
    return d


def test_request_new_required_inside_array_items():
    old = _post(body=_obj([]) | {"properties": {"l": {"type": "array", "items": _obj(["x"], ["x"])}}})
    new = _post(
        body=_obj([]) | {"properties": {"l": {"type": "array", "items": _obj(["x", "y"], ["x", "y"])}}}
    )
    assert any("wajib" in m and "y" in m for m in openapi_diff.breaking_changes(old, new))


def test_request_new_required_nested_deep_and_in_anyof():
    deep_old = {"type": "object", "properties": {"a": {"type": "object", "properties": {"b": _obj(["x"])}}}}
    deep_new = {
        "type": "object",
        "properties": {"a": {"type": "object", "properties": {"b": _obj(["x", "y"], ["y"])}}},
    }
    assert any("y" in m for m in openapi_diff.breaking_changes(_post(body=deep_old), _post(body=deep_new)))
    ao = {"anyOf": [_obj(["x"]), {"type": "null"}]}
    an = {"anyOf": [_obj(["x", "y"], ["y"]), {"type": "null"}]}
    assert any("y" in m for m in openapi_diff.breaking_changes(_post(body=ao), _post(body=an)))


def test_response_property_removed_inside_anyof_and_items_and_ref():
    old = _post(resp={"type": "object", "properties": {"m": {"anyOf": [_obj(["a", "b"]), {"type": "null"}]}}})
    new = _post(resp={"type": "object", "properties": {"m": {"anyOf": [_obj(["a"]), {"type": "null"}]}}})
    assert any("b" in m for m in openapi_diff.breaking_changes(old, new))
    oi = _post(resp={"type": "array", "items": {"anyOf": [_obj(["a", "b"]), {"type": "null"}]}})
    ni = _post(resp={"type": "array", "items": {"anyOf": [_obj(["a"]), {"type": "null"}]}})
    assert any("b" in m for m in openapi_diff.breaking_changes(oi, ni))
    refd = {
        "paths": _post(resp={"type": "array", "items": {"anyOf": [{"$ref": "#/components/schemas/M"}]}})[
            "paths"
        ]
    }
    o = {**refd, "components": {"schemas": {"M": _obj(["a", "b"])}}}
    n = {**refd, "components": {"schemas": {"M": _obj(["a"])}}}
    assert any("b" in m for m in openapi_diff.breaking_changes(o, n))


def test_request_body_required_flip_is_breaking():
    body = _obj(["x"])
    assert any(
        "body wajib" in m
        for m in openapi_diff.breaking_changes(
            _post(body, body_required=False), _post(body, body_required=True)
        )
    )
    assert (
        openapi_diff.breaking_changes(_post(body, body_required=True), _post(body, body_required=False)) == []
    )


def test_parameter_moved_location_required_is_breaking():
    q = [{"name": "k", "in": "query", "required": True, "schema": {"type": "string"}}]
    h = [{"name": "k", "in": "header", "required": True, "schema": {"type": "string"}}]
    assert any(
        "parameter wajib baru" in m for m in openapi_diff.breaking_changes(_post(params=q), _post(params=h))
    )


def test_pure_additions_stay_non_breaking():
    old = _post(
        body=_obj(["x"]),
        resp={
            "type": "object",
            "properties": {"m": {"anyOf": [_obj(["a"]), {"type": "null"}]}, "s": {"type": "string"}},
        },
    )
    new = _post(
        body=_obj(["x", "opt"]),
        resp={
            "type": "object",
            "properties": {
                "m": {"anyOf": [_obj(["a", "c"]), {"type": "null"}, {"type": "integer"}]},
                "s": {"type": "string"},
                "extra": {"type": "string"},
            },
        },
        params=[{"name": "p", "in": "query", "required": False, "schema": {"type": "string"}}],
    )
    assert openapi_diff.breaking_changes(old, new) == []


def _disc(*members, key="k"):
    return {
        "oneOf": list(members),
        "discriminator": {"propertyName": key},
    }


def _variant(const, props):
    d = _obj(props)
    d["properties"]["k"] = {"type": "string", "const": const}
    return d


def test_discriminated_union_response_only_removed_property_reported():
    old = _post(resp=_disc(_variant("a", ["a", "z"]), _variant("b", ["b"])))
    new = _post(resp=_disc(_variant("a", ["a"]), _variant("b", ["b"])))
    msgs = openapi_diff.breaking_changes(old, new)
    assert len(msgs) == 1 and "z" in msgs[0], msgs
    new2 = _post(resp=_disc(_variant("a", ["a", "z"]), _variant("b", [])))
    msgs2 = openapi_diff.breaking_changes(old, new2)
    assert len(msgs2) == 1 and "b" in msgs2[0], msgs2


def test_discriminated_union_request_new_required_in_first_member():
    old = _post(body=_disc(_variant("a", ["a"]), _variant("b", ["b"])))
    first = _variant("a", ["a", "n"])
    first["required"] = ["n"]
    new = _post(body=_disc(first, _variant("b", ["b"])))
    assert any("n" in m and "wajib" in m for m in openapi_diff.breaking_changes(old, new))


def test_union_members_matched_by_ref_name_without_discriminator():
    def doc(a_props):
        return {
            "paths": _post(
                resp={"anyOf": [{"$ref": "#/components/schemas/A"}, {"$ref": "#/components/schemas/B"}]}
            )["paths"],
            "components": {"schemas": {"A": _obj(a_props), "B": _obj(["q"])}},
        }

    msgs = openapi_diff.breaking_changes(doc(["a", "z"]), doc(["a"]))
    assert len(msgs) == 1 and "z" in msgs[0], msgs


def test_response_type_changes_via_union_are_flagged():
    s, i, n, o = {"type": "string"}, {"type": "integer"}, {"type": "null"}, _obj(["a"])

    def r(x):
        return _post(resp=x)

    def p(x):
        return _post(resp={"type": "object", "properties": {"f": x}})

    cases = [
        (s, {"anyOf": [i, n]}),
        ({"anyOf": [s, n]}, {"anyOf": [i, n]}),
        (o, {"anyOf": [s]}),
        ({"anyOf": [o, n]}, {"anyOf": [n]}),
        ({"anyOf": [s, i]}, s),
    ]
    for a, b in cases:
        assert openapi_diff.breaking_changes(r(a), r(b)), (a, b)
        assert openapi_diff.breaking_changes(p(a), p(b)), ("prop", a, b)


def test_request_removing_union_member_is_breaking_adding_is_not():
    s, n = {"type": "string"}, {"type": "null"}
    assert openapi_diff.breaking_changes(_post(body={"anyOf": [s, n]}), _post(body=s))
    assert openapi_diff.breaking_changes(_post(body={"anyOf": [s, n]}), _post(body={"anyOf": [s]}))
    assert (
        openapi_diff.breaking_changes(_post(body=s), _post(body={"anyOf": [s, n, {"type": "integer"}]})) == []
    )


def test_recursive_ref_cycle_terminates():
    def doc(extra):
        node = {"type": "object", "properties": {"child": {"$ref": "#/components/schemas/N"}, **extra}}
        return {
            "paths": _post(resp={"$ref": "#/components/schemas/N"})["paths"],
            "components": {"schemas": {"N": node}},
        }

    assert openapi_diff.breaking_changes(doc({}), doc({"v": {"type": "string"}})) == []
    assert openapi_diff.breaking_changes(doc({"v": {"type": "string"}}), doc({}))


def test_pure_additions_unions_stay_non_breaking_round2():
    s, i, n = {"type": "string"}, {"type": "integer"}, {"type": "null"}
    assert openapi_diff.breaking_changes(_post(resp={"anyOf": [s]}), _post(resp={"anyOf": [s, i]})) == []
    assert openapi_diff.breaking_changes(_post(resp=s), _post(resp={"anyOf": [s, n]})) == []
    assert openapi_diff.breaking_changes(_post(resp={"anyOf": [s, n]}), _post(resp=s)) == []
    assert openapi_diff.breaking_changes(_post(body={"anyOf": [s]}), _post(body={"anyOf": [s, i]})) == []
    assert openapi_diff.breaking_changes(_post(body=s), _post(body={"anyOf": [s, n]})) == []


def _ref(name):
    return {"$ref": f"#/components/schemas/{name}"}


def _doc(*, resp=None, body=None, schemas):
    base = _post(body=body, resp=resp)
    return {"paths": base["paths"], "components": {"schemas": schemas}}


def test_allof_wrapper_vs_plain_ref_is_not_breaking():
    m = _obj(["a"])
    wrap = {"allOf": [_ref("M")], "description": "d", "title": "T"}
    for place in ("root", "prop"):
        for mode in ("resp", "body"):

            def build(x, place=place, mode=mode):
                sch = x if place == "root" else {"type": "object", "properties": {"f": x}}
                return _doc(**{mode: sch}, schemas={"M": m})

            assert openapi_diff.breaking_changes(build(_ref("M")), build(wrap)) == [], (place, mode)
            assert openapi_diff.breaking_changes(build(wrap), build(_ref("M"))) == [], (place, mode)


def test_allof_both_sides_response_removal_and_request_required():
    old = _doc(resp={"allOf": [_ref("M")]}, schemas={"M": _obj(["a", "b"])})
    new = _doc(resp={"allOf": [_ref("M")]}, schemas={"M": _obj(["a"])})
    assert any("b" in m for m in openapi_diff.breaking_changes(old, new))
    oldb = _doc(body={"allOf": [_ref("M")]}, schemas={"M": _obj(["a"])})
    newb = _doc(body={"allOf": [_ref("M")]}, schemas={"M": _obj(["a", "n"], ["n"])})
    assert any("n" in m and "wajib" in m for m in openapi_diff.breaking_changes(oldb, newb))


def test_allof_multi_member_inline_extra_removed():
    def build(extra):
        return _doc(
            resp={"allOf": [_ref("Base"), _obj(extra)]},
            schemas={"Base": _obj(["id"])},
        )

    msgs = openapi_diff.breaking_changes(build(["x", "y"]), build(["x"]))
    assert len(msgs) == 1 and "y" in msgs[0], msgs
    assert openapi_diff.breaking_changes(build(["x"]), build(["x", "y"])) == []


def test_allof_inside_oneof_member_pairs_correctly():
    def build(a_extra):
        return _doc(
            resp={
                "oneOf": [{"allOf": [_ref("A"), _obj(a_extra)]}, _ref("B")],
            },
            schemas={"A": _obj(["a"]), "B": _obj(["q"])},
        )

    msgs = openapi_diff.breaking_changes(build(["z"]), build([]))
    assert len(msgs) == 1 and "z" in msgs[0], msgs
