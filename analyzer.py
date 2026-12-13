"""Offline Kubernetes triage. No cluster access or command execution."""
import json
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.ensemble import IsolationForest
from sklearn.pipeline import make_pipeline

BASELINE = (
    'running ready container started successfully', 'running ready readiness probe succeeded',
    'running ready application listening health check passed', 'running ready scheduled on worker node',
    'running ready image pulled successfully', 'running ready service responding normally',
    'running ready mounted volume successfully', 'running ready initialized container',
    'running ready deployment available', 'running ready liveness probe succeeded',
    'running ready network connected', 'running ready configuration loaded',
)
RULES = (
    ('OOMKilled', ('oomkilled', 'out of memory'), 'Inspect memory limits, usage and previous termination state.', 'warning'),
    ('ImagePullBackOff', ('imagepullbackoff', 'errimagepull', 'failed to pull image'), 'Verify image name, tag, registry reachability and imagePullSecrets.', 'warning'),
    ('CrashLoopBackOff', ('crashloopbackoff', 'back-off restarting failed container'), 'Inspect previous container logs, exit codes, configuration and probes.', 'warning'),
    ('FailedScheduling', ('failedscheduling', 'insufficient cpu', 'insufficient memory', 'untolerated taint'), 'Inspect scheduling events, resource requests, node capacity and tolerations.', 'warning'),
    ('CreateContainerConfigError', ('createcontainerconfigerror', 'configmap not found', 'secret not found'), 'Verify referenced ConfigMaps and Secrets exist in the namespace; do not expose secret values.', 'warning'),
    ('Unhealthy', ('liveness probe failed', 'readiness probe failed', 'startup probe failed'), 'Check probe path, port, timing and application startup behavior.', 'warning'),
    ('FailedMount', ('failedmount', 'failedattachvolume'), 'Inspect PVC/PV status, storage class and volume attachment events.', 'warning'),
)

def build_model():
    model = make_pipeline(TfidfVectorizer(analyzer='char', ngram_range=(2,4), max_features=4000), IsolationForest(n_estimators=100, contamination=0.1, random_state=42, n_jobs=1))
    return model.fit(BASELINE)

def termination_diagnostic(detail):
    """Interpret recorded termination evidence without assuming a root cause."""
    code = detail.get('exitCode')
    reason = detail.get('reason', '')
    if reason == 'OOMKilled':
        return 'OOMKilled reported: investigate memory limits, usage and node pressure.'
    if code == 137:
        return 'Exit 137 suggests SIGKILL; check OOMKilled reason, node events and other kill sources. Not proof of OOM.'
    if code == 0:
        return 'Exit 0: process completed successfully; if repeatedly restarting, check command, workload type and restart policy.'
    if code == 1:
        return 'Exit 1: general failure; inspect previous logs, startup configuration and dependencies.'
    if code == 143:
        return 'Exit 143 suggests SIGTERM; inspect rollout, eviction and shutdown events.'
    if code == 139:
        return 'Exit 139 suggests SIGSEGV; inspect application crash evidence.'
    return 'Inspect termination reason, exit code and logs; cause is not established.'

def container_diagnostics(container, kind):
    current = container.get('state') or {}
    previous = container.get('lastState') or {}
    def snapshot(state):
        for name in ('waiting', 'running', 'terminated'):
            if name in state and isinstance(state[name], dict):
                d = state[name]
                return dict(state=name, reason=d.get('reason'), exit_code=d.get('exitCode'),
                            signal=d.get('signal'), finished_at=d.get('finishedAt'))
        return dict(state='unknown', reason=None, exit_code=None, signal=None, finished_at=None)
    now, last = snapshot(current), snapshot(previous)
    termination = previous.get('terminated') if last['state'] == 'terminated' else current.get('terminated') if now['state'] == 'terminated' else None
    restart_count = int(container.get('restartCount', 0))
    looping = now['reason'] == 'CrashLoopBackOff' or (restart_count > 0 and now['state'] == 'terminated' and now['exit_code'] == 0)
    steps = []
    if termination is not None or looping:
        steps.append('Inspect current and Last State, termination reason, exit code and timestamps using kubectl describe pod.')
    if last['state'] == 'terminated' or looping:
        steps.append('Inspect previous container logs first: kubectl logs POD -n NAMESPACE -c CONTAINER --previous (if retained).')
    if termination is not None:
        steps.append(termination_diagnostic(termination))
    if looping and termination is not None and termination.get('exitCode') == 0:
        steps.append('Repeated clean exit: verify whether a long-running process or a Job is intended; review restart policy.')
    if termination is not None or looping:
        steps.append('Compare current container logs and events; validate the suspected cause before remediation.')
    return dict(container=str(container.get('name','unknown')), kind=kind, restart_count=restart_count,
                current=now, previous=last, clean_exit_loop=bool(looping and termination is not None and termination.get('exitCode') == 0),
                recommendations=steps)

