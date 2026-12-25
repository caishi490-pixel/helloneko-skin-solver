import os
import json
import shutil
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from make_reference_anchored_blind import camera_for, load_font
from repair import load_danica, local_collision_pairs, skin

WORK = Path(os.environ.get("HELLONEKO_DANICA_WORK", "./danica_work"))
V8_DIR = Path("results_minimal_weight_v8_checkpointed")
PKG = V8_DIR / "review_package"


def render_panel_colored(vertices, faces, camera, size=(620, 430), highlight_face_ids=(), highlight_rgb=(220, 30, 30)):
    view, right, up, center, scale = camera
    image = np.full((size[1], size[0], 3), 246, dtype=np.uint8)
    depth = np.full((size[1], size[0]), -1e30)
    light = view * 0.75 + up * 0.35 + right * 0.2
    light /= np.linalg.norm(light)
    hl = set(int(x) for x in highlight_face_ids)
    for local in range(len(faces)):
        face_id = int(context_ids[local])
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
        if face_id in hl:
            color = np.clip(np.array(highlight_rgb, dtype=float) * (0.72 + 0.28 * shade), 0, 255).astype(np.uint8)
        else:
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


context_ids = None


def main():
    global context_ids
    out_dir = PKG / "visual_review"
    out_dir.mkdir(exist_ok=False)
    clean_dir = out_dir / "clean_grey_no_red"
    collision_dir = out_dir / "collision_evidence_red_faces"
    clean_dir.mkdir()
    collision_dir.mkdir()

    data = load_danica(WORK)
    with np.load("results_quality_zero_training/candidate.npz") as z:
        w_v5 = z["weights"].copy()
    with np.load(V8_DIR / "candidate.npz") as z:
        w_v8 = z["weights"].copy()

    seed_vertices = np.unique(data.F[data.focus])
    context_ids = np.flatnonzero(np.isin(data.F, seed_vertices).any(axis=1))
    faces = data.F[context_ids]
    tw = data.tw / np.linalg.norm(data.tw)
    ax = data.ax / np.linalg.norm(data.ax)
    cross = np.cross(ax, tw)
    cross /= np.linalg.norm(cross)
    views = [ax, cross * 0.75 + ax * 0.35]

    b_v8 = {(c["flex"], c["twist"]): c for c in json.loads((V8_DIR / "independent_validation/blender_full_363.json").read_text(encoding="utf-8"))["cases"]}
    o_v8 = {(c["flex"], c["twist"]): c for c in json.loads(Path("results_pullback_probe/original_blender_full_363.json").read_text(encoding="utf-8"))["cases"]}

    poses = [(66.5, -33.5), (120, 45), (120, -45), (104.5, -45), (90, 45)]
    f_label = load_font(30, True)
    f_head = load_font(22, True)
    f_note = load_font(18)

    records = []
    for idx, (flex, twist) in enumerate(poses, 1):
        w_map = {"Original (R)": data.W, "V5": w_v5, "V8": w_v8}
        v_map = {name: skin(data, w, flex, twist) for name, w in w_map.items()}
        pairs_map = {name: local_collision_pairs(data, v) for name, v in v_map.items()}
        cameras = [camera_for(v_map["Original (R)"], view, faces, tw, ax, (620, 430)) for view in views]

        key_int = (flex, twist)
        blender_check = None
        if key_int in b_v8 and all(float(x).is_integer() for x in key_int):
            assert len(pairs_map["Original (R)"]) == o_v8[key_int]["local_pairs"], (key_int, len(pairs_map["Original (R)"]), o_v8[key_int]["local_pairs"])
            assert len(pairs_map["V8"]) == b_v8[key_int]["local_pairs"]
            blender_check = {
                "matches_blender_full_363_local_pairs": True,
                "blender_original_local_pairs": o_v8[key_int]["local_pairs"],
                "blender_original_full_mesh_pairs": o_v8[key_int]["full_pairs"],
                "blender_v8_local_pairs": b_v8[key_int]["local_pairs"],
                "blender_v8_full_mesh_pairs": b_v8[key_int]["full_pairs"],
            }

        clean_img = Image.new("RGB", (1240, 1580), "white")
        red_img = Image.new("RGB", (1240, 1580), "white")
        dc = ImageDraw.Draw(clean_img)
        dr = ImageDraw.Draw(red_img)

        header1 = f"Pose {idx}: flex {flex:g} deg, twist {twist:+g} deg | CLEAN GREY (no collision overlay) - same camera on all rows"
        header2 = f"Pose {idx}: flex {flex:g} deg, twist {twist:+g} deg | COLLISION EVIDENCE - red faces = intersecting face pairs in local test"
        dc.text((24, 10), header1, font=f_head, fill=(25, 25, 25))
        dc.text((24, 38), "Identities labeled openly for modeler review (NOT a blind test). Views 1 & 2 identical across all images of this pose.", font=f_note, fill=(70, 70, 70))
        dr.text((24, 10), header2, font=f_head, fill=(25, 25, 25))
        dr.text((24, 38), "Red faces come from segment-triangle intersection test on elbow candidate faces (local_collision_pairs). Same fixed camera.", font=f_note, fill=(70, 70, 70))

        for r, (label, v) in enumerate(v_map.items()):
            y = 80 + r * 500
            npairs = len(pairs_map[label])
            hl = sorted({fid for pair in pairs_map[label] for fid in pair})
            for canvas, drw, sub, is_red in [
                (clean_img, dc, f"{label}  |  grey only, local intersecting pairs = {npairs}", False),
                (red_img, dr, f"{label}  |  local intersecting pairs = {npairs}, red faces = {len(hl)}", True),
            ]:
                drw.rectangle((0, y, 1240, y + 46), fill=(232, 232, 232) if not is_red else (248, 228, 228))
                drw.text((24, y + 5), sub, font=f_label, fill=(160, 20, 20) if (is_red and npairs > 0) else (25, 25, 25))
                p0 = render_panel_colored(v, faces, cameras[0], (620, 430), hl if is_red else ())
                p1 = render_panel_colored(v, faces, cameras[1], (620, 430), hl if is_red else ())
                canvas.paste(p0, (0, y + 50))
                canvas.paste(p1, (620, y + 50))

        tag = f"pose{idx:02d}_flex{flex:g}_twist{twist:+g}".replace(".", "p").replace("+", "p")
        clean_path = clean_dir / f"{tag}_clean.png"
        red_path = collision_dir / f"{tag}_collision_red.png"
        clean_img.save(clean_path)
        red_img.save(red_path)
        records.append({
            "pose_index": idx,
            "flex": flex,
            "twist": twist,
            "local_intersecting_pairs": {k: len(v) for k, v in pairs_map.items()},
            "local_intersecting_pair_lists": {k: v for k, v in pairs_map.items()},
            "blender_363_crosscheck": blender_check,
            "clean_image": str(clean_path.resolve()),
            "collision_image": str(red_path.resolve()),
        })

    blind_ref_dst = out_dir / "reference_anchored_blind_images_v8_vs_v5"
    blind_ref_dst.mkdir()
    for p in sorted((V8_DIR / "review_reference_anchored_vs_v5/images").glob("case_*.png")):
        shutil.copy2(p, blind_ref_dst / p.name)
    shutil.copy2(V8_DIR / "review_reference_anchored_vs_v5/REFERENCE_ANCHORED_BLIND_REPORT.md", blind_ref_dst / "REFERENCE_ANCHORED_BLIND_REPORT.md")

    blind3_dst = out_dir / "three_way_blind_images_original_v5_pullback"
    blind3_dst.mkdir()
    src3 = Path("results_pullback_probe/review_blind_three_way")
    for p in sorted((src3 / "images").glob("pair_*.png")):
        shutil.copy2(p, blind3_dst / p.name)
    shutil.copy2(src3 / "THREE_WAY_BLIND_REVIEW_REPORT.md", blind3_dst / "THREE_WAY_BLIND_REVIEW_REPORT.md")

    (out_dir / "visual_review_manifest.json").write_text(json.dumps({
        "scope": "Modeler review visuals. Clean grey images have no red overlays; collision images color exact local intersecting face pairs red. Same camera within each pose across both modes.",
        "context_face_count": int(len(context_ids)),
        "candidate_focus_face_count": int(len(data.focus)),
        "poses": records,
        "blind_review_image_copies": {
            "reference_anchored_v8_vs_v5": str(blind_ref_dst.resolve()),
            "three_way_original_v5_pullback": str(blind3_dst.resolve()),
        },
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps([{"pose": [r["flex"], r["twist"]], "pairs": r["local_intersecting_pairs"], "blender_check": r["blender_363_crosscheck"]} for r in records], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
