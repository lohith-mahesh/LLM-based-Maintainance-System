import importlib.util
from pathlib import Path

import h5py
import numpy as np
import pytest

spec = importlib.util.spec_from_file_location("inspect_hdf5", Path(__file__).parents[1] / "scripts/inspect_hdf5.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_chunked_statistics_and_names(tmp_path):
    path = tmp_path / "sample.h5"
    with h5py.File(path, "w") as f:
        f.create_dataset("X", data=np.array([[1., np.nan], [2., 4.], [3., 5.]]))
        f.create_dataset("X_var", data=np.array([b"N1", b"T30"]))
    info = module.inspect(path, chunk_rows=2)
    assert info["datasets"]["X"]["finite_count"] == [3, 2]
    assert info["datasets"]["X"]["nonfinite_count"] == [0, 1]
    assert info["datasets"]["X"]["min"] == [1., 4.]
    assert info["datasets"]["X"]["max"] == [3., 5.]
    assert info["datasets"]["X_var"]["values"] == ["N1", "T30"]
    assert len(info["sha256"]) == 64


def test_invalid_chunk_size(tmp_path):
    with pytest.raises(ValueError):
        module.inspect(tmp_path / "unused", 0)
