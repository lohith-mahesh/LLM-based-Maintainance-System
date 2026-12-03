from datetime import datetime, timezone, timedelta
from documentation_tools.intervals import assess


def flight(name):
    return {'flight_id':name,'completed_at':datetime(2023,1,1,tzinfo=timezone.utc),
            'sample_count':24, 'timestamps_valid':True, 'sensors_valid':True,
            'reference_ood':False, 'comparable':True, 'mean_z_oil_pressure':-2.5,
            'mean_z_oil_supply':-1.3, 't30_missing_fraction':0.3,
            'mean_abs_actuator_difference':18.}


def test_conditional_interval_requires_complete_available_evidence():
    now = datetime(2023,1,2,tzinfo=timezone.utc)
    f1, f2 = flight('one'), flight('two')
    for interval in ('INT-79-001','INT-77-001','INT-76-001'):
        assert assess(interval, [f1,f2], now)['status'] == 'applicable'
    f2['reference_ood'] = True
    assert assess('INT-79-001', [f1,f2], now)['status'] == 'insufficient_evidence'
    f2['completed_at'] = now + timedelta(seconds=1)
    assert assess('INT-77-001', [f1,f2], now)['status'] == 'insufficient_evidence'
    f2['completed_at'] = f1['completed_at']
    f2['t30_missing_fraction'] = 0.1
    assert assess('INT-77-001', [f1,f2], now)['status'] == 'not_applicable'
