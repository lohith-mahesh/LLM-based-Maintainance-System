"""Human-readable rendering of the restricted executable expression tree."""


def metric_text(test, scope):
    metric=test['metric']; signal=test['signal']; threshold=test['threshold']; op=test['operator']
    if metric=='absolute':
        source=f'mean_valid({signal})' if scope=='flight' else signal
        return f'abs({source}) {op} {threshold}'
    if metric=='difference':
        diff=f'abs({signal} - {test["other"]})'
        return f'{"mean_valid("+diff+")" if scope=="flight" else diff} {op} {threshold}'
    if metric=='missing_fraction': return f'missing_fraction({signal}) {op} {threshold}'
    if metric=='true_fraction': return f'true_fraction({signal}) {op} {threshold}'
    if metric=='stuck': return f'range_valid({signal}) <= {threshold} and range_valid({test["other"]}) >= {test["minimum_other_range"]}'
    if metric=='trend': return f'abs(slope_of_completed_flight_means({signal}, 3 flights)) {op} {threshold} per flight'
    raise ValueError('unsupported metric')


def render(condition, scope, persistence, reference_support):
    expression=' AND '.join(metric_text(test,scope) for test in condition['all'])
    if scope=='sample':
        expression += f" for {persistence['consecutive_samples']} consecutive valid observations 300 seconds apart within one flight"
    else:
        expression += f" on {persistence['consecutive_flights']} consecutive completed flight(s), each with at least {persistence['minimum_valid_samples']} required timestamped or valid observations"
    if reference_support=='required':
        expression += '; reference-out-of-support observations are excluded'
    return expression
