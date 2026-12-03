"""Build the synthetic technical publication from canonical engineering data."""
import hashlib
import json
from collections import defaultdict
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / 'documentation'

SYSTEM_TEXT = {
 'Air Intake': 'The inlet and inlet duct establish the flow entering the fan. Changes in ambient conditions and demand accompany changes in inlet measurements. Treat a change in P2 or T2 together with altitude and Mach before attributing downstream behavior to the core.',
 'Fan': 'The fan and rotor accelerate inlet air and supply the bypass and core streams. Fan rotational behavior and vibration should be interpreted together with demand. In this simulator fan mechanisms can affect Nf, P21, Wf and vibration through additive responses.',
 'Low-Pressure Compressor': 'The low-pressure compressor or booster raises pressure before the high-pressure compressor. The modeled LPC efficiency, capacity and fouling cases overlap in P24, T24 and Wf; a pressure change alone cannot establish which mechanism occurred.',
 'High-Pressure Compressor': 'The high-pressure compressor supplies compressed air to combustion. The simplified model associates compressor efficiency and flow changes with Ps30, T30 and Wf, and also represents a variable-stator feedback deviation. Demand and reference-domain support must accompany each comparison.',
 'Combustion': 'The combustion chamber and injectors add energy to the core stream. Synthetic maldistribution and combustion efficiency cases affect downstream temperature or fuel observations. A calculated temperature deviation does not establish an individual injector defect.',
 'High-Pressure Turbine': 'The high-pressure turbine extracts energy from hot gas to drive the core spool. Synthetic cooling, efficiency, capacity and clearance cases can share T48, P40 and Wf indications. These responses are phenomenological and contain no blade-level thermal model.',
 'Low-Pressure Turbine': 'The low-pressure turbine extracts energy to drive the low-pressure spool. In the simulator, LPT effects can overlap in T50, P50, Nf and Wf. An observed speed or temperature change is also sensitive to the operating profile and upstream gas-path conditions.',
 'Lubrication': 'The tank, pumps, filter, cooler, scavenge system and regulation are represented by synthetic relative supply and scavenge, pressure, temperature, quantity and filter differential channels. Reduced oil supply feeds a delayed bearing-temperature and core-vibration response. The lag is a three-sample demonstration kernel.',
 'Mechanical': 'Bearings, shafts, seals and gearbox support and transmit rotating loads. The modeled bearing and gearbox mechanisms share vibration, bearing-temperature and oil-related symptoms. Vibration bias can produce an observed change without changing the physical state.',
 'Fuel': 'Fuel delivery includes pump, filter, metering and delivery components. Synthetic pressure, filter differential and command-feedback signals complement the NASA-informed Wf channel. Restriction, pump deterioration and metering faults have overlapping effects, so inspect their timing and command context.',
 'Pneumatic': 'The pneumatic representation includes bleed valves, ducts and cooling air. Modeled leakage and positioning effects can change bleed pressure, valve feedback, bleed temperature and Ps30. Command-feedback disagreement is supporting evidence, not proof of a particular leak location.',
 'Control': 'The control system represents commanded and feedback positions for a generic actuator. A simulated positioning or feedback problem can coincide with gas-path residuals. The dataset does not simulate a full control law or calibrated actuator transient response.',
 'Instrumentation': 'Instrumentation is the observation layer for the simulated physical state. Temperature bias, pressure drift, speed bias, T30 dropout, P24 stuck readings and fan-vibration bias can alter measurements without altering mechanical state. Compare independent channels and data quality before drawing a physical conclusion.',
 'Exhaust': 'The exhaust duct and nozzle carry downstream gas flow. The model includes downstream gas-path signals but no independently modeled nozzle-area or exhaust thrust sensor. T50 is retained under its native label and is not asserted to be a certified exhaust-gas-temperature channel.'
}

FAMILY = {'Air Intake':71, 'Fan':72, 'Low-Pressure Compressor':72, 'High-Pressure Compressor':72,
          'Combustion':72, 'High-Pressure Turbine':72, 'Low-Pressure Turbine':72,
          'Lubrication':79, 'Mechanical':72, 'Fuel':73, 'Pneumatic':75,
          'Control':76, 'Instrumentation':77, 'Exhaust':78}

