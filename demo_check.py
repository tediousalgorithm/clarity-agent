#!/root/miniconda3/envs/trippilot/bin/python
import requests

BASE = 'http://127.0.0.1:8010'

def post(msg):
    r = requests.post(BASE + '/api/chat', json={'message': msg}, timeout=60)
    r.raise_for_status()
    data = r.json()
    print('\nUSER:', msg)
    print('SESSION:', data['session_id'])
    print('ANSWER:', data['answer'][:500])
    return data['session_id']

print('health:', requests.get(BASE + '/api/health', timeout=10).json())
sid = post('帮我看看工作区有哪些文件')
post('请记住我喜欢可观测智能体项目')
post('总结工作区')
post('工作区树')
post('calc 25*48')
run_sid = post('帮我运行 ls -la')
approvals = requests.get(BASE + '/api/approvals', timeout=10).json()
pending = next((a for a in approvals if a['status'] == 'pending'), None)
print('\npending approval:', pending)
if pending:
    decision = requests.post(BASE + f"/api/approvals/{pending['id']}/decision", json={'approved': True}, timeout=20).json()
    print('approval decision:', decision)
summary = requests.get(BASE + f'/api/sessions/{sid}/summary?force=true', timeout=60).json()
print('\nsummary:', summary)
report = requests.get(BASE + f'/api/sessions/{sid}/report', timeout=60).json()
print('\nreport preview:', report['markdown'][:700])
print('\nOK: ClarityAgent core flow passed.')
