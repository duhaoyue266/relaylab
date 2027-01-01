"""Group-wide preflight reservations. Never imply a provider-side spending limit."""
import asyncio,json,time
from contextvars import ContextVar
from decimal import Decimal
from .ledger import money

current=ContextVar('oneclick_budget',default=None)

def parse(options):
    if not isinstance(options,dict):raise ValueError()
    count=options.get('inputs',2000000)
    minutes=options.get('minutes',90)
    if type(count)!=int or not 1<=count<=10000000 or type(minutes)!=int or not 1<=minutes<=360:raise ValueError()
    cfg=dict(inputs=count,minutes=minutes)
    if options.get('amount') not in (None,''):
        for k in ('amount','input','output'):
            v=money(options.get(k))
            if v<=0:raise ValueError()
            cfg[k]=str(v)
        if options.get('currency') not in ('USD','CNY'):raise ValueError()
        cfg['currency']=options['currency']
    return cfg

class Guard:
    def __init__(self,cfg):
        self.cfg=cfg
        self.start=time.monotonic()
        self.input=0
        self.amount=Decimal(0)
        self.calls=0
        self.reason=None
        self.report=None

    def publish(self):
        if self.report is not None:
            self.report['reservation']=dict(config=self.cfg,input=self.input,calls=self.calls,
                amount=str(self.amount) if 'amount' in self.cfg else None,reason=self.reason)

    def reserve(self,body):
        if self.reason:return False
        size=len(json.dumps(body,ensure_ascii=False,separators=(',',':')).encode())
        # Budget in UTF-8 bytes, including base64 and protocol overhead.
        inc=size+128
        output=body.get('generationConfig',{}).get('maxOutputTokens') or body.get('max_output_tokens') or body.get('max_completion_tokens') or body.get('max_tokens') or 2048
        cfg=self.cfg
        charge=(inc*Decimal(cfg.get('input','0'))+output*Decimal(cfg.get('output','0')))/1000000
        if time.monotonic()-self.start>=cfg['minutes']*60:self.reason='整组时间预算已到'
        elif self.input+inc>cfg['inputs']:self.reason='下一请求超出整组输入预留'
        elif 'amount' in cfg and self.amount+charge>Decimal(cfg['amount']):self.reason='下一请求超出整组估价预算'
        elif self.report and len(self.report['rows'])>=self.report['budget']:self.reason='型号请求上限已到'
        else:
            self.input+=inc
            self.amount+=charge
            self.calls+=1
        self.publish()
        return not self.reason

def permit(body):
    guard=current.get()
    return not guard or guard.reserve(body)

async def execute(process,group,jobs,url,key,event,active,save,run,cfg,after=None):
    guard=Guard(cfg)
    token=current.set(guard)
    async def bounded(d,*args,**kwargs):
        guard.report=d
        await run(d,*args,**kwargs)
        if guard.reason:
            d['state']='预算暂停'
            event.set()
            save(d)
    try:
        async with asyncio.timeout(cfg['minutes']*60):
            await process(group,jobs,url,key,event,active,save,bounded)
            if after and not event.is_set() and not guard.reason:after()
    except TimeoutError:
        guard.reason='整组时间预算已到'
        event.set()
    finally:
        current.reset(token)
        if guard.reason:
            for d,_ in jobs:
                if d['state'] in ('运行中','排队中','已取消','预算暂停'):
                    d['state']='预算暂停'
                    guard.report=d
                    guard.publish()
                    for r in d['rows']:
                        if r['result']=='发送中':r['result']='预算中止，结算待核'
                    save(d)
        active.pop(group,None)
