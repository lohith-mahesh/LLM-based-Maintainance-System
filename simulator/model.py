"""Bounded phenomenological fault effects for the synthetic fleet.

Native channels are adjusted in units of healthy-reference residual standard
 deviations. Synthetic channel effects use their catalogue units. Coefficients
are illustrative, not measured aircraft limits.
"""
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SYNTHETIC = {
    'oil_pressure': ('psi', 65., 12., 20., 110.),
    'oil_temperature': ('degC', 85., 14., 35., 180.),
    'oil_quantity': ('percent', 82., 0., 0., 100.),
    'oil_filter_dp': ('psi', 3., 1., 0., 35.),
    'oil_supply': ('relative', 1., 0.12, 0.05, 1.5),
    'oil_scavenge': ('relative', 1., 0.08, 0.05, 1.5),
    'fuel_pressure': ('psi', 120., 45., 10., 260.),
    'fuel_filter_dp': ('psi', 4., 2., 0., 45.),
    'fuel_command': ('relative', 0.30, 0.70, 0., 1.5),
    'fuel_feedback': ('relative', 0.30, 0.70, 0., 1.5),
    'fan_vibration': ('relative', 0.25, 0.35, 0., 5.),
    'core_vibration': ('relative', 0.25, 0.40, 0., 5.),
    'bearing_temperature': ('degC', 65., 45., 20., 220.),
    'bleed_pressure': ('psi', 30., 70., 0., 200.),
    'bleed_temperature': ('degC', 180., 180., 30., 500.),
    'bleed_command': ('percent', 20., 45., 0., 100.),
    'bleed_feedback': ('percent', 20., 45., 0., 100.),
    'actuator_command': ('percent', 10., 70., 0., 100.),
    'actuator_feedback': ('percent', 10., 70., 0., 100.),
}

# Native effects are scaled by healthy residual standard deviation. Each tuple
# maps a mechanism to two or more observable effects at unit severity.
EFFECTS = [
 {'Nf':-5,'Wf':4,'T50':3}, {'Nf':-4,'P21':-5,'Wf':2},
 {'fan_vibration':1.4,'Nf':-1}, {'fan_vibration':0.7,'P21':-4,'Wf':2},
 {'T24':5,'P24':-4,'Wf':3}, {'P24':-6,'T24':2,'Nf':-2},
 {'P24':-4,'T24':4,'Wf':4}, {'T30':7,'Ps30':-5,'Wf':5},
 {'Ps30':-7,'T30':2,'Wf':3}, {'Ps30':-4,'T30':5,'Wf':6},
 {'actuator_feedback':-20,'Ps30':-4,'T30':3}, {'core_vibration':0.8,'Ps30':-4,'T30':3},
 {'T48':7,'T50':5,'Wf':4}, {'P40':-5,'T48':3,'Wf':2},
 {'T48':9,'bleed_temperature':20,'Wf':2}, {'T48':7,'P40':-4,'Wf':4},
 {'T50':7,'Nf':-4,'Wf':4}, {'P50':-6,'T50':4,'Nf':-2},
 {'T50':6,'Nf':-5,'P50':-3}, {'T48':6,'core_vibration':0.4,'Wf':3},
 {'T50':6,'Wf':7,'fuel_pressure':-4}, {'T48':8,'bearing_temperature':5,'core_vibration':0.25},
 {'fuel_filter_dp':15,'fuel_pressure':-22,'Wf':-2}, {'fuel_pressure':-35,'Wf':-4,'fuel_feedback':-0.12},
 {'fuel_feedback':0.20,'Wf':6,'T50':4}, {'fuel_feedback':-0.16,'Wf':-4,'fuel_pressure':-8},
 {'oil_filter_dp':12,'oil_supply':-0.32,'oil_pressure':-12}, {'oil_pressure':-24,'oil_supply':-0.4,'oil_temperature':8},
 {'oil_quantity':-35,'oil_pressure':-8,'oil_supply':-0.2}, {'oil_quantity':-20,'oil_pressure':-16,'oil_temperature':7},
 {'oil_temperature':28,'bearing_temperature':10,'oil_pressure':-4}, {'oil_scavenge':-0.5,'oil_temperature':18,'oil_quantity':-8},
 {'oil_pressure':-24,'oil_supply':-0.2,'oil_temperature':5}, {'core_vibration':1.0,'bearing_temperature':18,'oil_temperature':8},
 {'oil_supply':-0.28,'bearing_temperature':24,'core_vibration':0.6}, {'bearing_temperature':28,'core_vibration':0.7,'oil_temperature':12},
 {'core_vibration':1.2,'fan_vibration':0.35,'bearing_temperature':12}, {'core_vibration':1.3,'oil_temperature':10,'oil_filter_dp':4},
 {'oil_quantity':-18,'oil_pressure':-9,'bleed_pressure':-8}, {'bleed_pressure':-22,'bleed_feedback':8,'Ps30':-3},
 {'bleed_feedback':-22,'bleed_pressure':-16,'T30':3}, {'bleed_pressure':-30,'bleed_temperature':-12,'Ps30':-2},
 {'actuator_feedback':-24,'Ps30':-3,'T30':2}, {'actuator_feedback':18,'Nf':-3,'Wf':3},
 {'T30':10}, {'Ps30':-10}, {'Nc':10}, {'T30':0}, {'P24':0}, {'fan_vibration':1.4},
]
COMPONENTS = [3,3,4,3,6,6,6,8,8,8,9,8,13,13,14,13,15,15,15,11,10,10,29,27,28,28,19,18,17,25,20,21,22,23,23,23,24,26,25,31,31,32,35,36,38,37,39,38,37,40]
ABRUPT = {11,12,20,22,25,33,37,40,41,42,44,45,47,49,50}
INTERMITTENT = {26,43,48}


