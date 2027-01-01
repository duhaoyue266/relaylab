function serviceOptions(){
 const price=i=>`<div style="display:flex;gap:8px"><label>输入 / 百万<input id="rateIn${i}" inputmode="decimal" placeholder="可选"></label><label>输出 / 百万<input id="rateOut${i}" inputmode="decimal" placeholder="可选"></label></div>`
 const peer=i=>`<details style="margin-top:10px"><summary>＋ 对比渠道 ${i===1?'B':'C'}</summary><label>HTTPS 地址<input id="peerUrl${i}" type="url" oninput="$('peerKey${i}').value='';updateCost()" placeholder="https://api.example.com"></label><label>独立密钥<input id="peerKey${i}" type="password" autocomplete="off"></label>${price(i)}</details>`
 return `<details style="margin:14px 0"><summary>性能与渠道横评 · 可选</summary>
 <label><input type="checkbox" style="width:auto;height:auto" id="ladder" onchange="updateCost()"> 1 → 2 → 4 路并发，最多加 8 次</label>
 <label>持续稳定性与缓存<select id="hours" onchange="updateCost()"><option value="0">只做本轮测速</option><option value="6">6 小时 · 最多 21 次</option><option value="24">24 小时 · 最多 75 次</option></select></label>
 <p class="hint">限已授权 HTTPS 渠道。限流即停止升档，最多一次冷却后检查。后台每小时测一次流式和缓存读写，密钥仅驻留内存，重启停止。后台周期独立于前台时间上限，提前预留输入和金额预算。</p>
 <details><summary>同型号横评与报价</summary>
 <p class="hint">主渠道为 A，只选一个型号。各渠道独立读取目录，全部包含该型号才能开始。可选填同币种的实际合同单价。</p>
 <label>报价币种<select id="quoteUnit"><option>USD</option><option>CNY</option></select></label>
 <b>渠道 A</b>${price(0)}${peer(1)}${peer(2)}</details></details>`
}
function priceOf(i){
 const input=$('rateIn'+i).value.trim(),output=$('rateOut'+i).value.trim()
 if(!input&&!output)return null
 if(!input||!output||!(Number(input)>=0&&Number(output)>=0&&Number(input)+Number(output)>0))throw Error('请核对渠道输入和输出单价')
 return {input,output,currency:$('quoteUnit').value}
}
async function servicePayload(data){
 const ladder=$('ladder').checked,hours=Number($('hours').value)
 const peers=[1,2].filter(i=>$('peerUrl'+i).value.trim()||$('peerKey'+i).value)
 data.quote=priceOf(0)
 if(!data.bank&&!ladder&&!hours&&!peers.length)return true
 if(peers.length&&chosen.length!==1)throw Error('横评时请只选择一个共同型号')
 const destinations=[$('url').value.trim(),...peers.map(i=>$('peerUrl'+i).value.trim())]
 const keys=[data.key,...peers.map(i=>$('peerKey'+i).value.trim())]
 if(destinations.some(u=>!u.startsWith('https://'))||keys.some(k=>!k)||new Set(keys).size!==keys.length)throw Error('请使用 HTTPS 和各渠道独立的密钥')
 if(new Set(destinations.map(u=>new URL(u).origin)).size!==destinations.length)throw Error('对比渠道需要不同的服务地址')
 const version=lookupVersion
 data.models=chosen.slice()
 data.peers=[]
 let base=choices.filter(x=>data.models.includes(x.id)).reduce((n,x)=>n+x.limit,0)
 for(const [j,i] of peers.entries()){
   const key=keys[j+1],url=destinations[j+1],quote=priceOf(i)
   const q=await api('catalogue',{url,key})
   const match=q.models.find(m=>m.id===data.models[0])
   if(!match)throw Error(new URL(url).host+' 未列出同名型号，未发起测评')
   base+=match.limit
   data.peers.push({ticket:q.ticket,key,quote})
 }
 if(lookupVersion!==version||!$('begin')||peers.some((i,j)=>$('peerUrl'+i).value.trim()!==destinations[j+1]||$('peerKey'+i).value.trim()!==keys[j+1]))throw Error('配置已变化，请重新开始')
 const n=destinations.length*data.models.length
 if(data.bank!==$('businessBank').value)throw Error('题库已变更，请重新开始')
 const questions=businessCount()*n
 const extra=(ladder?8:0)*n+questions,bg=hours?(hours+1)*3*n:0
 data.sendQuestions=!!data.bank
 data.performance={ladder,hours,authorized:true}
 return confirm((questions?'将发送所选题库的题面至下列渠道，共 '+questions+' 次，预期答案留在测评服务。请确认题面已脱敏。\n':'')+'确认已获这些渠道的测试授权？\n'+destinations.map(u=>new URL(u).host).join('、')+'\n前台最多 '+(base+extra)+' 次请求'+(ladder?'，峰值并发 4':'')+'。后台 '+hours+' 小时最多 '+bg+' 次。合计最多 '+(base+extra+bg)+' 次，按渠道实扣收费。')
}
function perfFacts(d){
 const f={},p=d.performance,c=d.perf,w=d.series
 if(!p)return f
 f['测速口径']='80 个顺序数字，三次串行。字符速度按首末可见片段，Token 速度按上报输出除以端到端时间。'
 for(const t of p.levels)f['并发 '+t.level+' 路']=t.ok+'/'+t.n+' 完整 · 按时 '+t.onTime+' · 限流 '+t.limited+' · 整档 '+t.waveMs+' ms · '+(t.rps??'—')+' 成功请求/秒'
 if(c.ladder)f['恢复检查']=c.recovery?c.recovery+' · 冷却 '+c.retrySeconds+' 秒':c.stop||'未触发恢复检查'
 if(c.notice)f['监控提示']=c.notice
 if(w)f['持续观察']=seriesText(w)
 if(d.comparison)for(const t of d.comparison.items)f['横评 '+t.label]=[t.labelGrade,(t.score??'—')+' 分',(t.tps??'—')+' Token/s',t.price==null?'无报价':t.price+' '+t.currency+' / 标准请求','横评分 '+(t.index??'—'),t.paid].join(' · ')
 return f
}
function seriesText(w){
 return w.state+' · 观测跨度 '+w.span+' 小时 · 按时 '+w.onTime+'/'+w.samples+(w.interval95?'（95% 描述区间 '+w.interval95.map(v=>(v*100).toFixed(1)+'%').join('–')+'）':'')+' · 最长连续异常 '+w.longest+' 轮 · '+(!w.cache?'短窗口已跳过缓存':w.eligible?'缓存复用 '+w.hits+'/'+w.eligible:'缓存证据不足')
}
function perfPanel(d){
 const p=d.performance,x=d.comparison,w=d.series,c=d.perf
 if(!p)return ''
 let html=''
 if(x){
  const rows=x.items.map(t=>'<tr>'+[t.label,names[t.protocol],(t.score??'—')+' · '+t.labelGrade,t.coverage==null?'—':t.coverage+'%',t.ttft,t.tps,t.cps,t.price==null?'—':t.price+' '+t.currency,t.value,t.index,t.paid].map(cell).join('')+'</tr>')
  html+='<details open><summary>同型号横评 · '+x.items.length+' 个渠道</summary>'+grid(['渠道','协议','质量','覆盖','首答 ms','Token/s','字符/s','标准价','分/金额','横评分','账单'],rows)+'<p class="hint">按报价计算 1000 输入 + 500 输出，不含缓存、独立费用。'+(x.ranked?'按横评分排列，质量分占 90%，另加 10 × 最低标准价 ÷ 本渠道标准价。仅用于本组比较，不改变验收结论。':'未完成、口径不同或缺少同币种报价时不计算性价比。')+'</p></details>'
 }
 const rows=[p.base,...p.levels].map(t=>'<tr>'+[t.level?t.level+' 路':'串行',t.ok+'/'+t.n,t.onTime,t.ttft,t.latency,t.cps,t.tps,t.limited,t.rps??'—'].map(cell).join('')+'</tr>')
 html+='<details style="margin:12px 0"><summary>性能 · '+(p.base.cps??'—')+' 字符/秒 · '+(p.base.tps??'—')+' Token/s</summary>'+grid(['档位','通过','按时','首答 ms','总时长 ms','字符/s','Token/s','限流','成功/秒'],rows)+'<p class="hint">各档展示成功响应中位数。Token/s 含等待时间及上报的思考用量，不等同于可见解码速度。无分段或用量不足时留空。</p><p>'+esc(c.recovery||c.stop||'')+'</p></details>'
 if(w||c.notice)html+='<p class="hint">'+esc(w?seriesText(w):c.notice)+' <button class="plain" onclick="watches()">查看监控 ›</button></p>'
 return html
}
