import os
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from repair import (
    deformation_metrics,
    load_danica,
    local_collision_pairs,
    quality_regression,
    skin,
)


def load_font(size, bold=False):
    try:
        return ImageFont.truetype("arialbd.ttf" if bold else "arial.ttf", size)
    except OSError:
        return ImageFont.load_default()


def camera_for(vertices, view, faces, tw, ax, size=(620, 430)):
    view = np.asarray(view, float)
    view /= np.linalg.norm(view)
    right = tw - np.dot(tw, view) * view
    if np.linalg.norm(right) < 1e-6:
        right = ax - np.dot(ax, view) * view
    right /= np.linalg.norm(right)
    up = np.cross(view, right)
    up /= np.linalg.norm(up)
    p = vertices[faces].reshape(-1, 3)
    xy = np.stack((p @ right, p @ up), axis=-1)
    scale = min(
        (size[0] - 70) / (xy[:, 0].max() - xy[:, 0].min()),
        (size[1] - 70) / (xy[:, 1].max() - xy[:, 1].min()),
    )
    center = 0.5 * (xy.min(axis=0) + xy.max(axis=0))
    return view, right, up, center, scale


def render_panel(vertices, faces, camera, size=(620, 430)):
    view, right, up, center, scale = camera
    image = np.full((size[1], size[0], 3), 246, dtype=np.uint8)
    depth = np.full((size[1], size[0]), -1e30)
    light = view * 0.75 + up * 0.35 + right * 0.2
    light /= np.linalg.norm(light)
    for local in range(len(faces)):
        world = vertices[faces[local]]
        projected = np.stack((world @ right, world @ up), axis=-1) - center
        points = np.column_stack((projected[:, 0] * scale + size[0] / 2, size[1] / 2 - projected[:, 1] * scale))
        zz = world @ view
        x0 = max(0, int(np.floor(points[:, 0].min())))
        x1 = min(size[0] - 1, int(np.ceil(points[:, 0].max())))
        y0 = max(0, int(np.floor(points[:, 1].min())))
        y1 = min(size[1] - 1, int(np.ceil(points[:, 1].max())))
        if x1 < x0 or y1 < y0:
            continue
        (ax_, ay), (bx, by), (cx, cy) = points
        den = (by - cy) * (ax_ - cx) + (cx - bx) * (ay - cy)
        if abs(den) < 1e-8:
            continue
        yy, xx = np.mgrid[y0:y1 + 1, x0:x1 + 1]
        xx = xx + 0.5
        yy = yy + 0.5
        w0 = ((by - cy) * (xx - cx) + (cx - bx) * (yy - cy)) / den
        w1 = ((cy - ay) * (xx - cx) + (ax_ - cx) * (yy - cy)) / den
        w2 = 1 - w0 - w1
        z = w0 * zz[0] + w1 * zz[1] + w2 * zz[2]
        sl = np.s_[y0:y1 + 1, x0:x1 + 1]
        mask = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6) & (z > depth[sl])
        if not mask.any():
            continue
        normal = np.cross(world[1] - world[0], world[2] - world[0])
        normal /= max(np.linalg.norm(normal), 1e-12)
        shade = 0.38 + 0.62 * abs(float(normal @ light))
        color = np.clip(np.array((190, 190, 190)) * shade, 0, 255).astype(np.uint8)
        target = image[sl]
        target[mask] = color
        image[sl] = target
        dv = depth[sl]
        dv[mask] = z[mask]
    mask = depth > -1e20
    for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        edge = mask & ~np.roll(mask, (dy, dx), (0, 1))
        image[edge] = (45, 45, 45)
    return Image.fromarray(image)


