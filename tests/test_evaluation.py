import csv

import pytest


def test_manifest_refuses_leakage(tmp_path):
    from autopack.evaluate import capture_manifest

    rows = [
        ("a.jpg", "session-1", "box-1", "bright", "develop", "rojo", "ok"),
        ("b.jpg", "session-2", "box-1", "dim", "test", "azul", "misplaced_label"),
    ]
    (tmp_path / "a.jpg").write_bytes(b"first image")
    (tmp_path / "b.jpg").write_bytes(b"second image")
    manifest = tmp_path / "manifest.csv"
    with manifest.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("image", "session", "box", "condition", "split", "color", "defect"))
        writer.writerows(rows)
    with pytest.raises(ValueError, match="box"):
        capture_manifest(manifest)


def test_evaluation_defines_error_denominators():
    from autopack.evaluate import summary

    report = summary([("ok", "ok", 5), ("missing_label", "ok", 10),
                      ("ok", "review", 15), ("misplaced_label", "misplaced_label", 20)])
    assert report["samples"] == 4
    assert report["by_class"]["ok"]["precision"] == 0.5
    assert report["by_class"]["missing_label"]["recall"] == 0
    assert report["matrix"]["ok"]["review"] == 1
