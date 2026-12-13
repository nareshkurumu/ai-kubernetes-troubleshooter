import json
from pathlib import Path
import pandas as pd
import streamlit as st
from analyzer import parse_pods, analyze

st.set_page_config(page_title='Kubernetes Triage Assistant', layout='wide', page_icon='🔎')
st.title('Kubernetes Troubleshooting Assistant')
st.caption('v1.1 | Offline ML + explainable rules | Portfolio lab')
st.warning('Synthetic or sanitized pod snapshots only. Suggestions are hypotheses, not confirmed root causes. No cluster connection or remediation. Do not upload secret values or sensitive infrastructure data.')
upload = st.file_uploader('Upload sanitized Pod / PodList JSON (max 1 MB)', type=['json'])
try:
    if upload is not None and upload.size > 1_000_000:
        raise ValueError('Input exceeds 1 MB')
    raw = upload.getvalue().decode('utf-8') if upload is not None else Path(__file__).with_name('sample_pods.json').read_text()
    results = analyze(parse_pods(raw))
except (ValueError, TypeError, AttributeError, KeyError) as exc:
    st.error(f'Invalid snapshot: {exc}')
    st.stop()
if not results:
    st.info('No pods found.')
    st.stop()
df = pd.DataFrame(results)
a,b,c = st.columns(3)
a.metric('Pods analyzed',len(df)); b.metric('Warnings',int((df.severity=='warning').sum())); c.metric('ML flags',int(df.ml_flag.sum()))
st.bar_chart(df.category.value_counts())
selected = st.multiselect('Severity', ['warning','info'], default=['warning','info'])
filtered = df[df.severity.isin(selected)]
st.dataframe(filtered, hide_index=True, use_container_width=True)
for row in filtered.to_dict(orient='records'):
    with st.expander(f"{row['namespace']}/{row['pod']} — {row['category']}"):
        st.write('Current and previous container states')
        st.json(row['container_diagnostics'])
        st.write('Prioritized investigation')
        for step in row['prioritized_recommendations']:
            st.write(f"{step['priority']}. {step['container'] or 'Pod'}: {step['action']}")
st.caption('Anomaly score: negative Isolation Forest decision function; not a probability. Rules can identify historical termination reasons even when a pod is currently healthy.')
st.download_button('Export filtered report (JSON)', filtered.to_json(orient='records', indent=2), 'triage.json', 'application/json')
st.subheader('Read-only investigation examples')
st.code('kubectl get pods -n NAMESPACE -o wide\nkubectl describe pod POD -n NAMESPACE\nkubectl logs POD -c CONTAINER -n NAMESPACE --previous\nkubectl get events -n NAMESPACE --sort-by=.metadata.creationTimestamp\nkubectl top pod POD -n NAMESPACE',language='bash')
st.caption('Run manually with authorized access. Previous logs may not exist; kubectl top requires a metrics API.')
