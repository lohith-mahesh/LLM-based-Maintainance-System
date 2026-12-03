import importlib.util
from pathlib import Path

import h5py
import numpy as np
import pyarrow.parquet as pq
import pytest

spec = importlib.util.spec_from_file_location("export_native", Path(__file__).parents[1] / "scripts/export_native.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_export_preserves_rows_without_hidden_labels(tmp_path):
    source, output = tmp_path / 'sample.h5', tmp_path / 'sample.parquet'
    with h5py.File(source, 'w') as f:
        f['A_var'] = np.array([b'unit', b'cycle', b'hs'])
        f['W_var'] = np.array([b'alt'])
        f['X_s_var'] = np.array([b'T24'])
        f['A_dev'] = [[1, 1, 1], [1, 1, 0], [1, 2, 0]]
        f['W_dev'] = [[100], [200], [300]]
        f['X_s_dev'] = [[12], [13], [14]]
        f['Y_dev'] = [[2], [1], [0]]
    assert module.export(source, output, 'dev', 2) == 3
    data = pq.read_table(output).to_pydict()
    assert data == {'source_row': [0, 1, 2], 'native_unit': [1., 1., 1.],
                    'native_cycle': [1., 1., 2.], 'op_alt': [100, 200, 300],
                    'measured_T24': [12, 13, 14]}
    with pytest.raises(FileExistsError):
        module.export(source, output, 'dev')
