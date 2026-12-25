import os
import hashlib
import importlib.util
import struct
from pathlib import Path
from types import SimpleNamespace

import numpy as np


def read_source_module(work_dir):
    path = Path(work_dir) / "source.py"
    spec = importlib.util.spec_from_file_location("danica_pmx_source", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def patch_pmx_weights(source_path, output_path, weights, expected_sha256=None, work_dir=None):
    source_path = Path(source_path)
    output_path = Path(output_path)
    if source_path.resolve() == output_path.resolve():
        raise ValueError("Refusing to overwrite the source PMX")
    if output_path.exists():
        raise FileExistsError(output_path)

    original_bytes = source_path.read_bytes()
    source_sha256 = hashlib.sha256(original_bytes).hexdigest()
    if expected_sha256 is not None and source_sha256 != expected_sha256:
        raise ValueError(f"Source SHA-256 mismatch: {source_sha256}")

    source_module = read_source_module(
        work_dir or Path(os.environ.get("HELLONEKO_DANICA_WORK", "./danica_work")),
    )
    layout_reader = source_module.Reader(source_path)
    if layout_reader.take(4) != b"PMX ":
        raise ValueError("Not a PMX file")
    layout_reader.one("f")
    header_size = layout_reader.one("B")
    enc, uv, _vs, _ts, _ms, bs, _ss, _rs = layout_reader.take(header_size)
    layout_reader.enc = ["utf-16-le", "utf-8"][enc]
    for _ in range(4):
        layout_reader.txt()
    vertex_count = layout_reader.count()

    target = np.asarray(weights, dtype=float)
    if target.shape != (vertex_count, 4):
        raise ValueError(f"Expected weights shape {(vertex_count, 4)}, got {target.shape}")
    if not np.isfinite(target).all() or target.min() < -1e-7:
        raise ValueError("Weights must be finite and non-negative")
    if np.abs(target.sum(axis=1) - 1).max() > 1e-5:
        raise ValueError("Vertex weights must sum to one")

    mutable_ranges = []
    operations = []
    for vertex in range(vertex_count):
        layout_reader.take(12)
        layout_reader.take(20 + 16 * uv)
        weight_type = layout_reader.one("B")
        offset = None
        weight_range = None
        if weight_type == 0:
            layout_reader.take(bs)
        elif weight_type in (1, 3):
            layout_reader.take(2 * bs)
            offset = layout_reader.pos
            layout_reader.take(4)
            weight_range = (offset, 4)
            if weight_type == 3:
                layout_reader.take(36)
        elif weight_type in (2, 4):
            layout_reader.take(4 * bs)
            offset = layout_reader.pos
            layout_reader.take(16)
            weight_range = (offset, 16)
        else:
            raise ValueError(f"Unsupported PMX weight type {weight_type} at vertex {vertex}")
        layout_reader.take(4)
        operations.append((weight_type, offset))
        if weight_range is not None:
            mutable_ranges.append(weight_range)

    patched = bytearray(original_bytes)
    for vertex, (weight_type, offset) in enumerate(operations):
        if weight_type == 0:
            continue
        if weight_type in (1, 3):
            struct.pack_into("<f", patched, offset, float(target[vertex, 0]))
        else:
            struct.pack_into("<4f", patched, offset, *(float(v) for v in target[vertex]))

    output_path.write_bytes(patched)
    try:
        original = source_module.Reader(source_path).read()
        restored = source_module.Reader(output_path).read()
        if not np.array_equal(restored.I, original.I):
            raise ValueError("Patched PMX changed bone indices")
        if not np.allclose(restored.W, target, atol=2e-6, rtol=0):
            raise ValueError("Patched PMX weights do not round-trip")
        output_bytes = output_path.read_bytes()
    except Exception:
        output_path.unlink(missing_ok=True)
        raise

    changed_bytes = sum(before != after for before, after in zip(original_bytes, output_bytes))
    return SimpleNamespace(
        path=output_path,
        source_sha256=source_sha256,
        output_sha256=hashlib.sha256(output_bytes).hexdigest(),
        bytes_changed=changed_bytes,
        mutable_ranges=mutable_ranges,
    )
