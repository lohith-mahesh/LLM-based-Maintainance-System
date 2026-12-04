"""Create versioned, typed diagnostic rules from observable model signals."""
import hashlib
import json
from collections import defaultdict
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from diagnostics.expressions import render


def load(path): return json.loads((ROOT/path).read_text())


def edge_assignment(faults, channels):
    neighbors=defaultdict(set)
    for fault in faults:
        names=list(fault['effects'])
        for name in names:
            for other in names:
                if name != other:
                    neighbors[name].add(tuple(sorted((name,other))))
    owners={}
    def assign(name, visited):
        for edge in sorted(neighbors[name]):
            if edge in visited: continue
            visited.add(edge)
            if edge not in owners or assign(owners[edge], visited):
                owners[edge]=name
                return True
        return False
    for name in sorted(channels):
        if not assign(name,set()):
            raise ValueError(f'Cannot assign a distinct corroborating relationship to {name}')
    return {name:next(x for x in edge if x != name) for edge,name in owners.items()}


def subsystem(name):
    if name in ('Nf','P21','P24','T24'): return 'fan_compressor'
    if name in ('P40','P50','T48','T50'): return 'turbine_thermal'
    if name in ('Wf','fuel_feedback','fuel_filter_dp','fuel_pressure'): return 'fuel_combustion'
    if name.startswith('oil_'): return 'lubrication'
    if name in ('bearing_temperature','core_vibration','fan_vibration'): return 'mechanical'
    if name.startswith('bleed_') or name=='actuator_feedback': return 'pneumatic_control'
    if name=='Nc': return 'instrumentation'
    return 'fan_compressor'


