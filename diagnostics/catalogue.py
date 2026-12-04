"""Validate the executable, declarative diagnostic catalogue."""
import hashlib
import json
import math
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]


def load_rules():
    return json.loads((ROOT/'diagnostics/rules.json').read_text())['rules']


def validate_catalogue(rules, telemetry_schema=None):
    schema=json.loads((ROOT/'engineering/schemas/diagnostic_rule.schema.json').read_text())
    validator=Draft202012Validator(schema,format_checker=FormatChecker())
    if len(rules)!=100 or len({r['rule_id'] for r in rules})!=100:
        raise ValueError('catalogue must contain exactly 100 unique rules')
    if telemetry_schema is None:
        telemetry_schema=pq.read_schema(ROOT/'data/processed/fleet_v1/telemetry/ENG-001.parquet').names
    section_records=[json.loads(line) for line in (ROOT/'documentation/sections.jsonl').read_text().splitlines()]
    sections={item['section_id'] for item in section_records}
    sensor_units={item['name']:item['units'] for item in json.loads((ROOT/'engineering/sensors.json').read_text())['items']}
    tasks={x['id'] for x in json.loads((ROOT/'engineering/maintenance_tasks.json').read_text())['items']}
    components={c['id'] for s in json.loads((ROOT/'engineering/components.json').read_text())['systems'] for c in s['components']}
    signatures=set()
    from diagnostics.expressions import render
    for rule in rules:
        validator.validate(rule)
        if not set(rule['input_signals']) <= set(telemetry_schema): raise ValueError(f"unknown input {rule['rule_id']}")
        if not set(rule['manual_sections']) <= sections or not set(rule['maintenance_tasks']) <= tasks or not set(rule['component_ids']) <= components:
            raise ValueError(f"invalid engineering reference {rule['rule_id']}")
        for section_id in rule['manual_sections']:
            if not any(item['section_id']==section_id and item['effective_date'] <= rule['effective_from'][:10]
                       and item['applicability']['engine_model']==rule['applicability']['engine_model'] for item in section_records):
                raise ValueError(f"manual unavailable when rule becomes effective: {rule['rule_id']}")
        if set(rule['required_derived_features']) != {name for name in rule['input_signals'] if name.startswith('z_')}:
            raise ValueError('derived feature dependencies do not match the expression')
        expected = render(rule['condition'],rule['scope'],rule['persistence'],rule['reference_support'])
        if rule['expression'] != expected: raise ValueError(f"expression mismatch {rule['rule_id']}")
        defined={x for test in rule['condition']['all'] for x in (test['signal'],test.get('other')) if x}
        if defined != set(rule['input_signals']): raise ValueError(f"dependency mismatch {rule['rule_id']}")
        for test in rule['condition']['all']:
            metric=test['metric']; signal=test['signal']
            if not math.isfinite(test['threshold']): raise ValueError('nonfinite threshold')
            if metric in ('absolute','trend') and (not signal.startswith('z_') or test['operator']!='>'):
                raise ValueError('invalid standardized residual condition')
            if metric=='difference':
                if test['operator']!='>' or not signal.startswith('measured_') or not test.get('other','').startswith('measured_'):
                    raise ValueError('invalid difference condition')
                if sensor_units[signal.removeprefix('measured_')] != sensor_units[test['other'].removeprefix('measured_')]:
                    raise ValueError('difference operands have incompatible units')
            if metric in ('missing_fraction','true_fraction') and (test['operator']!='>=' or not 0 <= test['threshold'] <= 1):
                raise ValueError('invalid fraction condition')
            if metric=='stuck' and (test['operator']!='<=' or test['threshold']<0):
                raise ValueError('invalid stuck condition')
            if test['metric'] in ('difference','stuck') and 'other' not in test: raise ValueError('second signal required')
            if test['metric']=='stuck' and 'minimum_other_range' not in test: raise ValueError('demand range required')
            if rule['scope']=='sample' and test['metric'] not in ('absolute','difference'): raise ValueError('invalid sample metric')
            if rule['scope']=='flight' and test['metric']=='trend' and rule['persistence']['consecutive_flights']!=1: raise ValueError('invalid trend persistence')
        digest=hashlib.sha256(json.dumps({k:v for k,v in rule.items() if k!='fingerprint'},sort_keys=True,separators=(',',':')).encode()).hexdigest()
        if digest != rule['fingerprint']: raise ValueError(f"fingerprint mismatch {rule['rule_id']}")
        signature=json.dumps({'scope':rule['scope'],'condition':rule['condition'],'persistence':rule['persistence']},sort_keys=True)
        if signature in signatures: raise ValueError('duplicate rule expression')
        signatures.add(signature)
    return len(rules)
