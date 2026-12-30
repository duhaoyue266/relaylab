"""Auxiliary label agreement from relaycheck v2 data. No claim of statistical equivalence."""
import json,unicodedata
from pathlib import Path
from . import native

def load():
    out={}
    for path in sorted((Path(__file__).resolve().parents[1]/'refs'/'relaycheck').glob('*.json')):
        ref=json.loads(path.read_bytes())
        if ref.get('synthetic') or ref.get('probeSetVersion')!=2:continue
        p={'openai':'chat','responses':'responses'}[ref['api']]
        choices=[]
        for q in ref['probes']:
            counts=q['dist']
            label=max(counts,key=counts.get)
            if counts[label]>=.90*ref['samples']:
                choices.append(dict(id=q['id'],prompt=q['prompt'],answer=label))
        if len(choices)>=6:
            out[p,ref['model']]=dict(questions=choices[:6],effort=ref['sampling']['reasoningEffort'],date=ref['created'][:10])
    return out
DATA=load()

def spec(model,p,i):
    source=DATA[p,model]
    q=source['questions'][i]
    path,body=native.request(p,model,[dict(role='user',content=q['prompt'])])
    if p=='responses':
        body.update(reasoning={'effort':source['effort']},max_output_tokens=128)
    else:
        body.update(reasoning_effort=source['effort'],max_completion_tokens=128)
    return dict(path=path,body=body),q

def normalize(text):
    return unicodedata.normalize('NFKC',text).strip().strip('.。!！*\'" ').lower()

