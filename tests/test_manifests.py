from pathlib import Path
import yaml
ROOT=Path(__file__).resolve().parents[1]
def test_manifest_consistency():
    d=yaml.safe_load((ROOT/'k8s/deployment.yaml').read_text())
    s=yaml.safe_load((ROOT/'k8s/service.yaml').read_text())
    pod=d['spec']['template']['spec']
    assert d['spec']['selector']['matchLabels']==s['spec']['selector']==d['spec']['template']['metadata']['labels']
    assert s['spec']['ports'][0]['targetPort']==pod['containers'][0]['ports'][0]['containerPort']
    assert pod['automountServiceAccountToken'] is False
    assert pod['securityContext']['runAsNonRoot'] is True
