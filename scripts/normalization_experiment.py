"""Fit and evaluate an offline healthy-reference model on separate NASA units.

The hs label is used only for reference selection and evaluation. These models are
research outputs, not yet suitable as historical online baselines.
"""
import json
from pathlib import Path

import h5py
import numpy as np

SOURCE = Path('data/raw/N-CMAPSS_DS02-006.h5')
OUTPUT = Path('evaluation/ground_truth/normalization_experiment.json')
TRAIN_UNITS = (2, 5, 10, 16)
TEST_UNITS = (18, 20)


def design(x, degree):
    terms = [np.ones(len(x))] + [x[:, i] for i in range(x.shape[1])]
    if degree == 2:
        terms += [x[:, i] * x[:, j] for i in range(x.shape[1]) for j in range(i, x.shape[1])]
    return np.column_stack(terms)


def fit(x, y, degree):
    mean = x.mean(axis=0)
    scale = x.std(axis=0)
    scale[scale < 1e-12] = 1.0
    matrix = design((x - mean) / scale, degree)
    coefficients, _, rank, _ = np.linalg.lstsq(matrix, y, rcond=None)
    if rank < matrix.shape[1]:
        raise ValueError('reference design matrix is rank deficient')
    return {'mean': mean, 'scale': scale, 'coefficients': coefficients, 'degree': degree,
            'minimum': x.min(axis=0), 'maximum': x.max(axis=0)}


def predict(model, x):
    x = np.asarray(x, dtype=float)
    valid = np.isfinite(x).all(axis=1)
    ood = (~valid) | np.any((x < model['minimum']) | (x > model['maximum']), axis=1)
    result = np.full((len(x), model['coefficients'].shape[1]), np.nan)
    result[valid] = design((x[valid] - model['mean']) / model['scale'], model['degree']) @ model['coefficients']
    return result, ood


def experiment(source=SOURCE):
    with h5py.File(source, 'r') as hdf:
        aux = hdf['A_dev'][::100]
        x = hdf['W_dev'][::100]
        y = hdf['X_s_dev'][::100]
        var = [s.decode('utf-8') for s in hdf['X_s_var'][:]]
        op_var = [s.decode('utf-8') for s in hdf['W_var'][:]]
    healthy_early = (aux[:, 3] == 1) & (aux[:, 1] <= 10)
    train = healthy_early & np.isin(aux[:, 0], TRAIN_UNITS)
    test = healthy_early & np.isin(aux[:, 0], TEST_UNITS)
    x_train, y_train = x[train], y[train]
    x_test, y_test = x[test], y[test]
    if len(x_train) < 100 or len(x_test) < 100:
        raise ValueError('insufficient healthy reference samples')
    result = {'training_units': TRAIN_UNITS, 'test_units': TEST_UNITS, 'maximum_cycle': 10,
              'sample_stride': 100, 'training_rows': len(x_train), 'test_rows': len(x_test),
              'operating_variables': op_var, 'measured_variables': var,
              'limitations': 'Offline experiment; hs is hidden and used only to select reference and evaluation data. Reference sigma is global, not conditional. No calendar availability model is established.',
              'models': {}}
    baseline = np.sqrt(np.mean((y_test - y_train.mean(axis=0)) ** 2, axis=0))
    result['constant_rmse'] = baseline.tolist()
    for degree in (1, 2):
        model = fit(x_train, y_train, degree)
        predicted, ood = predict(model, x_test)
        residual = y_test - predicted
        ref_residual = y_train - predict(model, x_train)[0]
        result['models'][str(degree)] = {
            'rmse': np.sqrt(np.mean(residual ** 2, axis=0)).tolist(),
            'out_of_distribution_rows': int(ood.sum()),
            'reference_residual_std': ref_residual.std(axis=0).tolist(),
            **{k: v.tolist() if isinstance(v, np.ndarray) else v for k, v in model.items()}}
    return result


def main():
    result = experiment()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n')
    print(f"Wrote {OUTPUT}; train={result['training_rows']}, test={result['test_rows']}")


if __name__ == '__main__':
    main()