def fault_definitions():
    catalogue = json.loads((ROOT / 'engineering/fault_catalogue.json').read_text())['faults']
    result = []
    for index, item in enumerate(catalogue):
        number = index + 1
        category = 'instrumentation' if number >= 45 else 'physical'
        mode = 'intermittent' if number in INTERMITTENT else ('abrupt' if number in ABRUPT else 'progressive')
        result.append({**item, 'component_id': f'CMP-{COMPONENTS[index]:03d}',
                       'category': category, 'mode': mode, 'effects': EFFECTS[index],
                       'task_id': f'TASK-{COMPONENTS[index]:03d}',
                       'initiating_condition': 'scenario-specific onset cycle',
                       'latent_state': f'severity of {item["id"]}',
                       'severity_range': [0.0, 1.0],
                       'primary_effect': next(iter(EFFECTS[index])),
                       'secondary_effects': list(EFFECTS[index])[1:],
                       'operating_dependency': '0.6 + 0.4 * normalized demand for physical faults',
                       'progression': '35-cycle ramp' if mode == 'progressive' else
                                      ('three-cycle intermittent gating' if mode == 'intermittent' else 'step'),
                       'maintenance_response': 'remaining fraction by outcome, with gradual recurrence',
                       'interaction': 'bounded additive physical effects, with delayed oil-to-bearing propagation',
                       'observability': 'illustrative observable effects overlap between multiple mechanisms',
                       'assumption': 'Phenomenological demonstration coefficient, not a certified limit.'})
    return result


def severity_curve(cycles, onset, mode, strength, intervention=None):
    age = np.maximum(np.asarray(cycles, dtype=float) - onset, 0.)
    if mode == 'progressive':
        value = np.minimum(strength, age * strength / 35.)
    elif mode == 'intermittent':
        value = strength * ((np.asarray(cycles) // 3) % 3 == 0)
    else:
        value = np.full_like(age, strength)
    value = np.where(np.asarray(cycles) >= onset, value, 0.)
    if intervention is not None:
        cycle, remaining = intervention
        post_age = np.maximum(np.asarray(cycles) - cycle, 0.)
        value = np.where(np.asarray(cycles) > cycle,
                         np.minimum(strength, value * remaining + post_age * strength / 180.), value)
        if mode == 'intermittent':
            value = np.where((np.asarray(cycles) // 3) % 3 == 0, value, 0.)
    return np.clip(value, 0., 1.)


def physical_response(base, severities, definitions, scales, load, lag_step=1):
    """Apply bounded simultaneous effects, then a delayed oil-to-bearing path."""
    values = {key: np.asarray(value, dtype=float).copy() for key, value in base.items()}
    for fault in definitions:
        if fault['category'] == 'instrumentation':
            continue
        severity = severities.get(fault['id'])
        if severity is None:
            continue
        for key, coefficient in fault['effects'].items():
            scale = scales.get(key, 1.0)
            values[key] += severity * coefficient * scale * (0.6 + 0.4 * load)
    # Samples are ordered in time and the causal kernel uses only past samples.
    oil_loss = np.maximum(0., base['oil_supply'] - values['oil_supply'])
    if not isinstance(lag_step, int) or lag_step < 1:
        raise ValueError('lag_step must be a positive integer')
    if lag_step == 1:
        lagged = np.convolve(oil_loss, np.array([0.5, 0.3, 0.2]), mode='full')[:len(oil_loss)]
    else:
        padded = np.pad(oil_loss, (2 * lag_step, 0))
        lagged = (0.5 * oil_loss + 0.3 * padded[lag_step:lag_step + len(oil_loss)]
                  + 0.2 * padded[:len(oil_loss)])
    values['bearing_temperature'] += 25. * lagged
    values['core_vibration'] += 0.6 * lagged
    for key, (_, _, _, minimum, maximum) in SYNTHETIC.items():
        values[key] = np.clip(values[key], minimum, maximum)
    return values, lagged


def observe(physical, severities, scales, dropout_period=4, dropout_width=1):
    """Apply instrument failures after physical response, preserving state separation."""
    if not isinstance(dropout_period, int) or not isinstance(dropout_width, int) or not 1 <= dropout_width <= dropout_period:
        raise ValueError('invalid dropout timing')
    measured = {key: value.copy() for key, value in physical.items()}
    for fid, signal, factor in [('F045','T30',10.), ('F046','Ps30',-10.),
                                ('F047','Nc',10.), ('F050','fan_vibration',1.4)]:
        if fid in severities:
            measured[signal] += factor * scales.get(signal, 1.) * severities[fid]
    if 'F048' in severities:
        missing = (severities['F048'] > 0) & (np.arange(len(measured['T30'])) % dropout_period < dropout_width)
        measured['T30'][missing] = np.nan
    if 'F049' in severities:
        active = severities['F049'] > 0
        # Latch a new reading on each transition into the stuck state.
        starts = np.flatnonzero(active & ~np.r_[False, active[:-1]])
        ends = np.flatnonzero(active & ~np.r_[active[1:], False]) + 1
        for start, end in zip(starts, ends):
            measured['P24'][start:end] = measured['P24'][start]
    return measured
