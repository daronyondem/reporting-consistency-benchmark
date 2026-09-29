"""Report-level correctness rates with explicit denominators and controlled-test phases."""

from run_publication_performance import summarize
from run_feasibility import percentile

PHASES = [('baseline',0,60), ('normal_updates',60,180),
          ('failed_attempt',180,190), ('retry_and_after',190,240), ('later_update',240,300)]


def subset_metrics(requests):
    done = [r for r in requests if r.get('status') == 'ok']
    incorrect = sum(not r['correct'] for r in done)
    durations = [r['response_from_schedule_seconds'] for r in done]
    return {'offered':len(requests), 'returned':len(done), 'incorrect':incorrect,
            'incorrect_fraction_of_returned':incorrect/len(done) if done else None,
            'incorrect_fraction_of_offered':incorrect/len(requests) if requests else None,
            'query_errors':sum(r.get('status')=='error' for r in requests),
            'dropped':sum(r.get('status')=='dropped' for r in requests),
            'stale_but_correct':sum(r['correct'] and not r['fresh_enough'] for r in done),
            'qualifying':sum(r['qualifying'] for r in requests),
            'p50_seconds':percentile(durations,.5), 'p95_seconds':percentile(durations,.95)}


def summarize_suite(requests, updates):
    result = summarize(requests, updates)
    result['overall_error_rates'] = subset_metrics(requests)
    result['phases'] = {name:subset_metrics([r for r in requests if lo<=r['scheduled_seconds']<hi])
                        for name,lo,hi in PHASES}
    result['families'] = {name:subset_metrics([r for r in requests if r['family']==name])
                         for name in ('all_territories','one_territory')}
    result['normal_operation_before_injected_failure'] = subset_metrics(
        [r for r in requests if r['scheduled_seconds']<180])
    result['after_injected_failure_submission'] = subset_metrics(
        [r for r in requests if r['scheduled_seconds']>=180])
    success = [u for u in updates if not u['fail']]
    failed = [u for u in updates if u['fail']]
    result['expected_failure_observed'] = (len(failed)==1 and failed[0].get('status') in
        ('aborted_expected','failed_expected_partial_retained'))
    result['successful_changes_confirmed_within_30s'] = sum(u.get('freshness_target_passed',False) for u in success)
    result['contract_passed'] = (len(requests)==600 and result['incorrect_completed']==0
        and result['stale_completed']==0 and result['qualifying']>=.95*len(requests)
        and len(success)==4 and all(u.get('freshness_target_passed') for u in success)
        and result['expected_failure_observed'])
    return result
