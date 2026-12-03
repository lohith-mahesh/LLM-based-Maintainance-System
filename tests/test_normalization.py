import importlib.util
from pathlib import Path
import numpy as np

spec = importlib.util.spec_from_file_location('normalization', Path(__file__).parents[1] / 'scripts/normalization_experiment.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_healthy_regression_and_missing_or_out_of_distribution():
    rng = np.random.default_rng(42)
    x = rng.uniform(-1, 1, (100, 2))
    y = (5 + 2 * x[:, 0] - 3 * x[:, 1])[:, None]
    model = module.fit(x, y, degree=1)
    predicted, out = module.predict(model, x)
    np.testing.assert_allclose(predicted, y, atol=1e-12)
    assert not out.any()
    pred, out = module.predict(model, np.array([[10., 0.], [np.nan, 0.]]))
    assert out.tolist() == [True, True]
    assert np.isnan(pred[1, 0])
