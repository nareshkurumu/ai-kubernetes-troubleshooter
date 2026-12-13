import json
from pathlib import Path
import pytest
from analyzer import analyze, parse_pods

ROOT=Path(__file__).resolve().parents[1]
@pytest.fixture(scope='module')
def result():
    return {r['pod']:r for r in analyze(parse_pods((ROOT/'sample_pods.json').read_text()))}
@pytest.mark.parametrize('pod,category',[('crash-demo','CrashLoopBackOff'),('memory-demo','OOMKilled'),('image-demo','ImagePullBackOff'),('schedule-demo','FailedScheduling'),('config-demo','CreateContainerConfigError'),('probe-demo','Unhealthy'),('mount-demo','FailedMount')])
def test_incidents(result,pod,category):
    assert category in result[pod]['category']
    assert result[pod]['severity']=='warning'

def test_ml(result):
    assert isinstance(result['healthy']['ml_flag'],bool)
    assert isinstance(result['healthy']['anomaly_score'],float)

def test_empty():
    assert analyze(parse_pods('{"items":[]}'))==[]
@pytest.mark.parametrize('raw',['[]','{}','{"items":[1]}','invalid',' '*1000001])
def test_bad_input(raw):
    with pytest.raises(ValueError): parse_pods(raw)

def test_determinism():
    rows=parse_pods((ROOT/'sample_pods.json').read_text())
    assert analyze(rows)==analyze(rows)

def test_single_pod():
    raw=json.loads((ROOT/'sample_pods.json').read_text())['items'][0]
    assert len(parse_pods(json.dumps(raw)))==1


@pytest.mark.parametrize('code,reason,expected', [
    (0,'Completed','completed successfully'),
    (1,'Error','general failure'),
    (137,'Error','Not proof of OOM'),
    (137,'OOMKilled','OOMKilled reported'),
    (143,'Error','SIGTERM'),
    (139,'Error','SIGSEGV'),
    (42,'Error','cause is not established'),
])
def test_exit_code_interpretation(code,reason,expected):
    from analyzer import termination_diagnostic
    assert expected in termination_diagnostic({'exitCode':code,'reason':reason})

def test_previous_state_and_priorities():
    from analyzer import container_diagnostics
    row=container_diagnostics({'name':'web','restartCount':4,'state':{'waiting':{'reason':'CrashLoopBackOff'}},'lastState':{'terminated':{'exitCode':0,'reason':'Completed','finishedAt':'2026-12-01T00:00:00Z'}}},'containerStatuses')
    assert row['current']['state']=='waiting'
    assert row['previous']['exit_code']==0
    assert row['previous']['finished_at']=='2026-12-01T00:00:00Z'
    assert row['clean_exit_loop']
    assert 'Last State' in row['recommendations'][0]
    assert '--previous' in row['recommendations'][1]

def test_completed_job_not_clean_exit_loop():
    from analyzer import container_diagnostics
    row=container_diagnostics({'name':'job','restartCount':0,'state':{'terminated':{'exitCode':0,'reason':'Completed'}}},'containerStatuses')
    assert not row['clean_exit_loop']

def test_multicontainer_evidence_and_order():
    pod={'kind':'Pod','metadata':{'name':'demo'},'status':{'phase':'Running','containerStatuses':[
        {'name':'web','restartCount':2,'state':{'waiting':{'reason':'CrashLoopBackOff'}},'lastState':{'terminated':{'exitCode':0,'reason':'Completed'}}},
        {'name':'worker','restartCount':1,'state':{'running':{}},'lastState':{'terminated':{'exitCode':137,'reason':'Error'}}}]}}
    row=analyze(parse_pods(json.dumps(pod)))[0]
    assert 'Repeated clean exit' in row['category']
    assert 'OOMKilled' not in row['category']
    assert len(row['container_diagnostics'])==2
    steps=row['prioritized_recommendations']
    assert [s['priority'] for s in steps]==sorted(s['priority'] for s in steps)
    assert {s['container'] for s in steps if s['container']}=={'web','worker'}
