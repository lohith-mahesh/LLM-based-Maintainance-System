"""Write versioned contracts for generated records and future integration."""
import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / 'engineering/schemas'
FLEET = ROOT / 'data/processed/fleet_v1'


def column_type(field):
    t = field.type
    if pa.types.is_timestamp(t):
        return {'type':['string', 'null'], 'format':'date-time', 'description':'UTC. Parquet stores timezone-naive values interpreted as UTC.'}
    if pa.types.is_boolean(t):
        return {'type':['boolean', 'null']}
    if pa.types.is_integer(t):
        return {'type':['integer', 'null']}
    if pa.types.is_floating(t):
        return {'type':['number', 'null'], 'description':'Parquet floating point; NaN represents missing or undefined values.'}
    return {'type':['string', 'null']}


def parquet_contract(path, name):
    schema = pq.read_schema(path)
    return {'$schema':'https://json-schema.org/draft/2020-12/schema', '$id':f'urn:engine:{name}:1.0',
            'title':name, 'type':'object', 'required':schema.names,
            'properties':{field.name:column_type(field) for field in schema},
            'additionalProperties':False,
            'x-storage':'Parquet; numerical NaN values require conversion to null before JSON serialization.'}


def main():
    DEST.mkdir(exist_ok=True)
    for name, path in [('flight',FLEET/'flights.parquet'),('telemetry',FLEET/'telemetry/ENG-001.parquet'),
                       ('maintenance_record',FLEET/'maintenance.parquet'),
                       ('evaluation_fault_state',ROOT/'evaluation/ground_truth/fleet_v1/fault_states.parquet')]:
        (DEST / f'{name}.schema.json').write_text(json.dumps(parquet_contract(path, name), indent=2) + '\n')
    catalogue_types = {
      'sensor_definition': {'id':'string', 'name':'string', 'units':'string', 'provenance':'string', 'normalization':'boolean', 'sampling_seconds':'integer'},
      'maintenance_task': {'id':'string', 'component_id':'string', 'name':'string', 'intervention':'string', 'applicability':'string'},
      'fault_definition': {'id':'string', 'name':'string', 'component_id':'string', 'category':'string', 'mode':'string', 'effects':'object', 'task_id':'string', 'assumption':'string'},
      'data_provenance': {'schema_version':'string', 'dataset':'string', 'source_type':'string', 'source_url':'string', 'size_bytes':'integer', 'sha256':'string'}
    }
    for name, fields in catalogue_types.items():
        contract = {'$schema':'https://json-schema.org/draft/2020-12/schema',
                    '$id':f'urn:engine:{name}:1.0', 'title':name, 'type':'object',
                    'required':list(fields), 'properties':{key:{'type':value} for key, value in fields.items()}}
        (DEST / f'{name}.schema.json').write_text(json.dumps(contract, indent=2) + '\n')
    window_path = FLEET / 'investigation_windows/ENG-001.parquet'
    if window_path.exists():
        (DEST / 'investigation_window_sample.schema.json').write_text(
            json.dumps(parquet_contract(window_path, 'investigation_window_sample'), indent=2) + '\n')
    summary_fields = {
        'flight_id': {'type':'string'}, 'completed_at': {'type':'string','format':'date-time'},
        'sample_count': {'const':24}, 'timestamps_valid': {'const':True},
        'sensors_valid': {'const':True}, 'reference_ood': {'type':'boolean'},
        'comparable': {'type':'boolean'}, 'mean_z_oil_pressure': {'type':'number'},
        'mean_z_oil_supply': {'type':'number'}, 't30_missing_fraction': {'type':'number','minimum':0,'maximum':1},
        'mean_abs_actuator_difference': {'type':'number','minimum':0}}
    summary_schema = {'$schema':'https://json-schema.org/draft/2020-12/schema',
        '$id':'urn:engine:interval-flight-summary:1.0', 'type':'object',
        'required':['flight_id','completed_at','sample_count','timestamps_valid','sensors_valid'],
        'properties':summary_fields, 'additionalProperties':False,
        'description':'Sensor validity means correct channel identity and data-quality checks, not that missing observations exist. Required values vary by interval.'}
    (DEST / 'interval_flight_summary.schema.json').write_text(json.dumps(summary_schema, indent=2) + '\n')
    future = {
      'manual_section':['document_id','section_id','revision','applicability','content','cross_references'],
      'diagnostic_rule':['rule_id','rule_version','mathematical_condition','required_signals','applicability','threshold','persistence','category','tier','manual_references'],
      'diagnostic_event':['event_id','engine_id','flight_id','rule_id','trigger_time','observed_evidence','category','tier','status'],
      'incident':['incident_id','engine_id','diagnostic_event_ids','start_time','end_time','investigation_status'],
      'investigation':['investigation_id','incident_id','assessment','hypotheses','supporting_evidence','contradictory_evidence','missing_evidence','recommendations','uncertainties','citations'],
      'citation':['evidence_id','source_type','source_location','supported_claim']}
    for name, fields in future.items():
        array_fields = {'cross_references','required_signals','manual_references','diagnostic_event_ids',
                        'hypotheses','supporting_evidence','contradictory_evidence','missing_evidence',
                        'recommendations','uncertainties','citations'}
        properties = {field: ({'type':'array','items':{}} if field in array_fields else {}) for field in fields}
        contract = {'$schema':'https://json-schema.org/draft/2020-12/schema',
                    '$id':f'urn:engine:future:{name}:1.0', 'title':name,
                    'type':'object', 'required':fields, 'properties':properties,
                    'x-status':'provisional interface; functionality not yet implemented'}
        (DEST / f'future_{name}.schema.json').write_text(json.dumps(contract, indent=2) + '\n')
    data = {'schema_version':'1.0', 'status':'provisional_interfaces', 'entities':future}
    (DEST / 'future_contract_fields.json').write_text(json.dumps(data, indent=2) + '\n')
    print('Wrote record, catalogue, and provisional future contracts')


if __name__ == '__main__':
    main()
