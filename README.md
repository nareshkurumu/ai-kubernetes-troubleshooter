# AI Kubernetes Troubleshooting Assistant

A portfolio lab by Naresh Kurumu combining Kubernetes pod-state diagnostics, local machine learning and explainable incident triage. No external AI API, cluster credentials, or automated remediation required.

## v1.1 — Evidence-first troubleshooting

Inspired by feedback from Feres BARBECHE on LinkedIn: inspect Last State and previous logs before current logs when investigating restart loops. The dashboard and JSON export now preserve per-container current/previous state, reason, exit code, signal and finish time, and display ranked investigation steps.

| Exit code | Interpretation |
| --- | --- |
| 0 | Successful completion; repeated clean exits may indicate a workload lifecycle mismatch |
| 1 | General failure; inspect previous logs |
| 137 | Possible SIGKILL; only an explicit OOMKilled reason establishes that Kubernetes reported OOMKilled |
| 143 | Possible SIGTERM; investigate shutdown and rollout events |
| 139 | Possible SIGSEGV |

Exit codes are evidence, not definitive RCA. Historical termination is not necessarily an active incident. Previous logs may be unavailable. No commands are executed automatically.

## Architecture
```mermaid
flowchart TD
 A[Sanitized Pod or PodList JSON] --> B[Python parser]
 B --> C[TF-IDF and Isolation Forest]
 B --> D[Known incident rules]
 C --> E[Streamlit dashboard]
 D --> E
 E --> F[JSON report]
```

## Features
- Detect CrashLoopBackOff, OOMKilled, ImagePullBackOff, FailedScheduling, CreateContainerConfigError, unhealthy probes and FailedMount when evidence is present in pod status.
- Extract phase, readiness, restart counts and current/previous container states.
- Local Isolation Forest anomaly scoring, independent of deterministic rules.
- Filter results and export JSON. Eight synthetic pod snapshots included.
- Non-root Docker image, Kubernetes Deployment and ClusterIP Service; no mounted service account token.

## Run locally
Use Python 3.12 and a fresh virtual environment.
```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pytest -q
streamlit run app.py --server.address=127.0.0.1 --server.maxUploadSize=1 --browser.gatherUsageStats=false
```
Open http://localhost:8501. The dashboard loads the synthetic sample automatically.

## Docker
```bash
docker build -t ai-kubernetes-troubleshooter:local .
docker run --rm -p 127.0.0.1:8501:8501 ai-kubernetes-troubleshooter:local
```

## Kubernetes local lab (kind)
Requires Docker, kind and kubectl. Use a disposable cluster, not an employer cluster.
```bash
kind create cluster --name triage-lab
docker build -t ai-kubernetes-troubleshooter:local .
kind load docker-image ai-kubernetes-troubleshooter:local --name triage-lab
kubectl --context kind-triage-lab apply -f k8s/
kubectl --context kind-triage-lab rollout status deployment/ai-kubernetes-troubleshooter --timeout=180s
kubectl --context kind-triage-lab port-forward svc/ai-kubernetes-troubleshooter 8501:8501
```
Open http://localhost:8501. Stop port-forward with Ctrl+C and clean up with `kind delete cluster --name triage-lab`. The manifests use a locally loaded image (`imagePullPolicy: Never`); for remote deployment use a trusted registry image and appropriate pull policy.

## Input and safety
The supported input is a Pod or PodList JSON object, such as output of `kubectl get pods -n NAMESPACE -o json` from an authorized disposable lab. Inspect and sanitize before uploading: pod specs and status may contain sensitive information. Never use confidential banking data, secrets or customer information. Maximum input 1 MB and 500 pods. The app does not read a live cluster, fetch Events objects, query metrics or collect logs. Some incidents (especially FailedMount and FailedScheduling) may require separate Events inspection if status lacks evidence. The example commands are manual read-only investigations, not automatic execution. Historical OOMKilled may coexist with current healthy status; confirm timing.

## ML limitations
TF-IDF character n-grams feed an Isolation Forest trained on 12 synthetic healthy descriptions. The anomaly score is the negative decision function, not a probability. It is not calibrated and may flag healthy pods or miss failures. Known incident categories come from rules, not supervised AI predictions. No measured production accuracy, autonomous RCA or remediation. This is not a production monitoring system; no authentication or TLS is provided. Keep it local.

## CI
GitHub Actions installs dependencies, runs pytest, builds the Docker image and checks the running container's Streamlit health endpoint. Local tests cover incident rules, input handling, deterministic ML output and manifest consistency; they do not prove deployment or model accuracy. The Docker build and cluster rollout require separate verification. Dependencies are version-ranged rather than fully locked.
