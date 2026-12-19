import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import bulk_tool as bt  # noqa: E402


def make_files(folder: Path, names):
    for n in names:
        (folder / n).write_text("x")


def test_sequential_plan_uses_natural_order(tmp_path):
    make_files(tmp_path, ["img10.jpg", "img2.jpg", "img1.jpg"])
    files = bt.list_files(tmp_path)
    plan = bt.plan_renames(files, bt.RenameOptions(seq="trip", digits=2))
    assert [(s.name, d.name) for s, d in plan] == [
        ("img1.jpg", "trip_01.jpg"),
        ("img2.jpg", "trip_02.jpg"),
        ("img10.jpg", "trip_03.jpg"),
    ]


def test_replace_and_lower(tmp_path):
    make_files(tmp_path, ["My Photo.JPG"])
    plan = bt.plan_renames(bt.list_files(tmp_path), bt.RenameOptions(underscores=True, lower=True))
    assert plan[0][1].name == "my_photo.jpg"


def test_rename_then_undo_restores_names(tmp_path):
    make_files(tmp_path, ["a.txt", "b.txt"])
    plan = bt.plan_renames(bt.list_files(tmp_path), bt.RenameOptions(seq="doc"))
    bt.apply_renames(plan, tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir() if not p.name.startswith(".")) == ["doc_001.txt", "doc_002.txt"]
    assert bt.undo_last(tmp_path) == 2
    assert sorted(p.name for p in tmp_path.iterdir() if not p.name.startswith(".")) == ["a.txt", "b.txt"]


def test_refuses_to_overwrite_existing_file(tmp_path):
    make_files(tmp_path, ["a.txt", "keep.txt"])
    opts = bt.RenameOptions(replace=("a", "keep"))
    with pytest.raises(ValueError, match="already exists"):
        bt.plan_renames([tmp_path / "a.txt"], opts)


def test_duplicate_targets_rejected(tmp_path):
    make_files(tmp_path, ["a b.txt", "a  b.txt"])  # both become a_b.txt
    with pytest.raises(ValueError, match="same name"):
        bt.plan_renames(bt.list_files(tmp_path), bt.RenameOptions(underscores=True))


def test_target_size_keeps_aspect_and_never_upscales():
    assert bt.target_size(4000, 3000, width=1000) == (1000, 750)
    assert bt.target_size(4000, 3000, width=1000, height=500) == (667, 500)  # fit inside box
    assert bt.target_size(800, 600, width=2000) == (800, 600)               # no upscale by default
    assert bt.target_size(800, 600, width=2000, upscale=True) == (2000, 1500)
    assert bt.target_size(1000, 500, percent=50) == (500, 250)


def test_resize_command_creates_smaller_webp(tmp_path):
    Image.new("RGB", (2000, 1000), "red").save(tmp_path / "big.png")
    rc = bt.main(["resize", str(tmp_path), "--width", "500", "--format", "webp"])
    assert rc == 0
    out = tmp_path / "resized" / "big.webp"
    assert out.exists()
    with Image.open(out) as im:
        assert im.size == (500, 250)
    assert (tmp_path / "big.png").exists()  # original untouched