SPECIAL = {
 'alt':'Altitude is a native-scale operating input used by the expected-value model and shared by both engines. Its original physical unit has not been independently verified. Compare readings only in the recorded scale.',
 'Mach':'Mach is an operating input describing flight-speed context and is shared by the paired engines. The stored values are inherited from resampled native profiles. Use it together with altitude, T2 and TRA when checking reference support.',
 'TRA':'TRA is the native-scale throttle resolver angle operating input. The simulation uses a bounded transformation of this signal as normalized demand. Its original unit and precise mapping to commanded thrust remain unverified.',
 'T2':'T2 is the native-scale inlet-temperature operating input. It contributes to the expected gas-path model and is shared by paired engines. It is not independently measured by each generated engine.',
 'P15':'P15 is a native-scale pressure measurement associated with the bypass-side component in the canonical catalog. The exact native station and physical units are unverified. The simulator has no direct named fault effect on P15.',
 'P2':'P2 is a native-scale inlet pressure channel associated with the inlet. Its baseline varies with the shared operating inputs, and its exact native unit is unverified. No dedicated P2 instrumentation fault is modeled.',
 'fuel_command':'Fuel command is a synthetic relative demand-related command, bounded by the model. Compare fuel_feedback and Wf at the same timestamp, while remembering that the simulated control law is simplified.',
 'bleed_command':'Bleed command is a synthetic percentage-like demand-related position. Compare it with bleed_feedback and bleed_pressure in the same flight. Bounds are simulator limits rather than certified position limits.',
 'actuator_command':'Actuator command is a synthetic percentage-like demand-related command. Compare it with actuator_feedback and operating conditions. The five-minute dataset does not establish fast actuator-response performance.',
 'T30':'An increased core temperature indication can arise from compressor, control, combustion or instrumentation effects in the model. Review Ps30, Wf and actuator feedback and check the reference-support flag.',
 'Ps30':'Compressor pressure and temperature should be assessed at comparable demand. A pressure-sensor drift can mimic a physical pressure change; an accompanying T30 or Wf change may provide context but cannot prove a cause.',
 'T48':'This station temperature responds to several modeled hot-section and combustion mechanisms. T50, Wf and bleed temperature can provide related evidence. The native station is not renamed as EGT.',
 'T50':'Several modeled turbine and combustion cases change this downstream temperature. Review Wf and Nf alongside the residual, operating demand and prior maintenance.',
 'Wf':'Fuel flow is a shared symptom of many gas-path mechanisms. Compare normalized flow, fuel pressure, filter differential and metering feedback before distinguishing fuel delivery from an upstream or downstream performance effect.',
 'oil_pressure':'Oil pressure is load-dependent in the synthetic model. Compare oil supply, filter differential, temperature and quantity. Pump, restriction, leakage, regulation and instrumentation explanations need separate evidence.',
 'oil_supply':'Reduced modeled supply can precede increased bearing temperature and core vibration through the oil-loss lag. Compare pressure and filter differential. This is a simulated relationship, not a calibrated physical time constant.',
 'oil_temperature':'Temperature is affected by the modeled cooler, scavenge and lubrication-related mechanical cases. Review supply and scavenge along with bearing temperature, pressure and the operating demand.',
 'oil_quantity':'A declining synthetic oil quantity can accompany external or internal leakage and scavenge or seal cases. Trend several comparable flights and review pressure, scavenge and maintenance records rather than infer leak location from one point.',
 'oil_filter_dp':'Filter differential pressure should be considered with oil supply and pressure. In the model an oil-filter restriction increases differential pressure and may reduce supply; gearbox deterioration may also increase this indication.',
 'oil_scavenge':'The scavenge signal is a relative synthetic channel. A restriction is modeled with reduced scavenge and increased oil temperature. Confirm whether a corresponding signal change persists after a comparable operating period.',
 'fuel_pressure':'Pump deterioration and filter restriction can both lower synthetic fuel pressure. Filter differential and metering feedback provide competing evidence; the model does not measure physical fuel-line leakage.',
 'fuel_filter_dp':'This differential is modeled to rise with fuel-filter restriction. A pressure decrease can support an inquiry but does not identify whether the filter, pump or measurement is responsible.',
 'fuel_feedback':'Compare feedback with fuel_command at the same timestamp. Bias and response degradation have distinct simulated effects, but the five-minute data cannot validate fast actuator response.',
 'fan_vibration':'Fan vibration is load-dependent and may respond to imbalance, erosion, shaft alignment, or sensor bias. Compare core vibration and Nf and check for an isolated sensor change.',
 'core_vibration':'Core vibration may accompany bearing wear, lubrication deterioration, alignment or gearbox degradation. Oil supply and bearing temperature help assess related symptoms. A shared rise can have more than one explanation.',
 'bearing_temperature':'Bearing temperature shares responses with bearing wear, friction, lubrication and the oil-loss cascade. Look for oil-supply and core-vibration context, while allowing for independent sensor errors and demand changes.',
 'bleed_pressure':'Bleed valve leakage, positioning and duct leakage all lower modeled bleed pressure. Compare command and feedback, bleed temperature and Ps30; those channels cannot uniquely locate a leak.',
 'bleed_temperature':'Bleed temperature responds in the implemented cooling-effectiveness and duct-leak examples. Its synthetic units and response limits are demonstration parameters.',
 'bleed_feedback':'Compare measured valve feedback with bleed_command and bleed pressure at the same operating condition. Feedback disagreement can reflect a positioning fault or a measurement issue.',
 'actuator_feedback':'Compare feedback against actuator_command and examine Ps30 and T30. A modeled actuator-position or control-feedback case can produce similar disagreement. The model does not establish hardware response times.',
 'Nf':'Nf is a native-scale speed channel with unverified units. Fan and LPT effects share this channel; fan vibration, T50 and fuel flow can help form competing hypotheses.',
 'Nc':'Nc is a native-scale speed channel with unverified units. The implemented speed measurement bias alters Nc without changing physical state. A lone Nc deviation needs independent corroboration.',
 'P24':'P24 is a native-scale compressor pressure channel. Its modeled stuck fault latches an observation and can resemble a persistent physical change. Compare P21, T24 and operating variation.',
 'T24':'T24 is a native-scale compressor temperature channel. LPC efficiency and fouling produce overlapping modeled signals. Compare P24 and Wf at similar demand.',
 'P21':'P21 is a native-scale upstream compressor pressure channel. Fan capacity and erosion effects can both lower it in the synthetic model. Compare Nf and fan vibration.',
 'P40':'P40 is a native-scale combustor or hot-section pressure indicator. The simulated HPT capacity and clearance cases affect it together with T48. Native units and exact station interpretation remain unverified.',
 'P50':'P50 is a native-scale downstream pressure channel. The simulated LPT capacity and clearance cases affect it with T50 and Nf. Do not infer a specific turbine defect from P50 alone.'
}

