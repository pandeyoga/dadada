from scripts.gates import g14_file_size


def test_g14_scans_given_root(tree):
    tree("backend/big.py", "x = 1\n" * 801)
    assert g14_file_size.check(tree.root).blocking  # COMPLIANCE_ROOT dipakai, tidak lagi /app


def test_g14_clean_root_passes(tree):
    tree("backend/small.py", "x = 1\n")
    assert g14_file_size.check(tree.root).blocking == []
