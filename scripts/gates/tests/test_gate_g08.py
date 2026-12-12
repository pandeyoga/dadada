from scripts.gates import g08_no_raw_body_set


def test_g08_raw_body(tree):
    tree("backend/estate/api/m_v1.py",
         "from fastapi import APIRouter\nrouter = APIRouter()\n@router.post('/x')\n"
         "async def h(body: dict):\n    return body\n"
         "@router.post('/y')\nasync def g(body: In):\n    await svc.patch(1, body.model_dump())\n")
    tree("backend/routers/o_router.py",
         "@router.put('/z')\nasync def z(payload: dict):\n    await db.t.update_one({}, {'$set': payload})\n"
         "    await db.t.insert_one({**payload})\n    await db.t.update_one({}, {'$set': payload.dict()})\n")
    r = g08_no_raw_body_set.check(tree.root)
    assert sorted(v.line for v in r.blocking) == [4, 8] and r.ratchet == {"backend/routers/o_router.py": 3}


def test_g08_request_json_and_safe_handler(tree):
    tree("backend/estate/api/n_v1.py",
         "@router.post('/a')\nasync def a(request: Request):\n    return await request.json()\n"
         "@router.post('/b')\nasync def b(body: In):\n    return body.model_dump()\n")
    r = g08_no_raw_body_set.check(tree.root)
    assert [v.line for v in r.blocking] == [3]


def test_g08_dump_only_body_params_and_write_calls(tree):
    tree("backend/estate/api/w_v1.py",
         "@router.post('/a')\nasync def a(body: In, user=Depends(cu)):\n"
         "    await service.create(repo, body.model_dump())\n"      # 3 ok: not a write call
         "    await audit.log(user.dict())\n"                        # 4 ok: dependency
         "    await repo.insert(body.model_dump(), session=s)\n"     # 5 flagged
         "    await coll.insert_one(body.model_dump())\n"            # 6 flagged
         "    await repo.insert(user.model_dump())\n")               # 7 ok: dependency
    r = g08_no_raw_body_set.check(tree.root)
    assert [v.line for v in r.blocking] == [5, 6]
