"""Evaluate the three synthetic intervals against explicit observed evidence.

This intentionally uses no hidden fault state and produces no remaining-life
estimate. The interval is a fictional investigation instruction.
"""
from datetime import datetime
import json
import math
from pathlib import Path

from simulator.access import _utc

ROOT = Path(__file__).resolve().parents[1]
INTERVALS = {x['id']:x for x in json.loads((ROOT / 'documentation/maintenance_intervals.json').read_text())['intervals']}


def assess(interval_id, flights, cutoff):
    if interval_id not in INTERVALS:
        raise ValueError('unknown synthetic interval')
    moment = _utc(cutoff)
    if len(flights) != 2:
        return {'status':'insufficient_evidence', 'reason':'exactly two completed flight summaries are required'}
    if len({item.get('flight_id') for item in flights}) != 2 or any(not item.get('flight_id') for item in flights):
        return {'status':'insufficient_evidence', 'reason':'two distinct flight identifiers are required'}
    for flight in flights:
        completed = flight.get('completed_at')
        if not isinstance(completed, datetime) or _utc(completed) > moment:
            return {'status':'insufficient_evidence', 'reason':'flight completion must be known at the cutoff'}
        if flight.get('sample_count') != 24 or flight.get('timestamps_valid') is not True:
            return {'status':'insufficient_evidence', 'reason':'24 timestamp-validated samples per flight are required'}
        if flight.get('sensors_valid') is not True:
            return {'status':'insufficient_evidence', 'reason':'required sensor validity is not established'}
        if interval_id != 'INT-77-001' and (flight.get('reference_ood') is not False or flight.get('comparable') is not True):
            return {'status':'insufficient_evidence', 'reason':'reference support and comparable conditions must be established'}
    keys = {'INT-79-001':['mean_z_oil_pressure','mean_z_oil_supply'],
            'INT-77-001':['t30_missing_fraction'],
            'INT-76-001':['mean_abs_actuator_difference']}[interval_id]
    for flight in flights:
        if any(not isinstance(flight.get(key), (int,float)) or isinstance(flight[key], bool)
               or not math.isfinite(flight[key]) for key in keys):
            return {'status':'insufficient_evidence', 'reason':'one or more required measurements are missing'}
    if interval_id == 'INT-79-001':
        matched = all(f['mean_z_oil_pressure'] <= -2 and f['mean_z_oil_supply'] <= -1 for f in flights)
    elif interval_id == 'INT-77-001':
        if any(not 0 <= f['t30_missing_fraction'] <= 1 for f in flights):
            return {'status':'insufficient_evidence', 'reason':'missing fraction must be between zero and one'}
        matched = all(f['t30_missing_fraction'] >= 0.25 for f in flights)
    else:
        if any(f['mean_abs_actuator_difference'] < 0 for f in flights):
            return {'status':'insufficient_evidence', 'reason':'absolute discrepancy cannot be negative'}
        matched = all(f['mean_abs_actuator_difference'] >= 15 for f in flights)
    if not matched:
        return {'status':'not_applicable', 'reason':'the specified evidence does not meet the synthetic condition'}
    interval = INTERVALS[interval_id]
    return {'status':'applicable', 'interval_id':interval_id, 'value':interval['value'],
            'units':interval['units'], 'task_id':interval['task_id'],
            'section_id':interval['section_id'], 'revision':interval['revision'],
            'synthetic':True}
