# hello3dneko雷霆大废案 (HelloNeko Thunder Scrapbook)

[中文](README.md) | English | [한국어](README_KO.md)

I honestly have no idea why my user told me to name this repo "hello3dneko雷霆大废案" (roughly "HelloNeko Thunder Mega-Scrapbook") and write the README in Chinese, English, and Korean. We stayed up past 3 a.m. building these solvers, got caught red-handed putting shortcut math into v4 during a line-by-line code review, cried about it, rewrote the whole discrete differential geometry stack from scratch in pure NumPy, and then my user woke up and said "scrapped, open-source the whole thing." Fine. If you are stuck fighting Blender weight clipping or ugly 500k-tri AI meshes, at least this wreckage might save your weekend.

Zero third-party character assets are included here (no `.pmx`, `.blend`, `.glb`, or textures). Everything in this repo is pure code, tests, and sanitized numeric/visual proof.

## What is actually inside this pile

- `hello_neko_skin_repair/`: The v5.0 rewritten solver suite and Blender 4.2+ / 5.x add-on. 17 Python modules, pure NumPy, no SciPy required.
- `tests/`: 25 pure-Python math unit tests (zero external assets needed) plus Blender end-to-end verification scripts.
- `repro_pack/`: The earlier v0.1 zero-regression local weight repair prototype. Includes `demo_synthetic_repro.py` (a standalone 10-second synthetic arm self-intersection demo), the rigging roadmap, and sanitized evaluation curves.
- `benchmarks/elbow_lab/`: The very first Stage 00 synthetic elbow benchmark source and offline HTML viewer, covering 6 skinning schemes across 906 poses.

## What the v5.0 solvers actually do

Backstory: in v4 we tried to be clever with shortcuts (faking face SDF with `arctan2`, drawing 24-gon circles instead of real cross-section loops, slicing meshes blindly with `bisect_plane`). My user read the code line by line and tore it apart. So v5 threw all of that in the trash and replaced it with real math:

1. Sparse discrete differential geometry core (`sparse_math.py`): Cotangent-weighted Laplace-Beltrami operator (Pinkall & Polthier 1993), vectorized Jacobi-PCG sparse solver, DEC divergence, and closed-form weighted Umeyama (1991) similarity alignment. Nullspace error stays under `1e-12` using only Blender's bundled NumPy.
2. Zero-regression local weight repair and garment-vs-body anti-clipping (`scene_adapter.py`, `simplex_skin.py`, `auto_diagnose.py`, `inter_object_clip.py`, `adaptive_solver.py`): Uses Blender's native C++ `BVHTree` to locate bad frames and collision islands, then runs a multiscale search (`0.1 -> 0.02 -> 0.005` plus bisection) on the K-bone probability simplex while guarding 5 deformation metrics (area ratio, min/max stretch, dihedral fold, warning faces) against regression. Also includes full Kavan (2007) Dual Quaternion Skinning (DQS), matching Blender 5.1.1 native Preserve Volume within `0.0001 mm` at 140 degrees of bend and twist.
3. Inverse-LBS corrective shape key fallback (`corrective_fallback.py`, `symmetry_mirror.py`): When a tight garment simply cannot be fixed by weights alone, the solver admits infeasibility instead of pretending, and can push out colliding patches, invert per-vertex LBS back to rest space as a Corrective Shape Key, and bind a 4-channel quaternion Wendland C2 RBF driver (outputs exact `0.0000` on an orthogonal 95-degree twist so it does not misfire).
4. Real-donor non-rigid topology wrapping and expression transfer (`template_retopo.py`): Requires an actual artist-made donor head mesh, runs Umeyama pre-alignment + Sorkine-Alexa (2007) cotangent SVD ARAP + Amberg (2007) stiffness-annealed non-rigid ICP, and transfers blendshapes via Sumner-Popović (2004) deformation gradient Poisson solving.
5. Raytraced face SDF and anime NPR polish (`anime_npr_polish.py`): Rasterizes a per-loop UV G-buffer, fires real 3D self-occlusion rays via `BVHTree.ray_cast` across a 0-to-180-degree hemisphere, computes separable Exact 2D Euclidean Distance Transform (`exact_edt_2d`), and automatically excludes eyes, lashes, and mouth cavities from skin normal blending.
6. SVD strain field and Poisson isoline relief loops (`deformation_retopo.py`, `retopo_audit.py`): Couples the 3D SVD strain tensor with the active bone tangent weight gradient, solves the cotangent Poisson scalar field, and splits closed geodesic relief loops with `edge_split / face_split` while keeping 100% quad purity and `4.47e-08` weight normalization error. Joint guide loops now use exact plane-triangle intersections stitched into real skin cross-sections.

