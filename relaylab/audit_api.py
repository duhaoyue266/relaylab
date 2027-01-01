import asyncio,json
from fastapi import Request,HTTPException
from . import ledger,pair

def register(app,db,save,active,consume):
    async def worker(d,x,event):
        try:
            async with asyncio.timeout(3600):
                await pair.execute(d,x,event,save,consume)
        except TimeoutError:d['state']='已到批次时限'
        except Exception:d['state']='执行异常'
        finally:
            active.clear()
            save(d)

    @app.post('/pair')
    async def start_pair(req:Request):
        if active:raise HTTPException(409,'已有任务运行')
        x=await req.json()
        try:d=pair.create(x)
        except (ValueError,KeyError,AttributeError,TypeError):raise HTTPException(400,'请检查型号、独立密钥、地址及授权')
        if active:raise HTTPException(409,'已有任务运行')
        save(d)
        event=active[d['id']]=asyncio.Event()
        asyncio.create_task(worker(d,x,event))
        return {'id':d['id']}

    @app.post('/ledger')
    async def check(req:Request):
        opts=await req.json()
        found=db.execute('select data from reports where id=?',(opts.get('batch'),)).fetchone()
        if not found:raise HTTPException(404,'批次不存在')
        try:
            d=json.loads(found[0])
            result=ledger.reconcile(d,opts)
            if d.get('check') and d['state']=='已完成' and opts.get('csv') and opts.get('apply') and result['side']=='relay' and result['rows']:
                mismatch=any(r['state']=='金额差异' for r in result['rows'])
                complete=(result['matched']>0 and result['resolved']==len(d['rows']) and not result['unmatched']
                          and not any('成功请求输入为零，需复核' in r['notes'] or any('冲突' in s for s in r['notes']) for r in result['rows']))
                status='有差额' if mismatch else '一致' if complete else '未完整'
                d.setdefault('settlements',[]).append(dict(status=status,card=result['card'],matched=result['matched'],resolved=result['resolved'],delta=result['delta'],rows=result['rows']))
                save(d)
                result['applied']=status
            return result
        except (TypeError,ValueError,KeyError,AttributeError,ArithmeticError):raise HTTPException(400,'请核对 CSV 格式、批次、唯一流水号、币种、价格和倍率')