NOTICE = 'Synthetic technical publication for an engineering demonstration. Unsuitable for real aircraft maintenance, airworthiness, operating authorization or flight decisions.'


def read(path): return json.loads((ROOT / path).read_text())
def words(names): return ', '.join(names) if names else 'none represented by the current model'


def build():
    systems = read('engineering/components.json')['systems']
    sensors = read('engineering/sensors.json')['items']
    faults = read('engineering/fault_models.json')['items']
    tasks = read('engineering/maintenance_tasks.json')['items']
    sensor_by_name = {s['name']:s for s in sensors}
    comp = {c['id']:(system,c) for system in systems for c in system['components']}
    component_ids = {c['id'] for _,c in comp.values()}
    tasks_by_component = {t['component_id']:t for t in tasks}
    effects_by_signal = defaultdict(list)
    for fault in faults:
        for signal in fault['effects']: effects_by_signal[signal].append(fault)
    signal_order = sorted(effects_by_signal)
    fim_ids = {name:f'FIM-77-{i:03d}' for i,name in enumerate(signal_order,1)}
    isr_ids = {sensor['name']:f'ISR-77-{i:03d}' for i,sensor in enumerate(sensors,1)}
    def task_chapter(task):
        return 74 if task['component_id'] == 'CMP-012' else FAMILY[task['subsystem']]

    emm_ids = {task['id']:f'EMM-{task_chapter(task)}-{i:03d}' for i,task in enumerate(tasks,1)}
    system_ids = {system['id']:f'SDM-{FAMILY[system["name"]]}-{i:03d}' for i,system in enumerate(systems,1)}
    records=[]

    def add(family, section_id, title, chapter, body, *, components=(), sensor_names=(), fault_ids=(), tasks=(), related=(),
            keywords=(), revision='A', effective='2021-12-31', document_id=None, superseded_by=None, concepts=()):
        ids = sorted(set(components) & component_ids)
        subsystem_ids = sorted({comp[c][0]['id'] for c in ids})
        document_id = document_id or f'{family}-ENG-001'
        path = f'manuals/{family}/{section_id}__{revision}.md'
        header = (f'# {title}\n\n{NOTICE}\n\n'
                  f'Document {document_id} · Section {section_id} · Revision {revision} · ATA {chapter} · Effective {effective}\n\n'
                  f'Applicability: generic high-bypass twin-spool demonstration engine.\n\n')
        content = header + body.strip() + '\n'
        records.append({'schema_version':'1.0', 'document_id':document_id, 'section_id':section_id,
                        'family':family, 'title':title, 'ata_chapter':str(chapter), 'revision':revision,
                        'issue_date':effective, 'effective_date':effective, 'superseded_by':superseded_by,
                        'status':'superseded' if superseded_by else 'active',
                        'applicability':{'engine_model':'generic-high-bypass-twin-spool','configuration':'all'},
                        'component_ids':ids, 'subsystem_ids':subsystem_ids,
                        'sensor_ids':sorted({sensor_by_name[x]['id'] for x in sensor_names if x in sensor_by_name}),
                        'sensor_names':sorted(set(sensor_names) & sensor_by_name.keys()),
                        'fault_ids':sorted(set(fault_ids)), 'task_ids':sorted(set(tasks)),
                        'related_section_ids':sorted(set(related)), 'keywords':sorted(set(keywords)),
                        'concepts':list(concepts), 'source_ids':['SRC-001','SRC-002','SRC-004'],
                        'provenance':'synthetic authoring grounded in engineering catalogues and simulator',
                        'synthetic':True, 'path':path, 'content':content,
                        'sha256':hashlib.sha256(content.encode()).hexdigest()})

    for i,system in enumerate(systems,1):
        cids=[c['id'] for c in system['components']]
        matches=[f for f in faults if f['component_id'] in cids]
        ss=[s['name'] for s in sensors if s['component_id'] in cids]
        related=[isr_ids[s] for s in ss]+[emm_ids[tasks_by_component[c]['id']] for c in cids if c in tasks_by_component]
        body=f'''## Function and modeled boundaries\n\n{SYSTEM_TEXT[system['name']]}\n\nPrincipal catalogued components are {words([c['name'].rstrip('.') for c in system['components']])}. Referenced modeled channels are {words(ss)}. These are sources of observations rather than direct measurements of component condition.\n\n## Interpreting an abnormality\n\nReview the operating profile, the available quality flag and the expected-versus-measured signal before comparing similar flights. Relevant model mechanisms include {words([f['name'] for f in matches])}. Multiple mechanisms can contribute to a shared observation. A missing related measurement is a gap in evidence, not a normal finding.\n\n## Inspection context\n\nUse component-specific inspection tasks only as synthetic investigation concepts. Corroborate an observed indication with the linked sensor reference, comparable conditions and maintenance records. The model does not establish actual inspection findings or certified thresholds.'''
        add('SDM',system_ids[system['id']],f'{system["name"]} system description',FAMILY[system['name']],body,
            components=cids,sensor_names=ss,fault_ids=[f['id'] for f in matches],
            tasks=[tasks_by_component[c]['id'] for c in cids if c in tasks_by_component],related=related,
            keywords=[system['name'].lower(),'system description'])

    for i,task in enumerate(tasks,1):
        cid=task['component_id']; system,component=comp[cid]
        relevant=[f for f in faults if f['component_id']==cid]
        channels=sorted({k for f in relevant for k in f['effects']} | {s['name'] for s in sensors if s['component_id']==cid})
        mechanism_notes = []
        for mechanism in relevant:
            effect_descriptions = []
            for channel, coefficient in mechanism['effects'].items():
                behavior = ('missing T30 samples' if mechanism['id'] == 'F048' else
                            'held P24 observation' if mechanism['id'] == 'F049' else
                            f'{channel} {"increases" if coefficient > 0 else "decreases"}')
                effect_descriptions.append(behavior)
            mechanism_notes.append(f"- {mechanism['name']}: {', '.join(effect_descriptions)} in the model.")
        effect_note = '\n'.join(mechanism_notes) if mechanism_notes else 'No distinct fault mechanism is currently implemented for this component; an inspection cannot be inferred from a specific modeled fault response.'
        body=f'''## Purpose and applicability\n\nTask {task['id']} is the synthetic inspection and restoration concept for {component['name'].rstrip('.')} ({cid}) in the {system['name'].lower()} system. It applies to the generic demonstration model. The simulator does not generate visual inspection evidence, part serial numbers or a confirmed physical defect.\n\n## Evidence before the task\n\nReview the recorded indication, its time and operating conditions. Relevant available channels are {words(channels)}. Check whether the channels are missing, outside reference support or affected by a competing instrument explanation. Compare at least one earlier completed flight where the evidence supports it. The modeled mechanisms associated with this component are {words([f['name'] for f in relevant])}; these are hypotheses and not inspection conclusions.\n\n## Component-specific modeled observations\n\n{effect_note}\n\nThese relationships describe candidate model behavior and must be checked against actual observable evidence. An absent secondary effect is contradictory evidence only to the extent that the measurement is available and the simplified model represents that effect.\n\n## Synthetic intervention and follow-up\n\nThe generated history applies a modeled restoration fraction after an intervention. An operational maintenance entry records what was observed and what was attempted. A later follow-up compares a recorded post-work flight with a pre-work flight. A change may be affected by load, sensor error or concurrent mechanisms. Escalate unresolved or recurring indications to further synthetic review; this manual does not establish a physical replacement or a safe continued-operation interval.'''
        add('EMM',emm_ids[task['id']],task['name'],task_chapter(task),body,
            components=[cid],sensor_names=channels,fault_ids=[f['id'] for f in relevant],tasks=[task['id']],
            related=[system_ids[system['id']]]+[fim_ids[x] for x in channels if x in fim_ids],
            keywords=[system['name'].lower(),component['name'].lower(),'inspection','restoration'])

    for i,sensor in enumerate(sensors,1):
        name=sensor['name']; cid=sensor['component_id']; relevant=effects_by_signal.get(name,[])
        definition=SPECIAL.get(name, f'{name} is represented as an operating input or demonstration measurement. Its interpretation depends on the linked operating profile and available related measurements; the current model does not provide a unique physical diagnosis for this channel.')
        mode = ('T30 dropout and temperature bias are explicitly modeled.' if name=='T30' else
                'P24 can be held at a stuck value in the synthetic sensor model.' if name=='P24' else
                'Pressure drift is modeled for Ps30.' if name=='Ps30' else
                'Speed measurement bias is modeled for Nc.' if name=='Nc' else
                'Vibration sensor bias is modeled for fan_vibration.' if name=='fan_vibration' else
                'No channel-specific instrument failure is currently implemented for this signal.')
        bounds = sensor.get('bounds','native support not a certified limit')
        normalization = ('Expected value, absolute residual, relative residual and standardized residual are generated.' if sensor['normalization'] else 'This operating input has no generated residual or standardized value.')
        body=f'''## Signal and provenance\n\n{definition}\n\nThe stable sensor identifier is {sensor['id']}. Units are {sensor['units']}; provenance is {sensor['provenance']}. The simulation uses a 300-second historical sampling interval. The noise representation is {sensor['noise']}. {normalization} The catalogued value {bounds} describes a simulation bound or source-support description, not a certified operating limit.\n\n## Observation and cross-checks\n\n{mode} The generated physical response and observed reading are separate in the model. Review the raw signal and, where available, its expected value, residual and standardized residual. Check the OOD and missing-data flags before assessing a trend. Related modeled mechanisms include {words([f['name'] for f in relevant])}.\n\n## Limitations\n\nThe gas-path signals are model outputs in native scale; their original physical units are not established here. Synthetic noise and bounds are demonstration assumptions. The ten-second windows are separate resimulations, not historical high-rate recordings. Five-minute samples cannot establish shorter persistence.'''
        related=[fim_ids[name]] if name in fim_ids else []
        if cid and cid in tasks_by_component: related.append(emm_ids[tasks_by_component[cid]['id']])
        add('ISR',isr_ids[name],f'{name} measurement and interpretation',77,body,
            components=[cid] if cid else [],sensor_names=[name],fault_ids=[f['id'] for f in relevant],
            tasks=[tasks_by_component[cid]['id']] if cid and cid in tasks_by_component else [],related=related,
            keywords=[name.lower(),'instrumentation','sensor','measurement','dropout' if name=='T30' else 'cross-check'])

    for i,name in enumerate(signal_order,1):
        relevant=effects_by_signal[name]
        cids=[f['component_id'] for f in relevant]
        task_ids=sorted({f['task_id'] for f in relevant})
        others=sorted({s for f in relevant for s in f['effects'] if s!=name})
        rows=[]
        for f in relevant:
            val=f['effects'][name]
            direction=('missing samples' if f['id']=='F048' else 'held measurement' if f['id']=='F049' else ('increase' if val>0 else 'decrease' if val<0 else 'special observation behavior'))
            secondary=', '.join(k for k in f['effects'] if k!=name) or 'no modeled secondary channel'
            rows.append(f"| {f['name']} | {direction} | {secondary} | {f['task_id']} |")
        table='\n'.join(rows)
        body=f'''## Symptom and measurement validity\n\n{SPECIAL.get(name, f'Assess {name} with its operating context and the related modeled observations.')}

Check the observation timestamp, missing samples, stale or held readings, channel plausibility and reference OOD flag. Preserve raw and normalized values. A physical interpretation is weaker when the observation is missing, outside reference support or not corroborated. Historical data are sampled every five minutes and cannot establish shorter persistence.

## Competing explanations in the implemented model

| Model hypothesis | Modeled direction for {name} | Other modeled effects | Synthetic task |
| --- | --- | --- | --- |
{table}

These are model hypotheses, not an engine-specific answer. Instrumentation behavior can mimic physical degradation, and the model does not simulate every real sensor failure. An uncorroborated, intermittent or OOD indication may reflect data quality or operating conditions. Compare {words(others)} when available at comparable demand. Contradictory evidence includes an absent expected secondary change, subject to the channel's uncertainty and the simplified additive model.

## Investigation pathway

1. Establish validity, timestamp, flight and reference support for {name}.
2. Compare raw values, expected values and residuals across comparable completed flights. Examine persistence only at supported sample resolution.
3. Examine corroborating channels and command-feedback relationships where applicable. Keep physical and instrumentation hypotheses open.
4. Review prior task records and post-work observations. Ask for missing related measurements when no cross-check is available.
5. Select an applicable synthetic task from {words(task_ids)} only when the observations support its component. A task is an inspection concept, not proof of a defect. Check the operating-limits reference for conditional synthetic intervals and exclusions.

Shared effects can arise from one mechanism, multiple concurrent mechanisms or the oil-to-bearing causal path where applicable. The numeric relationships are illustrative simulation coefficients and do not establish certified limits.'''
        add('FIM',fim_ids[name],f'Investigating {name} abnormalities',77,body,
            components=cids,sensor_names=[name]+others,fault_ids=[f['id'] for f in relevant],tasks=task_ids,
            related=[isr_ids[name]]+[emm_ids[t] for t in task_ids],
            keywords=[name.lower(),'abnormality','fault isolation','instrumentation','corroborating evidence'])
    # Separate dropout and stuck pathways prevent a generic residual query from
    # hiding a data-quality explanation.
    add('FIM','FIM-77-101','Intermittent missing temperature observations',77,'''## Establish the observation

The model can remove T30 samples without changing physical state. Count valid and missing samples in the relevant flight, and inspect the timestamps. A gap is not a zero value. Check whether the missingness is limited to T30 and whether T48, Ps30 and Wf remain available. The five-minute dataset supports only five-minute sample-level evidence; it cannot prove an interruption shorter than the sampling interval.

## Competing interpretations and next evidence

A missing temperature observation can be consistent with the implemented intermittent T30 sensor dropout. It does not demonstrate compressor or turbine damage. A separate physical abnormality may coexist, so inspect other channels and operating conditions before dismissing all abnormalities. An out-of-domain reference or unavailable neighboring data limits interpretation. Review previous sensor checks and the synthetic temperature-sensor task. If the required observation remains unavailable, record the evidence gap. The ten-second resimulation is a separate model scenario, not an observed high-rate recording.''',
        components=['CMP-038'],sensor_names=['T30','T48','Ps30','Wf'],fault_ids=['F048'],tasks=['TASK-038'],
        related=[isr_ids['T30'],fim_ids['T30'],emm_ids['TASK-038'],'OLR-77-002'],
        keywords=['sensor dropout','missing','intermittent','T30','measurement validity'])
    add('FIM','FIM-77-102','Held pressure indication and changing demand',77,'''## Establish the observation

The synthetic P24 stuck-value case latches the observed measurement while the underlying physical state continues separately. Compare the raw P24 trace with demand, P21 and T24 on the same flight. A constant reading during a changing operating profile is evidence to examine the channel, but a flat trace by itself does not prove a stuck sensor. Quantization, operating stability, a held value from upstream processing or an unmodeled instrumentation defect are competing explanations.

## Follow-up

Inspect timestamp and data-quality evidence, compare the same channel on other completed flights and review pressure-sensor task history. A concurrent physical pressure deviation can coexist with a stuck observation. The synthetic pressure-sensor inspection task is an investigation concept. Do not infer a compressor mechanism from the held number alone.''',
        components=['CMP-037','CMP-006'],sensor_names=['P24','P21','T24','TRA'],fault_ids=['F049'],tasks=['TASK-037'],
        related=[isr_ids['P24'],fim_ids['P24'],emm_ids['TASK-037']],
        keywords=['stuck','held pressure','sensor','P24','instrumentation'])
    add('FIM','FIM-72-103','Concurrent symptoms and the oil-to-bearing cascade',72,'''## Causal interpretation

Reduced synthetic oil supply contributes to bearing temperature and core vibration through a causal three-sample kernel. At the nominal five-minute cadence the weights are 0.5, 0.3 and 0.2 for the current and two preceding samples. These are phenomenological simulator coefficients, not a calibrated physical delay. Oil restriction, pump deterioration and lubrication deterioration can share these symptoms. Independent bearing wear or vibration sensor bias can also coexist.

## Investigation

Establish that oil supply, pressure and temperature are available at the relevant times. Compare bearing temperature and core vibration at similar demand, then review whether a prior maintenance intervention was followed by a changed observation or recurrence. A missing or unresponsive bearing channel weakens the cascade hypothesis but does not exclude concurrent faults. Inspect the oil and bearing task references. No modeled state permits an operational reader to confirm the hidden root cause directly.''',
        components=['CMP-018','CMP-019','CMP-023','CMP-040'],sensor_names=['oil_supply','oil_pressure','oil_temperature','bearing_temperature','core_vibration'],
        fault_ids=['F027','F028','F034','F035','F036','F050'],tasks=['TASK-018','TASK-019','TASK-023','TASK-040'],
        related=[fim_ids['oil_supply'],fim_ids['bearing_temperature'],fim_ids['core_vibration'],emm_ids['TASK-023']],
        keywords=['concurrent','cascading','lubrication','bearing','vibration','common cause','ambiguous symptom','concurrent abnormalities'])

    epr = [
      ('EPR-72-001','Gas path temperature and performance under operating conditions', '''Compare T24, T30, T48, T50, pressure channels, Nf, Nc and Wf with the corresponding demand, altitude, Mach and T2 inputs. The expected gas-path values are produced by a quadratic model fitted to a selected healthy source population. A change in raw temperature or pressure across two dissimilar operating profiles is not by itself evidence of degradation. Use matched demand and reference support, and keep native units explicitly unverified.'''),
      ('EPR-77-002','Expected values, residuals and missing data', '''The absolute residual is observed minus expected. The relative residual is 100 times that residual divided by the magnitude of the expectation, and is undefined when the denominator is near zero. The standardized residual uses the reference scale. Missing readings propagate as missing residuals. The native-channel scale is a global training residual standard deviation and the synthetic-channel scale is a fixed demonstration value; neither is a calibrated fault probability or safety limit.'''),
      ('EPR-77-003','Reference support and uncertainty', '''A reference OOD flag identifies values outside at least one featurewise training range. It does not assess all combinations inside those ranges and is not a probability of normal operation. A large normalized residual can reflect a physical effect, sensor error, an operating condition outside support or model error. Check the input profile, data quality, corroborating measurements and historical behavior before ranking hypotheses.'''),
      ('EPR-77-004','Trends and fleet comparisons', '''Compare an engine with its own earlier observations and fleet observations within an explicit time cutoff and operating-demand range. Aggregate enough supported samples to avoid treating one noisy reading as a trend. The current fleet reference may contain degraded engines, so it is a comparison population rather than a guaranteed healthy baseline. Five-minute historical sampling does not resolve sub-five-minute behavior.''')]
    for sid,title,body in epr:
        add('EPR',sid,title,sid.split('-')[1],f'## Engineering interpretation\n\n{body}\n\n## Use in an investigation\n\nRecord the flight, sensor, raw measurement, expected value, reference version and observation time. Report gaps and competing explanations. The simulator is phenomenological, and its model scales and clipping bounds are not certified physical limits.',
            sensor_names=[s['name'] for s in sensors],related=['DER-77-001'],keywords=['normalization','residual','reference','performance','uncertainty'] + (['reference uncertainty'] if sid=='EPR-77-003' else []))

    intervals=[
      {'id':'INT-79-001','condition':'Oil pressure mean standardized residual at or below -2 in each of two completed comparable flights, with oil supply mean standardized residual at or below -1 in both flights. Each flight must have 24 timestamp-validated samples and validated sensor identity.',
       'required_observations':['z_oil_pressure','z_oil_supply','two completed flights','reference_ood false'],
       'exclusions':['missing readings','out-of-domain reference','known invalid sensor'], 'component_id':'CMP-018','value':2,'units':'represented flight cycles',
       'task_id':'TASK-018','section_id':'OLR-79-002','revision':'A','synthetic':True},
      {'id':'INT-77-001','condition':'T30 missing fraction at least 25 percent in each of two completed flights, each with 24 timestamp-validated samples and validated sensor identity. Validated identity does not imply the missing observations were present.',
       'required_observations':['T30 missing fraction','two completed flights','sample counts'],
       'exclusions':['unavailable flight data','unverified sample timestamps'], 'component_id':'CMP-038','value':1,'units':'represented flight cycles',
       'task_id':'TASK-038','section_id':'OLR-77-002','revision':'A','synthetic':True},
      {'id':'INT-76-001','condition':'Mean absolute actuator command-feedback difference at least 15 percentage points in each of two completed comparable flights, each with 24 timestamp-validated samples and validated sensor identity.',
       'required_observations':['actuator_command','actuator_feedback','two completed flights','reference_ood false'],
       'exclusions':['missing command or feedback','known invalid position measurement','out-of-domain reference'], 'component_id':'CMP-035','value':2,'units':'represented flight cycles',
       'task_id':'TASK-035','section_id':'OLR-76-002','revision':'A','synthetic':True}]
    add('OLR','OLR-70-001','Meaning of bounds, thresholds and synthetic intervals',70,'''## Distinct concepts

A sensor measurement bound constrains the simulator output; it is not an engine operating limit. A healthy-reference statistical range describes a modeled comparison population. A diagnostic threshold is a future deterministic rule input and has not been established here. A synthetic engineering limit would require an explicit separately documented definition. A maintenance interval is a conditional synthetic instruction for this demonstration, not a remaining-life estimate or safe continued-flight duration.

## Evidence before use

Check applicability, complete supporting observations and exclusions. A standalone large standardized residual is not a safety limit. When a condition is not satisfied, evidence is missing, or a reference is out of support, the interval is unavailable. No interval authorizes real-world operation.''',
        related=['OLR-79-002','OLR-77-002','OLR-76-002','EPR-77-003'],keywords=['bounds','limits','interval','threshold','uncertainty'])
    for interval in intervals:
        signals={'INT-79-001':['oil_pressure','oil_supply'],'INT-77-001':['T30'],'INT-76-001':['actuator_command','actuator_feedback']}[interval['id']]
        body=f'''## Conditional synthetic interval\n\nInterval {interval['id']} applies only when {interval['condition']} Required evidence includes {words(interval['required_observations'])}. Exclusions are {words(interval['exclusions'])}.\n\nWhen every stated condition is supported, schedule the synthetic inspection concept {interval['task_id']} within {interval['value']} {interval['units']}. If any evidence is missing, an exclusion applies or applicability is uncertain, this interval is unavailable. The count is a demonstration instruction from this section, not a prediction of remaining life, a certified safety limit or an authorization to continue flight.\n\n## Interpretation\n\nPreserve the actual observations and their timestamps, examine corroborating measurements and review the relevant component task. The threshold values and cycle interval are synthetic demonstration assumptions and have not been validated against an actual aircraft engine.'''
        related=[emm_ids[interval['task_id']]]+[fim_ids[s] for s in signals if s in fim_ids]
        if interval['id']=='INT-77-001':related.append('FIM-77-101')
        add('OLR',interval['section_id'],f"Conditional inspection interval {interval['id']}",interval['section_id'].split('-')[1],body,
            components=[interval['component_id']],sensor_names=signals,tasks=[interval['task_id']],related=related,
            keywords=[interval['id'].lower(),'synthetic interval','inspection','conditional evidence'])

    der=[
      ('DER-77-001','Thresholds and persistence','Absolute, relative and expected-value residual thresholds answer different questions. A persistence condition must state the measurement cadence, duration and handling of gaps. Five-minute source samples cannot establish a thirty-second persistence interval.'),
      ('DER-77-002','Advisory, alert and priority','An Advisory indicates evidence of a possible abnormality. An Alert confirms a defined observable condition when its rule evidence is sufficient; neither classification proves a mechanical root cause. Tier 1 is the highest investigation priority. Certainty and urgency are separate dimensions.'),
      ('DER-77-003','Cross-sensor consistency and missingness','Use corroborating and contradictory measurements at matched timestamps and demand. Missing data is not a normal reading. Instrument bias, drift, dropout or a stuck value can create or hide an apparent abnormality. Unsupported reference conditions weaken a normalized comparison.'),
      ('DER-77-004','Rate, trends and repeated flights','A rate or rolling statistic needs an explicit window, units, sample count and missingness policy. Repeated-cycle behavior must use completed flights at or before the cutoff. A trend is not a remaining-useful-life estimate.'),
      ('DER-77-005','Correlated observations and competing causes','One mechanism can produce several correlated observations, and two independent mechanisms can share a symptom. The simulated oil-to-bearing pathway is delayed; most other effects are direct additive approximations. Correlation alone does not establish a causal chain.')]
    for sid,title,paragraph in der:
        add('DER',sid,title,77,f'## Interpretation\n\n{paragraph}\n\n## Evidence boundary\n\nNo set of 100 diagnostic rules is implemented in this reference. A future rule must supply its exact condition, evidence, version, applicability and sample-resolution assumptions. Keep the observable condition distinct from candidate causes and record contradictory or missing evidence.',
            related=['EPR-77-002','EPR-77-003','FIM-72-103'],keywords=['diagnostic','advisory','alert','persistence','correlation'], superseded_by='B' if sid=='DER-77-003' else None)


    add('DER','DER-77-003','Cross-sensor consistency and missingness, clarified',77,
        '''## Cross-checks and the revised sampling distinction

Use corroborating and contradictory measurements at matched timestamps and demand. Missing data is not a normal reading. Bias, drift, dropout or a stuck value can create or hide an apparent abnormality. An out-of-domain reference weakens a normalized comparison.

Revision B clarifies that the 10-second windows are independent simulated scenarios using cycle-level state. Their generated dropout and noise cannot be substituted for observed five-minute historical persistence. Record the evidence source and sampling interval before comparing channels across representations. A future diagnostic rule must define which source is applicable and how missing data affects the rule.''',
        revision='B',effective='2022-07-01',related=['EPR-77-002','EPR-77-003','FIM-72-103','FIM-77-101'],
        keywords=['diagnostic','missing data','cross sensor','sampling','instrumentation'])

    bulletins=[
      ('SB-77-001','A','2022-01-15','T30 dropout review','A missing T30 reading can accompany otherwise available channels. Count missing samples on completed flights and preserve the observation times. The absence of a reading is not a confirmed engine fault.','FIM-77-101',['TASK-038'],['T30']),
      ('SB-77-001','B','2022-09-01','T30 dropout review, revised','Clarification: compare missing fractions across completed flights and apply INT-77-001 only when its complete evidence and exclusions are satisfied. The ten-second scenario is a separate simulation and is not proof of a historical subminute dropout.','FIM-77-101',['TASK-038'],['T30']),
      ('SB-79-002','A','2022-02-01','Oil supply and bearing indications','A modeled reduction in oil supply may be followed by bearing-temperature and core-vibration effects. Compare the related channels and review prior oil and bearing tasks; this is not a unique cause.','FIM-72-103',['TASK-018','TASK-023'],['oil_supply','bearing_temperature','core_vibration']),
      ('SB-79-003','A','2022-02-15','Recurrent oil indication after work','A recorded post-work reduction followed by a later increase may indicate recurrence, a measurement effect or another mechanism. Compare same-channel normalized observations at the separate record times; do not treat a task outcome as a confirmed root cause.',fim_ids['oil_pressure'],['TASK-019'],['oil_pressure','oil_filter_dp']),
      ('SB-77-004','A','2022-03-01','Pressure indication drift and stability','A drifting pressure sensor and a physical pressure change can produce similar observations. Check Ps30 with T30 and Wf and review pressure-sensor history before attributing a compressor cause.',fim_ids['Ps30'],['TASK-037'],['Ps30','T30','Wf']),
      ('SB-72-005','A','2022-03-15','Overlapping turbine temperature effects','Several implemented turbine and combustion hypotheses affect T48 or T50. Review Wf and operating conditions, and preserve competing explanations rather than treating the station temperature as a unique fault.','EPR-72-001',['TASK-013','TASK-015'],['T48','T50','Wf']),
      ('SB-76-006','A','2022-04-01','Actuator feedback discrepancy','The actuator command and feedback can disagree in the implemented positioning and feedback models. The five-minute trace does not demonstrate a fast response time. Apply any documented interval only when all evidence and exclusions are satisfied.','OLR-76-002',['TASK-035'],['actuator_command','actuator_feedback']),
      ('SB-72-007','A','2022-04-15','Fan vibration competing explanations','Fan vibration can rise with modeled fan imbalance, erosion, shaft misalignment or sensor bias. Compare Nf and core vibration and consider channel validation.','DER-77-003',['TASK-004','TASK-040'],['fan_vibration','core_vibration','Nf']),
      ('SB-79-008','A','2022-05-01','Oil filter inspection context','Synthetic oil-filter differential pressure may rise with restriction or gearbox-related effects. Review oil supply, pressure and component history. No visual filter debris finding is generated by the simulator.','OLR-79-002',['TASK-019','TASK-026'],['oil_filter_dp','oil_supply','oil_pressure'])]
    for sid,rev,date,title,paragraph,linked,task_ids,channel_names in bulletins:
        nextrev='B' if sid=='SB-77-001' and rev=='A' else None
        comps=[t['component_id'] for t in tasks if t['id'] in task_ids]
        add('SB',sid,title,sid.split('-')[1],f'''## Background and observed condition\n\n{paragraph}\n\n## Synthetic engineering action\n\nReview the referenced manual section and record both supporting and contradictory observations. Related tasks are {words(task_ids)}. Any action is a synthetic investigation concept; no actual manufacturer bulletin or airworthiness direction is implied. Select the applicable revision by its effective date.''',
            document_id=sid, revision=rev,effective=date,superseded_by=nextrev,components=comps,sensor_names=channel_names,
            tasks=task_ids,related=[linked]+[emm_ids[t] for t in task_ids],keywords=['service bulletin','inspection',title.lower()] + (['recurring','maintenance'] if sid=='SB-79-003' else []))

    return records, intervals


