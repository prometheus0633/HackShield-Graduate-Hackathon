"""Inspect local VIA polygons and produce leakage-aware manifests/optional YOLO labels.

Does not download, train, move, copy or modify original images or annotations.
"""

import argparse
import hashlib
import json
import random
from collections import Counter
from pathlib import Path

import imagehash
from PIL import Image, ImageOps


def prepare(images, annotations, output, label_key, seed=42, groups=None, yolo=False):
    images = images.resolve()
    records = {}
    for path in annotations:
        raw = json.loads(path.read_text())
        raw = raw.get("_via_img_metadata", raw)
        if not isinstance(raw, dict) or not all(
            isinstance(v, dict) and "filename" in v and "regions" in v for v in raw.values()
        ):
            raise ValueError(
                "Expected VIA filename/regions records; inspect the actual JSON first."
            )
        for value in raw.values():
            name = value["filename"]
            if name in records and records[name] != value:
                raise ValueError(f"Conflicting annotation copies: {name}")
            records[name] = value
    grouping = json.loads(groups.read_text()) if groups else {}
    items, classes = [], Counter()
    for name, record in sorted(records.items()):
        path = (images / name).resolve()
        if not path.is_relative_to(images) or not path.is_file():
            raise ValueError(f"Missing image or unsafe path: {name}")
        with Image.open(path) as image:
            width, height = image.size
            # VIA coordinates describe original pixels, not an EXIF-rotated raster.
            phash = imagehash.phash(ImageOps.exif_transpose(image).convert("RGB"))
        polygons = []
        regions = record["regions"]
        if isinstance(regions, dict):
            regions = list(regions.values())
        for region in regions:
            shape = region["shape_attributes"]
            if shape.get("name") != "polygon":
                raise ValueError("Only VIA polygons are supported; no guessed box conversion.")
            xs, ys = shape["all_points_x"], shape["all_points_y"]
            if len(xs) != len(ys) or len(xs) < 3:
                raise ValueError(f"Invalid polygon: {name}")
            coords = []
            for x, y in zip(xs, ys, strict=True):
                if not isinstance(x, int | float) or not isinstance(y, int | float):
                    raise ValueError("Coordinates must be numeric")
                if not 0 <= x <= width or not 0 <= y <= height:
                    raise ValueError(f"Polygon outside image bounds: {name}")
                coords.extend([x / width, y / height])
            area = (
                abs(
                    sum(
                        xs[i] * ys[(i + 1) % len(xs)] - xs[(i + 1) % len(xs)] * ys[i]
                        for i in range(len(xs))
                    )
                )
                / 2
            )
            if area == 0:
                raise ValueError(f"Degenerate polygon: {name}")
            label = region["region_attributes"].get(label_key)
            if not isinstance(label, str) or not label.strip():
                raise ValueError(
                    f"Missing class attribute {label_key!r}; inspect region_attributes."
                )
            classes[label] += 1
            polygons.append({"label": label, "normalized_polygon": coords})
        items.append(
            {
                "filename": name,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "phash": str(phash),
                "width": width,
                "height": height,
                "polygons": polygons,
            }
        )
    if not items:
        raise ValueError("No annotated images")
    # Union exact/near duplicate images and explicitly supplied related-image groups.
    # O(n^2), intended for inspection/subsets; ~14k photos can take time on CPU.
    parents = list(range(len(items)))

    def find(i):
        while parents[i] != i:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i

    hashes = [imagehash.hex_to_hash(item["phash"]) for item in items]
    for i, item in enumerate(items):
        for j in range(i):
            related = grouping.get(item["filename"]) is not None and grouping.get(
                item["filename"]
            ) == grouping.get(items[j]["filename"])
            if item["sha256"] == items[j]["sha256"] or hashes[i] - hashes[j] <= 4 or related:
                parents[find(i)] = find(j)
    roots = sorted({find(i) for i in range(len(items))})
    random.Random(seed).shuffle(roots)
    assignments = {
        root: (
            "train" if i < 0.8 * len(roots) else "validation" if i < 0.9 * len(roots) else "test"
        )
        for i, root in enumerate(roots)
    }
    # For tiny fixtures explicitly reserve held-out groups where possible.
    if len(roots) >= 3:
        assignments[roots[-1]], assignments[roots[-2]] = "test", "validation"
    class_ids = {label: i for i, label in enumerate(sorted(classes))}
    output.mkdir(parents=True, exist_ok=True)
    for i, item in enumerate(items):
        item["split"] = assignments[find(i)]
        item["group"] = find(i)
        if yolo:
            label_dir = output / "labels" / item["split"]
            label_dir.mkdir(parents=True, exist_ok=True)
            # Avoid filename collisions across folders; manifest records label path.
            label_path = label_dir / (
                hashlib.sha256(item["filename"].encode()).hexdigest()[:20] + ".txt"
            )
            label_path.write_text(
                "\n".join(
                    str(class_ids[p["label"]])
                    + " "
                    + " ".join(f"{v:.8f}" for v in p["normalized_polygon"])
                    for p in item["polygons"]
                )
                + "\n"
            )
            item["label_path"] = str(label_path.resolve())
    report = {
        "format": "VIA polygon",
        "seed": seed,
        "image_root": str(images),
        "class_ids": class_ids,
        "class_distribution": dict(classes),
        "split_distribution": dict(Counter(i["split"] for i in items)),
        "duplicate_or_related_groups": len(roots),
        "limitations": [
            "Near-duplicate pHash grouping is heuristic; review manifests.",
            "Provide related-image group mapping to prevent same-vehicle leakage.",
            "No detector training or fraud labels are produced.",
        ],
        "images": items,
    }
    (output / "manifest.json").write_text(json.dumps(report, indent=2))
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--images", type=Path, required=True)
    parser.add_argument("--annotations", type=Path, nargs="+", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--label-key", required=True, help="Actual region_attributes class key")
    parser.add_argument("--groups", type=Path, help="JSON filename -> vehicle/session group")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--yolo-segmentation", action="store_true")
    args = parser.parse_args()
    report = prepare(
        args.images,
        args.annotations,
        args.output,
        args.label_key,
        args.seed,
        args.groups,
        args.yolo_segmentation,
    )
    print(json.dumps({k: v for k, v in report.items() if k != "images"}, indent=2))


if __name__ == "__main__":
    main()
