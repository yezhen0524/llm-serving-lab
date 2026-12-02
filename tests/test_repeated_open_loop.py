import pytest
from benchmarks.repeated_open_loop import summarize_cases, experiment


def test_aggregate_uses_all_submissions_and_per_trial_range():
    rows=[dict(queue_timeout=.025,offered_rate=40,status_counts={'200':2,'503':2},summary=dict(slo_met=1,successful=2,requests=4,slo_goodput_requests_per_second=2),max_launch_lag_seconds=.001),dict(queue_timeout=.025,offered_rate=40,status_counts={'200':3,'429':1},summary=dict(slo_met=3,successful=3,requests=4,slo_goodput_requests_per_second=6),max_launch_lag_seconds=.002)]
    r=summarize_cases(rows)[0]
    assert r['submitted']==8 and r['successful']==5 and r['slo_fraction']==.5
    assert r['goodput_median']==4 and r['goodput_min']==2 and r['goodput_max']==6
    assert r['status_counts']=={'200':5,'503':2,'429':1}


def test_real_loopback_metric_reconciliation():
    r=experiment([20],[.1],4,1)
    case=r['cases'][0]
    assert case['drained'] and sum(case['status_counts'].values())==4
    delta=case['metric_delta']
    assert delta['serving_requests_accepted_total']+delta['serving_requests_rejected_total']==4
    assert case['summary']['successful_output_tokens_per_second'] is None


def test_invalid_rate_fails_before_network():
    with pytest.raises(ValueError): experiment([0],[.1],4,1)
