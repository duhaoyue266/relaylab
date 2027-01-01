"""Compare a requested product with observed entry points. No routing changes."""
from fastapi import HTTPException
from . import engine

OPTIONS={
 'auto':('不限定','仅展示本次观察到的来源线索'),
 'vertex':('Vertex AI','Google Cloud Vertex AI'),
 'studio':('AI Studio','Google AI Studio（Gemini Developer API）'),
 'google':('正向 Gemini','允许 AI Studio 和 Vertex AI 两种来源混合'),
 'anthropic':('Anthropic API','Anthropic 原厂接口'),
 'bedrock':('Amazon Bedrock','AWS 托管的 Claude'),
 'claude':('正向 Claude','允许 Anthropic、Bedrock 和 Vertex AI'),
 'openai':('OpenAI API','OpenAI 原厂接口'),
 'azure':('Azure OpenAI','Microsoft Azure 托管的 OpenAI'),
 'gpt':('正向 GPT','允许 OpenAI 和 Azure OpenAI'),
 'deepseek':('DeepSeek API','DeepSeek 原厂接口'),
 'dashscope':('阿里云百炼','通义千问 DashScope 接口'),
 'router':('OpenRouter','指定 OpenRouter 入口，后续路由未知')}
FAMILIES={'DeepSeek':['deepseek'],'Qwen':['dashscope'],'Gemini':['vertex','studio','google'],'Claude':['anthropic','bedrock','vertex','claude'],
          'GPT':['openai','azure','gpt']}
ENTRIES={'Google Cloud':'vertex','Gemini Developer API':'studio','Anthropic':'anthropic','AWS Bedrock':'bedrock',
         'DeepSeek API':'deepseek','阿里云百炼':'dashscope','OpenAI':'openai','Azure OpenAI':'azure','OpenRouter':'router'}
ALLOW={'google':('vertex','studio'),'claude':('anthropic','bedrock','vertex'),'gpt':('openai','azure')}

def family(model):
    return engine.profile(model,'chat')['family']

def options(model):
    return ['auto',*FAMILIES.get(family(model),[]),'router']

def apply(jobs,requested):
    if not isinstance(requested,dict):raise HTTPException(400,'请按模型选择期望渠道')
    if set(requested)-{d['models'][0] for d,_ in jobs}:raise HTTPException(400,'请重新选择测评型号')
    for d,_ in jobs:
        m=d['models'][0]
        code=requested.get(m,'auto')
        if code not in options(m):raise HTTPException(400,'期望渠道与模型系列不匹配')
        d['expectedChannel']=code

def observe(r,obj):
    meta=obj.get('usageMetadata')
    if isinstance(meta,dict) and meta.get('trafficType') in ('ON_DEMAND','PROVISIONED_THROUGHPUT','PROVISIONED_THROUGHPUT_OVERAGE'):
        r['trafficType']=meta['trafficType']

def compare(d):
    code=d['expectedChannel']
    rows=[r for r in d['rows'] if r.get('status')==200 and not r.get('diagnosis') and r.get('result') in ('通过','已采样','参考相符')]
    entry=ENTRIES.get(d.get('origin'))
    seen=sum(bool(r.get('trafficType')) for r in rows)
    allowed=ALLOW.get(code,(code,))
    label='待核实'
    detail='中转入口未提供足够的上游证据'
    if d['mode']!='真实调用':detail='模拟记录不验证来源'
    elif not rows:detail='没有可供核对的有效响应'
    elif entry:
        detail='请求入口为 '+OPTIONS[entry][0]+'，仅核对入口，不证明后续路由'
        if entry=='router' and code!='router':label='待核实'
        else:label='入口相符' if entry in allowed else '入口不符'
    elif seen and family(d['models'][0])=='Gemini':
        detail=f'{seen}/{len(rows)} 个有效响应含 Vertex AI 流量标记，网关可改写此字段'
        label='线索相符' if 'vertex' in allowed else '线索有差异' if code=='studio' else '待核实'
    if code=='auto':label='未限定'
    return dict(code=code,name=OPTIONS[code][0],label=label,detail=detail,samples=len(rows),signals=seen)
