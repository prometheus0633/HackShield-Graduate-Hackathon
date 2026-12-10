import json

import pytest
from PIL import Image

from scripts.prepare_vehide import prepare


def test_via_duplicate_grouping_and_polygons(tmp_path):
    images = tmp_path / "images"
    images.mkdir()
    Image.new("RGB", (64, 64), "blue").save(images / "a.png")
    (images / "b.png").write_bytes((images / "a.png").read_bytes())
    record = {
        "regions": [
            {
                "shape_attributes": {
                    "name": "polygon",
                    "all_points_x": [0, 32, 0],
                    "all_points_y": [0, 0, 32],
                },
                "region_attributes": {"damage": "dent"},
            }
        ]
    }
    raw = {"a": {**record, "filename": "a.png"}, "b": {**record, "filename": "b.png"}}
    annotations = tmp_path / "annotations.json"
    annotations.write_text(json.dumps(raw))
    report = prepare(images, [annotations], tmp_path / "out", "damage", yolo=True)
    assert report["class_distribution"] == {"dent": 2}
    assert report["images"][0]["split"] == report["images"][1]["split"]
    assert report["duplicate_or_related_groups"] == 1
    raw["a"]["regions"][0]["shape_attributes"]["all_points_x"][1] = 100
    annotations.write_text(json.dumps(raw))
    with pytest.raises(ValueError, match="bounds"):
        prepare(images, [annotations], tmp_path / "bad", "damage")