def write_verified(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text() != content:
        raise FileExistsError(f"Existing authored content differs: {path}")
    path.write_text(content)


def main():
    records, intervals = build()
    ids = {(x['section_id'], x['revision']) for x in records}
    if len(ids) != len(records):
        raise ValueError('duplicate section revision')
    for record in records:
        write_verified(DOC / record['path'], record['content'])
    lines = ''.join(json.dumps(r, ensure_ascii=False, sort_keys=True) + '\n' for r in records)
    write_verified(DOC / 'sections.jsonl', lines)
    write_verified(DOC / 'maintenance_intervals.json', json.dumps({'schema_version':'1.0','intervals':intervals}, indent=2) + '\n')
    sources = [
      {'id':'SRC-001','title':'Turbofan Thrust','publisher':'NASA Glenn Research Center',
       'url':'https://www.grc.nasa.gov/www/k-12/airplane/turbfan.html',
       'scope':'General public turbofan description, terminology and basic gas-flow relationships. Does not validate synthetic coefficients.'},
      {'id':'SRC-002','title':'Aircraft Engine Run-to-Failure Dataset under Real Flight Conditions for Prognostics and Diagnostics',
       'publisher':'Data, 2021, volume 6, article 5', 'doi':'10.3390/data6010005',
       'url':'https://doi.org/10.3390/data6010005',
       'scope':'N-CMAPSS dataset publication. Original file equivalence, units and licensing remain unverified in this environment.'},
      {'id':'SRC-003','title':'NASA Prognostics Center of Excellence Data Set Repository mirror',
       'publisher':'PHM Society','url':'https://data.phmsociety.org/nasa/',
       'scope':'Repository mirror identifies Turbofan Engine Degradation Simulation-2. Linked archive returned HTTP 403.'},
      {'id':'SRC-004','title':'Canonical simulator and engineering catalogues',
       'publisher':'This synthetic project','path':'simulator/model.py',
       'scope':'Implemented phenomenological effects, maintenance task identifiers and simulation assumptions.'}]
    write_verified(DOC / 'sources.json', json.dumps({'schema_version':'1.0','sources':sources}, indent=2)+'\n')
    documents = {}
    for record in records:
        documents.setdefault(record['document_id'], []).append({'section_id':record['section_id'], 'revision':record['revision'],
          'path':record['path'], 'sha256':record['sha256'], 'effective_date':record['effective_date']})
    manifest = {'schema_version':'1.0', 'document_count':len(documents), 'section_revisions':len(records),
                'documents':documents, 'sections_sha256':hashlib.sha256(lines.encode()).hexdigest()}
    write_verified(DOC / 'manifest.json', json.dumps(manifest, indent=2, sort_keys=True)+'\n')
    print(f"Generated {len(documents)} documents, {len(records)} section revisions, {len(intervals)} conditional intervals")


if __name__ == '__main__': main()
