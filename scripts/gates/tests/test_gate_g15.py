from scripts.gates import g15_prototype_quarantine


def test_g15_useproto_count_and_live_quarantine(tree):
    tree("frontend/src/prototype/surfaces/a/A.js", "useProto(s=>s)\nuseProto(s=>s.x)\n")
    tree("frontend/src/prototype/services/useStore.js", "export function useProto(selector) {}\n")
    tree("frontend/src/prototype/services/live/bills.js", "import { useProto } from '../useStore';\n")
    r = g15_prototype_quarantine.check(tree.root)
    assert r.ratchet == {"frontend/src/prototype/surfaces/a/A.js": 2}
    assert [v.path for v in r.blocking] == ["frontend/src/prototype/services/live/bills.js"]


def test_g15_live_clean_and_absent_dir(tree):
    assert g15_prototype_quarantine.check(tree.root).blocking == []
    tree("frontend/src/prototype/services/live/ok.js", "import { api } from '../api';\n")
    assert g15_prototype_quarantine.check(tree.root).blocking == []
    tree(
        "frontend/src/prototype/services/live/bad.js",
        "const f = require('../fixtures');\nimport x from '../demo/seed';\n",
    )
    assert len(g15_prototype_quarantine.check(tree.root).blocking) == 2
