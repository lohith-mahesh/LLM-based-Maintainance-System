import numpy as np
import pytest
from simulator.model import SYNTHETIC, fault_definitions, observe, physical_response, severity_curve


def fixture_state():
    definitions = fault_definitions()
    native = {key for fault in definitions for key in fault['effects'] if key not in SYNTHETIC}
    n = 48
    base = {key: np.linspace(20., 21., n) for key in native}
    for key, (_, intercept, slope, _, _) in SYNTHETIC.items():
        base[key] = intercept + slope * np.linspace(0.3, 0.8, n)
    return definitions, base, {key: 1. for key in native}


@pytest.mark.parametrize('index', range(50))
def test_isolated_fault_activation_bounds_and_maintenance(index):
    definitions, base, scales = fixture_state()
    fault = definitions[index]
    load = np.full(48, 0.7)
    cycle = np.arange(48)
    healthy, healthy_lag = physical_response(base, {}, definitions, scales, load)
    severity = severity_curve(cycle, 5, fault['mode'], 0.8)
    affected, lag = physical_response(base, {fault['id']: severity}, definitions, scales, load)
    measured = observe(affected, {fault['id']: severity}, scales)
    baseline = observe(healthy, {}, scales)
    key = next(iter(fault['effects']))
    np.testing.assert_allclose(measured[key][:5], baseline[key][:5])
    if fault['id'] == 'F048':
        assert np.isnan(measured['T30'][5:]).any()
    else:
        assert np.any(np.abs(measured[key][5:] - baseline[key][5:]) > 1e-8)
    if fault['id'] not in ('F048', 'F049'):
        active = np.flatnonzero(severity > 0)
        for sensor, coefficient in fault['effects'].items():
            difference = measured[sensor][active] - baseline[sensor][active]
            assert np.any(difference * coefficient > 0), (fault['id'], sensor)
    for sensor, (_, _, _, minimum, maximum) in SYNTHETIC.items():
        assert np.all((affected[sensor] >= minimum) & (affected[sensor] <= maximum))
    if fault['category'] == 'instrumentation':
        for sensor in base:
            np.testing.assert_array_equal(affected[sensor], healthy[sensor])
        np.testing.assert_array_equal(lag, healthy_lag)
    if fault['mode'] != 'intermittent':
        restored = severity_curve(cycle, 5, fault['mode'], 0.8, (25, 0.08))
        unchanged = severity_curve(cycle, 5, fault['mode'], 0.8, (25, 1.0))
        assert restored[26] < unchanged[26]
        assert severity[4] == 0
        assert np.max(severity) <= 0.8


def test_causal_oil_loss_and_concurrent_faults():
    definitions, base, scales = fixture_state()
    load = np.full(48, 0.7)
    single, lag = physical_response(base, {'F028':np.full(48, 0.8)}, definitions, scales, load)
    concurrent, _ = physical_response(base, {'F028':np.full(48, 0.8), 'F034':np.full(48, 0.8)}, definitions, scales, load)
    assert lag[-1] > lag[0] > 0
    assert single['bearing_temperature'][-1] > base['bearing_temperature'][-1]
    assert concurrent['core_vibration'][-1] > single['core_vibration'][-1]


def test_intermittent_restoration_preserves_inactive_periods():
    cycles = np.arange(50)
    curve = severity_curve(cycles, 2, 'intermittent', 0.8, (20, 0.08))
    assert np.all(curve[(cycles > 20) & ((cycles // 3) % 3 != 0)] == 0)
    assert np.any(curve[(cycles > 20) & ((cycles // 3) % 3 == 0)] > 0)


def test_catalogue_matches_executable_model_and_has_distinct_effects():
    import json
    from pathlib import Path
    root = Path(__file__).parents[1]
    catalogue = json.loads((root / 'engineering/fault_models.json').read_text())['items']
    definitions = fault_definitions()
    assert catalogue == definitions
    assert len(definitions) == 50
    assert len({json.dumps(fault['effects'], sort_keys=True) for fault in definitions}) == 50
    tasks = {item['id'] for item in json.loads((root / 'engineering/maintenance_tasks.json').read_text())['items']}
    assert {fault['task_id'] for fault in definitions} <= tasks


def test_causal_taps_preserve_time_spacing_at_ten_second_cadence():
    definitions, base, scales = fixture_state()
    # A step in oil-pump degradation at five minutes is followed by the
    # original 0, 5 and 10-minute lag weights in the finer simulation.
    for name in base:
        base[name] = np.full(121, base[name][0])
    severity=np.zeros(121)
    severity[30:] = 0.8
    _,lag=physical_response(base, {'F028':severity}, definitions, scales, np.full(121,0.7),lag_step=30)
    assert lag[29] == 0
    assert 0 < lag[30] == pytest.approx(lag[59])
    assert lag[60] > lag[59]
    assert lag[90] > lag[89]
    assert lag[90] == pytest.approx(lag[120])
