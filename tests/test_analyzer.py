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
