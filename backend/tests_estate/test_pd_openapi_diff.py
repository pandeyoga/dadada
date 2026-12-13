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
