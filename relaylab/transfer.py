"""Local operator only. Accept files exclusively from your own trusted Google collector."""
import argparse,hashlib,json,re,sqlite3,time
from datetime import datetime
from pathlib import Path
from . import bank,calibration,enrollment,standards

def pack(db):
    samples=[]
    for raw, in db.execute("select data from reports where json_extract(data,'$.captureOnly')=1"):
        d=json.loads(raw)
        if (d.get('transferred') or d.get('state')!='已完成' or d.get('check')!='enroll' or
            d.get('protocol')!='gemini' or d.get('mode')!='真实调用' or d.get('bankDigest')!=bank.DIGEST or
            d.get('channel')!=hashlib.sha256(calibration.GOOGLE.encode()).hexdigest()[:16] or
            not 0<=time.time()-d['epoch']<72*3600):continue
        row=enrollment.snapshot(d)
        if row:
            row['reserved']=bool(d.get('reservedBlind'))
            samples.append(row)
    return dict(bank=bank.DIGEST,method=standards.METHOD,records=samples)

def restore(row):
    model=row['model']
    if not re.fullmatch(r'gemini-[a-zA-Z0-9_.-]{1,120}',model) or row['p']!='gemini':raise ValueError('型号或协议异常')
    if not all(re.fullmatch('[0-9a-f]{16}',row[k]) for k in ('id','version')):raise ValueError('无效批次')
    if not 0<=time.time()-row['ts']<72*3600:raise ValueError('时间无效或批次已过期')
    if not isinstance(row['answers'],list) or len(row['answers'])!=bank.SIZE:raise ValueError('题数错误')
    d=calibration.prepare([(model,{'limit':63},[({'protocol':'gemini','kind':'enroll'},{'id':'direct'})])],calibration.GOOGLE,1)[1][0][0]
    d.update(id=row['id'],date=datetime.fromtimestamp(row['ts']).strftime('%Y-%m-%d %H:%M'),epoch=row['ts'],
             state='已完成',enrolled=True,transferred=True,name=model+' · 管理员迁入',bankDigest=bank.DIGEST)
    d.pop('group')
    if row.get('reserved') is True:d['reservedBlind']=True
    def record(title,**fields):
        d['rows'].append(dict(model=model,kind='验真',seq=len(d['rows'])+1,time=datetime.fromtimestamp(row['ts']).isoformat(),
                              case=title,ms=None,ttft=None,status=None,result='已采样',**fields))
    counts=row.get('meter')
    if counts is not None:
        if len(counts)!=3 or not all(type(n)==int and 0<n<100000 for n in counts) or not counts[0]<counts[1]<counts[2]:raise ValueError('无效计量')
        for i,n in enumerate(counts):
            record('迁入计量',task='meter',index=i,template=standards.tag(standards.PROMPTS[i]),version_hash=row['version'],usage=dict(promptTokenCount=n))
    for i,(seed,choice) in enumerate(zip(enrollment.seeds('gemini'),row['answers'])):
        if choice!=None and choice not in bank.item(i)[2]:raise ValueError('选项不匹配')
        record(bank.item(i)[0],pair=i+1,seed=seed,valid=choice!=None,choice=choice,returned_hash=row['version'],usage={})
    if not enrollment.snapshot(d):raise ValueError('有效样本不足')
    return d

def install(db,payload):
    if payload['bank']!=bank.DIGEST or payload['method']!=standards.METHOD:raise ValueError('题库或计量版本不匹配')
    reports=[restore(row) for row in payload['records']]
    inserted=0
    with db:
        for d in reports:
            inserted+=db.execute('insert or ignore into reports(id,data) values(?,?)',(d['id'],json.dumps(d,allow_nan=False))).rowcount
    return inserted

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['export','import-trusted'])
    parser.add_argument('database',type=Path)
    parser.add_argument('file',type=Path)
    args=parser.parse_args()
    if not args.database.is_file():parser.error('缺少现有数据库')
    db=sqlite3.connect(args.database)
    try:
        if args.action=='export':
            payload=pack(db)
            with args.file.open('x',encoding='utf8') as f:json.dump(payload,f)
            print('导出批次',len(payload['records']))
        else:
            if args.file.stat().st_size>4000000:parser.error('文件过大')
            print('新增批次',install(db,json.loads(args.file.read_text(encoding='utf8'))))
    finally:db.close()

if __name__=='__main__':main()
