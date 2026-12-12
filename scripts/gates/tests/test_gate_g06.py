from scripts.gates import g06_secret_defaults


def test_g06_secret_default_in_code_and_compose(tree):
    tree("backend/estate/x.py", 'import os\nA = os.environ.get("APP_TOKEN_SECRET", "dev")\n'
         'B = os.getenv("DB_NAME", "x")\nC = os.environ.get("PORTAL_OTP_PEPPER", "")\n')
    tree("backend/old.py", 'import os\nK = os.environ.get("WA_KEY", "abc")\n')
    tree("deploy/compose.x.yml", "x: ${JWT_SECRET:-changeme}\ny: ${JWT_SECRET:-}\nz: ${DEMO_MODE:-false}\n")
    r = g06_secret_defaults.check(tree.root)
    assert {(v.path, v.line) for v in r.blocking} == {("backend/estate/x.py", 2), ("deploy/compose.x.yml", 1)}
    assert r.ratchet == {"backend/old.py": 1}


def test_g06_setdefault_and_none_default(tree):
    tree("backend/estate/y.py", 'import os\nos.environ.setdefault("API_KEY", "k")\nZ = os.environ.get("API_KEY", None)\n')
    r = g06_secret_defaults.check(tree.root)
    assert [v.line for v in r.blocking] == [2]
