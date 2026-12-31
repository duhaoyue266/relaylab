"""Resolve a bounded, same-origin plan for each selected model."""
from urllib.parse import urlsplit
from . import standards,native,community,enrollment,engine

def declared(row):
    result=[]
    for field in ['supported_endpoint_types','supported_endpoints','endpoints','supported_api_formats','supported_protocols']:
        kinds=row.get(field) or []
        if isinstance(kinds,str):kinds=[kinds]
        if isinstance(kinds,dict):kinds=[k for k,v in kinds.items() if v]
        if not isinstance(kinds,list):continue
        for kind in kinds:
            if isinstance(kind,dict):kind=kind.get('type') or kind.get('path') or kind.get('name')
            k=str(kind).lower()
            if 'responses' in k:p='responses'
            elif 'messages' in k or 'anthropic' in k or 'claude' in k:p='messages'
            elif 'gemini' in k or 'generatecontent' in k:p='gemini'
            elif 'chat' in k or k=='openai':p='chat'
            else:continue
            if p not in result:result.append(p)
    return result

def candidates(root,model,primary,hints):
    host=urlsplit(root).hostname
    if host=='api.openai.com':return list(dict.fromkeys([primary,'responses','chat'])) if primary in ('chat','responses') else ['responses','chat']
    if host=='api.anthropic.com':return ['messages']
    if host=='generativelanguage.googleapis.com':return ['gemini']
    family=engine.profile(model,primary)['family']
    extra={'Gemini':['gemini','chat'],'Claude':['messages','chat'],'GPT':['responses','chat']}.get(family,['chat','responses'])
    return list(dict.fromkeys([primary,*hints,*extra]))[:3]

def plan(root,model,p,refs):
    from . import special
    kind,base=refs.get((p,model),('none',{}))
    if enrollment.vendor(root,p):kind,base='enroll',{'id':'direct'}
    if kind=='none' and community.match(p,model):
        kind,base='public',community.match(p,model)
    if kind=='none' and standards.numeric(model,p):
        kind,base='numeric',{'id':standards.numeric(model,p)['model'],'maxTokens':2048}
    extra=6 if (p,model) in engine.secondary.DATA and kind!='enroll' else 0
    return dict(protocol=p,kind=kind,base=base.get('id'),tokens=base.get('maxTokens',1024),
                normal=2048,limit=len(special.plan(p,model))+3+extra+{'repeat':78,'numeric':42,'enroll':78,'dual':78,'single':38,'none':18,'public':19}[kind]),base

def bundle(root,model,p,hints,refs):
    plans=[plan(root,model,k,refs)[0] for k in candidates(root,model,p,hints)]
    return dict(protocol=plans[0]['protocol'],kind=plans[0]['kind'],plans=plans,
                limit=max(v['limit']+i for i,v in enumerate(plans)),
                normal=max(v['normal'] for v in plans),tokens=max(v['tokens'] for v in plans))