def main():
    faults=load('engineering/fault_models.json')['items']
    sensors=load('engineering/sensors.json')['items']
    calibration=load('diagnostics/calibration.json')
    sections=[json.loads(line) for line in (ROOT/'documentation/sections.jsonl').read_text().splitlines()]
    channels=sorted({name for fault in faults for name in fault['effects']})
    pairs=edge_assignment(faults,[name for name in channels if name!='Nc'])
    sensor_by_name={item['name']:item for item in sensors}
    section_by_signal={item['title'][len('Investigating '):-len(' abnormalities')]:item
        for item in sections if item['family']=='FIM' and item['title'].startswith('Investigating ') and item['title'].endswith(' abnormalities')}
    rules=[]
    def add(title, scope, tests, category, tier, primary, kind, *, flights=1, samples=3, doc=None, sub=None):
        number=len(rules)+1
        fim=section_by_signal.get(primary, {})
        manual=doc or fim.get('section_id','DER-77-003')
        components=sorted({sensor_by_name[n]['component_id'] for n in [primary] if n in sensor_by_name and sensor_by_name[n]['component_id']})
        persistence={'consecutive_samples':samples if scope=='sample' else None,
                     'consecutive_flights':flights if scope=='flight' else None,
                     'sample_interval_seconds':300 if scope=='sample' else None,
                     'minimum_valid_samples':18 if scope=='flight' else samples}
        reference_support='required' if kind not in ('missing','ood','stuck') else 'not_required'
        expression=render({'all':tests},scope,persistence,reference_support)
        inputs=sorted({t['signal'] for t in tests}|{t['other'] for t in tests if 'other' in t})
        rule={'schema_version':'1.0', 'rule_id':f'DIAG-{number:03d}', 'version':'1.0.0',
            'name':title, 'display_title':title, 'description':f'{title}. This is a synthetic observable condition and does not establish a mechanical cause.',
            'subsystem':sub or subsystem(primary),'component_ids':components, 'category':category, 'tier':tier,
            'condition':{'all':tests}, 'expression':expression, 'scope':scope,
            'primary_signal':primary, 'input_signals':inputs,
            'required_derived_features':[name for name in inputs if name.startswith('z_')],
            'optional_corroborating_signals':[],
            'applicability':{'engine_model':'generic-high-bypass-twin-spool',
                             'operating_conditions':'finite required observations and reference support when specified',
                             'flight_phases':'not modeled', 'representation':'historical_5min'},
            'evaluation_window':'within one flight' if scope=='sample' else 'completed consecutive flights',
            'recurrence_behavior':'a later independent episode after recovery or a sampling boundary',
            'reference_support':reference_support,
            'data_quality':'all required measurements must be finite, except explicit missingness rules',
            'persistence':persistence,
            'recovery':{'consecutive_valid_samples':2 if scope=='sample' else None,'completed_flights':1 if scope=='flight' else None},
            'hysteresis':'two valid nonqualifying observations' if scope=='sample' else 'one nonqualifying completed flight',
            'deduplication':'one episode per contiguous condition within a flight; recurrence is a later distinct episode',
            'manual_sections':[manual], 'maintenance_tasks':fim.get('task_ids',[]),
            'threshold_provenance':'CAL-SYNTHETIC-001, 99.9th healthy-scenario percentile times 1.5 with declared floor' if kind in ('residual','corroborated','repeat') else 'documented synthetic demonstration assumption',
            'threshold_units':[('standardized residual per completed flight' if t['metric']=='trend' else 'standardized residual') if t['signal'].startswith('z_') else ('fraction' if t['metric'] in ('missing_fraction','true_fraction') else sensor_by_name[t['signal'].removeprefix('measured_')]['units']) for t in tests],
            'competing_explanations':['instrumentation error','operating or reference support','physical and concurrent model effects'],
            'assumptions':'Synthetic observable evidence only; no physical diagnosis or airworthiness determination.',
            'effective_from':'2021-12-31T00:00:00Z', 'synthetic':True, 'kind':kind}
        rule['fingerprint']=hashlib.sha256(json.dumps(rule,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        rules.append(rule)
    for name in channels:
        threshold=calibration['channels'][name]['threshold']
        tier=1 if name in ('oil_pressure','oil_supply','bearing_temperature','core_vibration','T48','fuel_pressure') else (3 if name in ('P21','P40','P50','Nc') else 2)
        add(f'Persistent {name} reference deviation','sample',
            [{'metric':'absolute','signal':'z_'+name,'operator':'>','threshold':threshold}],
            'ADVISORY',tier,name,'residual')
    for name in sorted(pairs):
        other=pairs[name]
        tests=[{'metric':'absolute','signal':'z_'+signal,'operator':'>','threshold':calibration['channels'][signal]['threshold']}
               for signal in (name,other)]
        tier=1 if name in ('oil_pressure','oil_supply','bearing_temperature','core_vibration','T48','fuel_pressure') else (3 if name in ('P21','P40','P50') else 2)
        add(f'Corroborated {name} and {other} deviations','sample',tests,'ALERT',tier,name,'corroborated')
    for name in channels:
        threshold=calibration['channels'][name]['threshold']
        add(f'Repeated flight-level {name} deviation','flight',
            [{'metric':'absolute','signal':'z_'+name,'operator':'>','threshold':threshold}],
            'ADVISORY',3,name,'repeat',flights=2,samples=None)
    command_pairs=[('fuel_feedback','fuel_command',0.1),('bleed_feedback','bleed_command',15.0),('actuator_feedback','actuator_command',15.0)]
    for signal,command,threshold in command_pairs:
        test={'metric':'difference','signal':'measured_'+signal,'other':'measured_'+command,'operator':'>','threshold':threshold}
        add(f'{signal} command-feedback discrepancy','sample',[test],'ADVISORY',2,signal,'difference')
    independent_corrob={'fuel_feedback':'Wf','bleed_feedback':'bleed_pressure','actuator_feedback':'Ps30'}
    for signal,command,threshold in command_pairs:
        second=independent_corrob[signal]
        tests=[{'metric':'difference','signal':'measured_'+signal,'other':'measured_'+command,'operator':'>','threshold':threshold},
               {'metric':'absolute','signal':'z_'+second,'operator':'>','threshold':calibration['channels'][second]['threshold']}]
        add(f'Corroborated {signal} feedback discrepancy with {second}','sample',tests,'ALERT',2,signal,'difference')
    for signal,command,threshold in command_pairs:
        test={'metric':'difference','signal':'measured_'+signal,'other':'measured_'+command,'operator':'>','threshold':threshold}
        add(f'Repeated {signal} feedback discrepancy','flight',[test],'ADVISORY',3,signal,'difference',flights=2,samples=None)
    add('T30 missing fraction on a completed flight','flight',
        [{'metric':'missing_fraction','signal':'measured_T30','operator':'>=','threshold':0.25}],
        'ALERT',3,'T30','missing',flights=1,samples=None,doc='FIM-77-101',sub='instrumentation')
    add('P24 invariant during demand variation','flight',
        [{'metric':'stuck','signal':'measured_P24','other':'op_TRA','operator':'<=','threshold':0.00001,'minimum_other_range':1.0}],
        'ADVISORY',2,'P24','stuck',flights=1,samples=None,doc='FIM-77-102',sub='instrumentation')
    add('Reference support limited during a flight','flight',
        [{'metric':'true_fraction','signal':'reference_ood','operator':'>=','threshold':0.75}],
        'ADVISORY',3,'T30','ood',flights=1,samples=None,doc='EPR-77-003',sub='instrumentation')
    for name in ('oil_quantity','oil_pressure','T30','core_vibration','fuel_pressure'):
        add(f'Changing {name} residual across three completed flights','flight',
            [{'metric':'trend','signal':'z_'+name,'operator':'>','threshold':0.4}],
            'ADVISORY',2,name,'trend',flights=1,samples=None,doc=section_by_signal[name]['section_id'])
    if len(rules)!=100: raise ValueError(f'Expected 100 rules, got {len(rules)}')
    ids={r['rule_id'] for r in rules}
    expr={json.dumps({'scope':r['scope'],'condition':r['condition'],'persistence':r['persistence']},sort_keys=True) for r in rules}
    if len(ids)!=100 or len(expr)!=100: raise ValueError('Duplicate rules')
    (ROOT/'diagnostics/rules.json').write_text(json.dumps({'schema_version':'1.0','rules':rules},indent=2)+'\n')
    from collections import Counter
    print('Built',len(rules),'rules',dict(Counter(r['subsystem'] for r in rules)))


if __name__ == '__main__': main()
