"""单币种、逐请求结算。只读核对，禁止跨来源分摊。"""
from decimal import Decimal, ROUND_HALF_UP, localcontext
from collections import defaultdict
import csv, io, re

def money(v):
    if not re.fullmatch(r'\d{1,10}(?:\.\d{1,10})?',str(v)):
        raise ValueError('金额必须是非负十进制数，最多十位小数')
    return Decimal(str(v))

def meter(u, protocol):
    g=protocol=='gemini'
    names=('promptTokenCount','cachedContentTokenCount','candidatesTokenCount','totalTokenCount') if g else ('prompt_tokens','cached_tokens','completion_tokens','total_tokens')
    inp,cache,out,total=(u.get(k) for k in names)
    notes=[]
    if protocol=='responses':
        inp,out=u.get('input_tokens'),u.get('output_tokens')
    w5=w60=created=None
    if protocol=='messages':
        created=u.get('cache_creation_input_tokens')
        w5,w60=u.get('ephemeral_5m_input_tokens'),u.get('ephemeral_1h_input_tokens')
        if created is None and None not in (w5,w60):created=w5+w60
        inp,out=u.get('input_tokens'),u.get('output_tokens')
        cache=u.get('cache_read_input_tokens')
        if inp is not None:inp+=(cache or 0)+(created or 0)
    if protocol=='chat':
        for k,n in [('input_tokens',inp),('output_tokens',out)]:
            if k in u and n is not None and n!=u[k]:notes.append(k+' 与主字段冲突')
    if g and out is not None:
        out+=u.get('thoughtsTokenCount',0)
    if not u:notes.append('用量缺失')
    elif inp is None or out is None:notes.append('输入或输出缺失')
    if cache is None and u:notes.append('缓存未报告')
    if total is None and u and protocol!='messages':notes.append('总量未报告')
    invalid=any(type(v)!=int or v<0 for v in u.values())
    if protocol=='messages' and u and cache is None:invalid=True
    if protocol=='messages' and (created or w5 or w60):
        if None in (w5,w60,created) or w5+w60!=created:
            notes.append('写入时长缺失或分项不平');invalid=True
    if cache is not None and inp is not None and cache>inp:invalid=True
    if g and u.get('toolUsePromptTokenCount'):
        notes.append('工具输入需独立计价')
        invalid=True
    if None not in (total,inp,out) and inp+out!=total:
        notes.append('总量不平')
        invalid=True
    if invalid:notes.append('暂停估价')
    return dict(input=inp,write5=w5,write60=w60,created=created,cache=cache,output=out,total=total,notes=notes,invalid=invalid)

def reconcile(report, options):
    fields=['input','cache','output','factor']
    rates=None
    card=options.get('card')
    if card:
        if card.get('currency') not in ('USD','CNY') or not re.fullmatch(r'[\w.-]{1,32}',card.get('version','')):
            raise ValueError('请填写价卡版本和币种')
        rates=[money(card.get(k)) for k in fields]
        writes=[money(card[k]) if card.get(k) not in (None,'') else None for k in ('write5','write60')]
        if not rates[-1]:raise ValueError('倍率必须大于零')
    ledger=defaultdict(list)
    ids=set()
    raw=options.get('csv','').strip().lstrip('\ufeff')
    if raw:
        if len(raw)>500000:raise ValueError('账单超过 500 KB')
        reader=csv.DictReader(io.StringIO(raw))
        if reader.fieldnames!=['batch','seq','tx','type','amount','currency']:
            raise ValueError('请使用本批次的 CSV 模板')
        for line in reader:
            if line['batch']!=report['id'] or not card or line['currency']!=card['currency']:
                raise ValueError('批次或币种不匹配，请核对价卡')
            tx=line['tx']
            if not tx or tx in ids:raise ValueError('流水编号缺失或重复，未执行对账')
            ids.add(tx)
            if line['type'] not in ('charge','refund','pending'):raise ValueError('流水类型应为 charge、refund 或 pending')
            if not str(line['seq']).isdigit():raise ValueError('请求编号应为整数')
            ledger[int(line['seq'])].append((line['type'],money(line['amount'])))
    model=options.get('model')
    if card and not model and len({r['model'] for r in report['rows'] if r['kind']=='生成'})>1:
        raise ValueError('不同型号需独立设置价卡')
    scope=options.get('side','relay')
    if scope not in ('relay','official'):raise ValueError('来源无效')
    rows=[]
    expected=actual=compared=paid=Decimal(0)
    with localcontext() as context:
        context.prec=60
        for r in report['rows']:
            if r['kind'] not in ('生成','验真','专项','首次试连','兼容复测') or r.get('side','relay')!=scope or (model and model!=r['model']):continue
            row=meter(r['usage'],r.get('protocol') or report['protocol'])
            a,c,b=row['input'],row['cache'],row['output']
            fee=net=diff=None
            if rates and not row['invalid'] and None not in (a,b) and (c!=None or rates[0]==rates[1]):
                sizes=[row['write5'] or 0,row['write60'] or 0]
                if any(n and price is None for n,price in zip(sizes,writes)):
                    row['notes'].append('缺少对应时长的缓存写入单价')
                else:
                    normal=a-(c or 0)-sum(sizes)
                    charge=normal*rates[0]+(c or 0)*rates[1]+b*rates[2]+sum(n*(price or 0) for n,price in zip(sizes,writes))
                    fee=(charge*rates[3]/1000000).quantize(Decimal('0.00000001'),rounding=ROUND_HALF_UP)
                    expected+=fee
            bills=ledger.pop(r['seq'],[])
            state='待流水' if fee!=None else '待核'
            if bills:
                if any(k=='pending' for k,v in bills):state='待结算'
                elif sum(k=='charge' for k,v in bills)>1:state='多笔扣款待核'
                else:
                    net=sum(v if k=='charge' else -v for k,v in bills)
                    actual+=net
                    if fee!=None:
                        diff=net-fee
                        compared+=fee
                        paid+=net
                        state='金额差异' if diff else '金额一致'
                    else:state='缺可比估价'
            fmt=lambda v:None if v==None else format(v,'f')
            rows.append(dict(**row,seq=r['seq'],model=r['model'],result=r['result'],fee=fmt(fee),net=fmt(net),diff=fmt(diff),state=state))
    return dict(rows=rows,priced=sum(r['fee']!=None for r in rows),matched=sum(r['diff']!=None for r in rows),
                unmatched=sorted(ledger),expected=fmt(expected) if rows else None,actual=fmt(actual) if rows else None,
                delta=fmt(paid-compared) if rows else None,card=card,side=scope,model=model,batch=report['id'],mode=report['mode'],version='ledger-1')

