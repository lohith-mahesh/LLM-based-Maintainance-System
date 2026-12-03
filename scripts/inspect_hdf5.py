"""Inspect an HDF5 dataset in bounded chunks, retaining metadata and numeric summaries."""
import argparse
import hashlib
import json
from pathlib import Path

import h5py
import numpy as np


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inspect(path, chunk_rows=65536):
    if chunk_rows < 1:
        raise ValueError("chunk_rows must be positive")
    result = {"file": Path(path).name, "bytes": Path(path).stat().st_size,
              "sha256": sha256(path), "datasets": {}}
    with h5py.File(path, "r") as hdf:
        def visit(name, obj):
            if not isinstance(obj, h5py.Dataset):
                return
            item = {"shape": list(obj.shape), "dtype": str(obj.dtype)}
            result["datasets"][name] = item
            if obj.dtype.kind in "SOu" and obj.size <= 1000:
                item["values"] = [x.decode("utf-8", errors="replace") if isinstance(x, bytes) else str(x)
                                  for x in np.asarray(obj).reshape(-1)]
            elif obj.dtype.kind in "fiu" and len(obj.shape) == 2:
                count = np.zeros(obj.shape[1], dtype=np.int64)
                missing = np.zeros(obj.shape[1], dtype=np.int64)
                minimum = np.full(obj.shape[1], np.inf)
                maximum = np.full(obj.shape[1], -np.inf)
                for start in range(0, obj.shape[0], chunk_rows):
                    values = np.asarray(obj[start:start + chunk_rows], dtype=np.float64)
                    valid = np.isfinite(values)
                    count += valid.sum(axis=0)
                    missing += (~valid).sum(axis=0)
                    minimum = np.minimum(minimum, np.where(valid, values, np.inf).min(axis=0))
                    maximum = np.maximum(maximum, np.where(valid, values, -np.inf).max(axis=0))
                item["finite_count"] = count.tolist()
                item["nonfinite_count"] = missing.tolist()
                item["min"] = [float(v) if np.isfinite(v) else None for v in minimum]
                item["max"] = [float(v) if np.isfinite(v) else None for v in maximum]
        hdf.visititems(visit)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("file", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--chunk-rows", type=int, default=65536)
    args = parser.parse_args()
    result = inspect(args.file, args.chunk_rows)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
