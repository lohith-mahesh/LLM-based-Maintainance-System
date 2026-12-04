from diagnostics.correlation import correlate


def event(n, rule):
    return {'event_id':f'EVT-{n:020X}','rule_id':rule,'engine_id':'ENG-001','aircraft_id':'AC-001',
            'flight_id':'AC-001-F0001','trigger_time':f'2022-01-01T00:{n:02d}:00Z',
            'onset_time':f'2022-01-01T00:{n:02d}:00Z','subsystem':rule,'tier':2,'category':'ADVISORY'}


def test_correlation_requires_direct_anchor_relationship():
    rules={'A':{'input_signals':['z_A'],'component_ids':[]},
           'B':{'input_signals':['z_A','z_B'],'component_ids':[]},
           'C':{'input_signals':['z_B'],'component_ids':[]}}
    items=[event(1,'A'),event(2,'B'),event(3,'C')]
    incidents=correlate(items,rules)
    assert len(incidents)==2
    assert incidents[0]['event_ids']==[items[0]['event_id'],items[1]['event_id']]
    assert incidents[1]['event_ids']==[items[2]['event_id']]