def parse_pods(raw):
    """Accept kubectl get pods -o json output or a single Pod object."""
    if len(raw.encode('utf-8')) > 1_000_000:
        raise ValueError('Input exceeds 1 MB')
    obj = json.loads(raw)
    if not isinstance(obj, dict):
        raise ValueError('Expected a Kubernetes JSON object')
    items = obj.get('items', [obj] if obj.get('kind') == 'Pod' else None)
    if not isinstance(items, list) or len(items) > 500:
        raise ValueError('Expected a Pod or PodList with at most 500 pods')
    rows = []
    for pod in items:
        if not isinstance(pod, dict) or not isinstance(pod.get('metadata'), dict) or not isinstance(pod.get('status'), dict):
            raise ValueError('Each pod must contain metadata and status objects')
        meta, status = pod['metadata'], pod['status']
        conditions = status.get('conditions', []) or []
        ready = any(isinstance(c,dict) and c.get('type') == 'Ready' and c.get('status') == 'True' for c in conditions)
        evidence = [str(status.get('reason','')), str(status.get('message',''))]
        restarts = 0
        diagnostics = []
        for key in ('initContainerStatuses','containerStatuses','ephemeralContainerStatuses'):
            for c in status.get(key, []) or []:
                restarts += int(c.get('restartCount',0))
                diagnostics.append(container_diagnostics(c, key))
                for state in (c.get('state',{}), c.get('lastState',{})):
                    for detail in state.values():
                        if isinstance(detail,dict):
                            evidence.extend(str(detail.get(k,'')) for k in ('reason','message'))
        for c in conditions:
            if isinstance(c,dict) and c.get('status') == 'False':
                evidence.extend(str(c.get(k,'')) for k in ('reason','message'))
        phase = str(status.get('phase','Unknown'))
        rows.append(dict(namespace=str(meta.get('namespace','default')), pod=str(meta.get('name','unknown')), phase=phase, ready=ready, restarts=restarts, container_diagnostics=diagnostics, evidence=' '.join(x for x in evidence if x).strip()[:4000]))
    return rows

def analyze(rows):
    if not rows:
        return []
    texts = [f"{r['phase']} {'ready' if r['ready'] else 'not ready'} {r['evidence']}" for r in rows]
    model = build_model()
    scores = model.decision_function(texts)
    predictions = model.predict(texts)
    results = []
    for r, score, prediction in zip(rows,scores,predictions):
        matched = [(name, advice, sev) for name, keys, advice, sev in RULES if any(k in r['evidence'].lower() for k in keys)]
        if matched:
            category = ', '.join(x[0] for x in matched)
            advice = ' '.join(x[1] for x in matched)
            severity = 'warning'
        elif r['phase'] == 'Succeeded':
            category, advice, severity = 'Completed pod', 'Confirm completion is expected for this workload.', 'info'
        elif r['phase'] != 'Running' or not r['ready']:
            category, advice, severity = 'Pod not ready', 'Inspect pod status, conditions, events and container logs.', 'warning'
        elif prediction == -1:
            category, advice, severity = 'Unusual pattern', 'Compare with expected workload behavior; ML flag is not a diagnosis.', 'warning'
        else:
            category, advice, severity = 'No known issue', 'Continue normal monitoring.', 'info'
        diagnostics = r.get('container_diagnostics', [])
        prioritized = []
        for d in diagnostics:
            for rank, step in enumerate(d['recommendations'], 1):
                prioritized.append(dict(priority=rank, container=d['container'], kind=d['kind'], action=step))
        prioritized.sort(key=lambda item: item['priority'])
        if any(d['clean_exit_loop'] for d in diagnostics) and r['phase'] != 'Succeeded':
            category = category + ', Repeated clean exit' if matched else 'Repeated clean exit'
            severity = 'warning'
        if not prioritized:
            prioritized.append(dict(priority=1, container=None, kind=None, action=advice))
        else:
            prioritized.append(dict(priority=max(x['priority'] for x in prioritized)+1, container=None, kind=None, action=advice))
        results.append({**r, 'prioritized_recommendations':prioritized, 'category':category, 'severity':severity, 'ml_flag':bool(prediction == -1), 'anomaly_score':round(float(-score),5), 'recommendation':advice})
    return results