def main():
    base = Path("results_minimal_weight_v8_checkpointed/review_reference_anchored_vs_v5")
    images_dir = base / "images"
    organizer = base / "organizer_only"
    images_dir.mkdir(parents=True, exist_ok=False)
    organizer.mkdir(parents=True, exist_ok=False)

    data = load_danica(Path(os.environ.get("HELLONEKO_DANICA_WORK", "./danica_work")))
    with np.load("results_quality_zero_training/candidate.npz") as archive:
        weights_v5 = archive["weights"].copy()
    with np.load("results_minimal_weight_v8_checkpointed/candidate.npz") as archive:
        weights_v8 = archive["weights"].copy()
        region = archive["region"].copy()

    seed_vertices = np.unique(data.F[data.focus])
    context = np.flatnonzero(np.isin(data.F, seed_vertices).any(axis=1))
    faces = data.F[context]
    tw = data.tw / np.linalg.norm(data.tw)
    ax = data.ax / np.linalg.norm(data.ax)
    cross = np.cross(ax, tw)
    cross /= np.linalg.norm(cross)
    views = [ax, cross * 0.75 + ax * 0.35]

    poses = [
        (73, -45),
        (88.5, -30),
        (90, 45),
        (104.5, -45),
        (120, -45),
        (120, 45),
        (66.5, -33.5),
        (97.5, 27.5),
    ]

    seed = 2026122309
    rng = np.random.default_rng(seed)
    case_order = rng.permutation(len(poses))
    x_slot_identities = ["v8"] * 4 + ["v5"] * 4
    rng.shuffle(x_slot_identities)
    x_is_v8_count = 0
    mapping = []
    extra_pose_checks = []
    identity_weights = {"original": data.W, "v5": weights_v5, "v8": weights_v8}
    f_head = load_font(24, True)
    f_note = load_font(18)
    f_label = load_font(32, True)
    f_ref_label = load_font(28, True)

    for position, pose_index in enumerate(case_order):
        case_id = position + 1
        flex, twist_angle = poses[pose_index]
        pose_extra_check = None
        if pose_index >= 6:
            vertices_v8 = skin(data, weights_v8, flex, twist_angle)
            baseline = skin(data, data.W, flex, twist_angle)
            collisions = len(local_collision_pairs(data, vertices_v8))
            ref = deformation_metrics(data, baseline)
            cur = deformation_metrics(data, vertices_v8)
            reg = quality_regression(ref, cur)
            assert collisions == 0 and all(value == 0 for value in reg.values()), (flex, twist_angle, collisions, reg)
            pose_extra_check = {
                "flex": flex,
                "twist": twist_angle,
                "v8_local_collisions": collisions,
                "v8_quality_regressions": reg,
                "original_local_collisions": len(local_collision_pairs(data, baseline)),
            }
            extra_pose_checks.append(pose_extra_check)

        x_identity = x_slot_identities[pose_index]
        pair_order = ["v8", "v5"] if x_identity == "v8" else ["v5", "v8"]
        if pair_order[0] == "v8":
            x_is_v8_count += 1
        slots = {"X": pair_order[0], "Y": pair_order[1]}

        canvas = Image.new("RGB", (1240, 1700), "white")
        draw = ImageDraw.Draw(canvas)
        draw.text((24, 10), f"Case {case_id}: flex {flex:g} deg, twist {twist_angle:+g} deg", font=f_head, fill=(25, 25, 25))
        draw.text((24, 42), "R is the reference. X and Y are two anonymous weight schemes. Same model, pose, views and lighting.", font=f_note, fill=(70, 70, 70))

        rows = [("R (reference)", "original"), ("X", slots["X"]), ("Y", slots["Y"])]
        r_vertices = skin(data, data.W, flex, twist_angle)
        cameras = [camera_for(r_vertices, view, faces, tw, ax, (620, 430)) for view in views]
        for j, (label, identity) in enumerate(rows):
            y = 76 + j * 536
            draw.rectangle((0, y, 1240, y + 46), fill=(232, 232, 232) if label != "R (reference)" else (215, 226, 238))
            font = f_ref_label if label.startswith("R") else f_label
            draw.text((24, y + 4), label, font=font, fill=(20, 20, 20))
            vertices = r_vertices if identity == "original" else skin(data, identity_weights[identity], flex, twist_angle)
            canvas.paste(render_panel(vertices, faces, cameras[0], (620, 430)), (0, y + 50))
            canvas.paste(render_panel(vertices, faces, cameras[1], (620, 430)), (620, y + 50))

        path = images_dir / f"case_{case_id:02d}.png"
        canvas.save(path)
        mapping.append({
            "case": case_id,
            "flex": flex,
            "twist": twist_angle,
            "R": "original",
            "X": slots["X"],
            "Y": slots["Y"],
            "image": str(path.resolve()),
        })

    assert x_is_v8_count == 4
    (organizer / "blind_mapping.json").write_text(
        json.dumps({
            "seed": seed,
            "reference_identity": "original",
            "candidate_identities": ["v5", "v8"],
            "v8_in_X_count": x_is_v8_count,
            "mapping": sorted(mapping, key=lambda item: item["case"]),
            "extra_pose_numeric_precheck": extra_pose_checks,
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print("generated", len(mapping), "reference-anchored images; V8 in X count =", x_is_v8_count)
    print("extra pose prechecks", json.dumps(extra_pose_checks, ensure_ascii=False))


if __name__ == "__main__":
    main()
