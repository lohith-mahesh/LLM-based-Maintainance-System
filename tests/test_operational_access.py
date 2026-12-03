from datetime import datetime, timezone, timedelta
import pytest
from simulator.access import FleetAccess, ROOT


def test_operational_cutoff_and_ground_truth_exclusion():
    if not (ROOT / 'manifest.json').exists():
        pytest.skip('generated fleet not available')
    access = FleetAccess()
    engine = access.engine_lookup('ENG-001')
    assert engine['aircraft_id'] == 'AC-001'
    start = datetime(2022, 1, 1, tzinfo=timezone.utc)
    end = start + timedelta(hours=3)
    table = access.telemetry('ENG-001', start, end, end, ['timestamp', 'measured_T30'])
    assert table.num_rows == 24
    with pytest.raises(ValueError):
        access.telemetry('ENG-001', start, end, start + timedelta(hours=1), ['timestamp'])
    with pytest.raises(ValueError):
        access.telemetry('ENG-001', start, end, end, ['fault_id'])
    with pytest.raises(ValueError):
        access.telemetry('ENG-001', start, end, end, ['timestamp; DROP TABLE x'])
    assert access.flights('AC-001', start).num_rows == 0
    assert access.maintenance('ENG-001', start).num_rows == 0


def test_fleet_reference_is_bounded():
    if not (ROOT / 'manifest.json').exists():
        pytest.skip('generated fleet not available')
    access = FleetAccess()
    start = datetime(2022, 1, 1, tzinfo=timezone.utc)
    end = start + timedelta(days=3)
    result = access.fleet_reference('measured_T30', start, end, end, 25, 90).to_pylist()[0]
    assert result['samples'] > 0
    with pytest.raises(ValueError):
        access.fleet_reference('fault_id', start, end, end, 25, 90)
    with pytest.raises(ValueError):
        access.fleet_reference('measured_T30', start, end, start, 25, 90)


def test_engine_context_at_cutoff_counts_only_completed_flights():
    if not (ROOT / 'manifest.json').exists():
        pytest.skip('generated fleet not available')
    access = FleetAccess()
    start = datetime(2022, 1, 1, tzinfo=timezone.utc)
    before_end = access.engine_context_at('ENG-001', start + timedelta(minutes=60))
    after_end = access.engine_context_at('ENG-001', start + timedelta(hours=2))
    assert before_end['represented_completed_cycles'] == 0
    assert after_end['represented_completed_cycles'] == 1
    assert after_end['accumulated_cycles_at_cutoff'] == after_end['baseline_accumulated_cycles'] + 1
    assert after_end['age_years_at_cutoff'] > after_end['baseline_age_years']
    with pytest.raises(ValueError):
        access.engine_context_at('ENG-001', start - timedelta(seconds=1))


def test_high_resolution_window_is_cutoff_filtered():
    if not (ROOT / 'investigation_windows/manifest.json').exists():
        pytest.skip('generated windows not available')
    access = FleetAccess()
    future = datetime(2025, 1, 1, tzinfo=timezone.utc)
    windows = access.investigation_windows('ENG-001', future)
    assert len(windows) == 1
    window = windows[0]
    start = datetime.fromisoformat(window['start']).replace(tzinfo=timezone.utc)
    assert access.investigation_windows('ENG-001', start) == []
    with pytest.raises(ValueError):
        access.investigation_window('ENG-001', window['window_id'], start)
    result = access.investigation_window('ENG-001', window['window_id'], future)
    assert result.num_rows == 121
    assert set(result['sample_interval_seconds'].to_pylist()) == {10}
    assert set(result['provenance'].to_pylist()) == {'independent_synthetic_scenario'}
    assert 'fault_id' not in result.column_names