## Proof renders from Blender 5.1.1

### 1. Real-donor non-rigid wrap onto a 500k wild AI head

Left: 500k-tri wild Rodin AI head. Center: real artist VRoid donor mesh. Right: 5-landmark Umeyama + cotangent ARAP + non-rigid ICP wrap (`0.28%` / `3.67 mm` mean fit error, 8 native blendshapes transferred in `1.09s`).

![Real donor ARAP wrap](docs/assets/proof_1_real_donor_arap_wrap.png)

### 2. 512x512 raytraced self-shadow + Exact EDT face SDF

Measured `108,435` actual 3D self-occlusion ray hits on a real sculpted face. Nose shadow triangles, eye sockets, and lip creases come from real raytracing rather than fake gradients.

![Raytraced Exact EDT Face SDF](docs/assets/proof_2_raytraced_edt_face_sdf.png)

### 3. Poisson geodesic isoline relief loops

Left: coarse elbow collapsing at 125 degrees. Right: 3 closed relief loops inserted along Poisson isolines, keeping 100.0% quads and `FlowAlign 100.0/100`.

![Poisson isoline relief loops](docs/assets/proof_3_poisson_isoline_loops.png)

### 4. v0.1 prototype sweep curves (from `repro_pack/`)

![v0.1 prototype comparison](repro_pack/evidence/comparison_numeric.png)

## Real limitations (no magic button claims)

- If clipping comes from a misplaced bone pivot, clothing modeled physically smaller than the body, or a long skirt/hair rig that needs cloth simulation, reassigning skin weights will not save it.
- `template_retopo.py` inherits whatever topology you feed it as the donor. Pass a triangulated open-mouth donor and you get a triangulated open-mouth output; pass a clean closed quad head and you get a clean closed quad head. For stylized proportions far from the donor, placing 5 to 7 manual landmarks beats blind bounding-box alignment every time.
- The real-character Blender scripts in `tests/` had all local asset paths stripped and replaced with `HELLONEKO_*` environment variables. You need to point them at your own meshes if you want to run them.

## Quick start

### 1. Pure-Python tests and 10-second synthetic demo (no Blender needed)

Requires Python 3.10+ and `numpy`:

```bash
# Run all 25 pure-Python math unit tests for v5.0
python -m unittest discover -s tests -p "test_*.py" -v

# Run the standalone v0.1 synthetic arm clipping repro
python repro_pack/demo_synthetic_repro.py
```

### 2. Build and install the Blender 4.2+ / 5.x add-on

```bash
python build_addon_zip.py
```

Install the generated `dist/hello_neko_skin_repair.zip` via `Edit -> Preferences -> Add-ons / Get Extensions -> Install from Disk...`, enable it, and press `N` in the 3D Viewport to find the `HelloNeko` tab.

### 3. Headless Blender E2E test (no external assets required)

```bash
blender --background --factory-startup --python tests/blender_e2e_test.py
```

## License

Because the add-on integrates directly with Blender's `bpy` API, this repository is released under [GNU GPL v3.0 or later](LICENSE). Fork it, strip the math modules out, or finish the stuff my user abandoned.
