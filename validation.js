function validationRate(v,interval=false){
 if(!v?.n)return '无样本'
 const pct=x=>(100*x).toFixed(1)+'%'
 return pct(v.rate)+' ('+v.k+'/'+v.n+')'+(interval?' · '+v.interval.map(pct).join('–'):'')
}
function validationMetrics(m,real){
 const rows=[['误报率',m.fp],['漏报率',m.fn],['替换漏报',m.replacementMiss],['掺水漏报',m.mixMiss],['含弃判的异常未检出',m.undetected],['三分类准确率',m.accuracy],['弃判率',m.abstain]]
 return grid(['指标',real?'比率 · 95% 描述区间':'回放比率'],rows.map(([k,v])=>'<tr>'+cell(k)+cell(validationRate(v,real))+'</tr>'))+
 grid(['已知标签','一致','替换','混合','弃判'],Object.entries(m.matrix).map(([k,v])=>'<tr>'+[({same:'同源',different:'替换',mixed:'混合'})[k],v.consistent,v.different,v.mixed,v.abstain].map(cell).join('')+'</tr>'))
}
async function validationPanel(){
 const data=await api('validation')
 const groups=data.direct,c=data.cross
 const eligible=list.filter(d=>d.mode==='真实调用'&&d.check&&!d.origin&&!d.captureOnly&&d.state==='已完成'&&d.grade.points!=null)
 const select=groups.map((g,i)=>'<option value="'+i+'">'+esc(g.model)+' · '+esc(g.protocol)+'</option>').join('')
 const replay=data.replays.map(r=>`<details><summary>${esc(r.model)} → ${esc(r.other)} · ${r.pairs} 对留出样本 · ${r.calibrated?'独立校准':'试验阈值'}</summary>
 ${validationMetrics(r.metrics,false)}
 ${grid(['设定替换占比','批次','异常未检出（含弃判）','弃判'],r.byRate.map(v=>'<tr>'+[v.rate+'%',v.metrics.n,validationRate(v.metrics.undetected),validationRate(v.metrics.abstain)].map(cell).join('')+'</tr>'))}
 ${grid(['路由方式','批次','异常未检出（含弃判）'],r.byPattern.map(v=>'<tr>'+[({random:'随机',block:'连续区段',switch:'后段切换',session:'按会话'})[v.pattern],v.metrics.n,validationRate(v.metrics.undetected)].map(cell).join('')+'</tr>'))}</details>`).join('')
 pop('准确率与校准',`<p class="hint">原厂样本、真实盲测、受控回放、玄石对照分开统计。这里的操作不会自动调用付费渠道。</p>
 <div class="grid">${box('有效参考',groups.reduce((s,g)=>s+g.rounds,0),'72 小时内同版本')+box('真实盲测',data.blind.reduce((s,g)=>s+g.metrics.n,0),'已揭盲且有标签')+box('玄石配对',c.n,'同型号单项')+box('权重复核',data.weights.length,'独立验收分组')}</div>
 <button id="exportValidation">导出内部统计 JSON</button>
 <details open><summary>原厂数据积累</summary>
 <p>每型号至少两轮参考。双型号各三轮可留出最后一轮做回放。已完成阈值校准后，可为两个型号分别追加独立留出轮。</p>
 ${groups.length?grid(['型号','协议','参考轮','留出','迁入','稳定题','状态'],groups.map(g=>'<tr>'+[g.model,g.protocol,g.rounds,g.reserved,g.imported,g.useful,g.needed?'待补 '+g.needed+' 轮':g.calibrated?'已校准':g.peer?'试验阈值':'待配对'].map(cell).join('')+'</tr>')):'<p class="price">暂无有效参考。可以在能连接 Google 的可信设备采集后迁入。</p>'}
 <div class="flex"><button onclick="modal.close();captureGoogle()">采集 Gemini</button><button id="packOut">导出有效直采</button><button id="packIn">导入可信采集包</button><input hidden type="file" accept=".json" id="packFile"></div>
 <details><summary>历史积累（含过期）</summary>${grid(['日期','型号','协议','来源','用途','轮数'],data.archive.map(a=>'<tr>'+[a.date,a.model,a.protocol,a.source,a.role,a.count].map(cell).join('')+'</tr>'))}</details></details>
 <details><summary>模型替换与掺水盲测</summary>
 <p>真实项目需在揭盲前冻结预测。标签由管理员根据独立路由记录提供。误报、漏报只在可判批次中计算，同时报告弃判。</p>
 <button onclick="modal.close();routePage('experiment')">进入盲测实验</button>
 ${data.blind.map(b=>'<h3>'+esc(b.model)+' / '+esc(b.other)+' · '+(b.calibrated?'已校准':'试验阈值')+'</h3><p>待揭盲 '+b.pending+' · 校验失败 '+b.invalid+' · 标签不可用 '+b.metrics.excluded+'</p>'+validationMetrics(b.metrics,true)).join('')||'<p>尚无已冻结的真实项目。</p>'}
 <h3>留出回放</h3><p>使用独立原厂答卷组合已知比例，同一对样本可以生成多个相关场景。回放结果不能视为线上准确率。</p>
 <div class="flex"><select id="baseA">${select}</select><select id="baseB">${select}</select><button id="replayGo">运行回放</button></div>${replay}</details>
 <details><summary>玄石交叉验证与独立验收</summary>
 <p>仅限相同渠道、相同型号、相同协议、相差不超过一小时的单型号报告。不得把多型号合并分当成单型号分数。玄石分数不作为模型身份真值。</p>
 <label>本平台记录<select id="pairReportId">${eligible.map((d,i)=>'<option value="'+i+'">'+esc(d.date+' · '+d.models[0]+' · '+d.protocol+' · '+d.channel?.slice(0,8)+(data.reviewed.includes(d.id)?' · 已录入':''))+'</option>').join('')}</select></label>
 <div class="flex"><label>玄石分数（可选）<input type="number" min="0" max="100" id="externalScore"></label><label>玄石测评当地时间<input type="datetime-local" id="externalTime"></label></div>
 <label><input type="checkbox" id="sameTest"> 已核对同一渠道、型号和协议的独立报告</label>
 <p>玄石未通过项（可选）</p><div class="flex" style="flex-wrap:wrap">${data.failures.map(v=>'<label><input type="checkbox" name="extFail" value="'+esc(v)+'">'+esc(v)+'</label>').join('')}</div>
 <label>独立业务验收（可选）<select id="externalTruth"><option value="unknown">没有独立结论</option><option value="pass">通过</option><option value="fail">未通过</option></select></label>
 <select id="verifiedBy"><option value="">选择独立依据</option><option value="contract">合同验收记录</option><option value="audit">独立审计记录</option></select>
 <label><input type="checkbox" id="independent"> 业务验收依据独立于玄石和本平台分数</label>
 <button id="reviewGo">保存复核</button><button id="reviewDiscard">移除该报告的复核</button>
 <p>80 分为玄石通过线 · 判定一致 ${validationRate(c.agreement)} · 待复核 ${c.pending} · 本平台平均分差 ${c.bias??'—'} · 平均绝对差 ${c.mae??'—'}</p>
 ${grid(['型号','时间','相差分钟','本平台','玄石','未通过项'],c.pairs.map(r=>'<tr>'+[r.model,r.date,r.deltaMinutes,r.points,r.external,r.failed.join('、')].map(cell).join('')+'</tr>'))}</details>
 <details><summary>玄石失败项与本地证据</summary><p>以玄石未通过项为分母，列出本地同类扣分和无可比证据。检测方法可能不同。</p>${grid(['测项','玄石未通过','本地同类扣分','本地缺证据'],c.topics.map(t=>'<tr>'+[t.topic,t.external,t.both,t.unknown].map(cell).join('')+'</tr>'))}</details>
 <details><summary>综合评分权重 · 离线验证</summary><p>只使用独立验收记录，按渠道分训练和留出集。两组的通过与失败样本各需至少 10 条。候选只供复核，不自动改动生产分数。</p>
 ${data.weights.map(w=>'<h3>'+esc(w.cohort)+'</h3><p>训练 '+w.train+' · 留出 '+w.test+' · '+(w.candidate?esc(w.candidate)+(w.improved?' 有改善，待复核':' 未证实改善'):'样本不足')+'</p>'+grid(['留出结果','误放','误拒'],[w.current,w.challenger].filter(Boolean).map((a,i)=>'<tr>'+[i?'候选':'现行',validationRate(a.falseAccept),validationRate(a.falseReject)].map(cell).join('')+'</tr>'))).join('')||'<p>暂无独立验收标签。</p>'}</details>
 <p id="validationNotice" role="status"></p>`)
 const msg=$('validationNotice')
 const action=(id,fn)=>{$(id).onclick=async e=>{const btn=e.currentTarget;btn.disabled=true;try{await fn()}catch(err){msg.textContent=err.message}finally{btn.disabled=false}}}
 action('exportValidation',async()=>fileOut('validation-'+data.generated+'.json',JSON.stringify(data,null,2)))
 action('packOut',async()=>{const p=await api('validation',{action:'export'});if(!p.records.length)throw Error('暂无可导出的有效直采');fileOut('relaylab-samples.json',JSON.stringify(p))})
 $('packIn').onclick=()=>$('packFile').click()
 $('packFile').onchange=async e=>{
  try{
   const f=e.target.files[0]
   if(!f||!confirm('仅可导入自管采集设备的文件。导入后会影响真实评分，确认已核对来源？'))return
   if(f.size>3900000)throw Error('采集包过大')
   const x=await api('validation',{action:'import',trusted:true,payload:JSON.parse(await f.text())})
   await validationPanel();$('validationNotice').textContent='新增 '+x.inserted+' 轮'
  }catch(err){msg.textContent=err.message}
 }
 if(groups.length>1)$('baseB').selectedIndex=1
 action('replayGo',async()=>{
   const a=groups[$('baseA').selectedIndex],b=groups[$('baseB').selectedIndex]
   if(!a||!b||a.model===b.model||a.protocol!==b.protocol)throw Error('请选择同协议两个不同参考')
   await api('validation',{action:'replay',a:a.model,b:b.model,protocol:a.protocol})
   await validationPanel();$('validationNotice').textContent='留出回放已完成，展开盲测查看'
 })
 action('reviewDiscard',async()=>{
   const d=eligible[$('pairReportId').selectedIndex]
   if(!d||!data.reviewed.includes(d.id))throw Error('该报告没有复核')
   if(!confirm('移除此报告的玄石配对和独立验收标签？原测评不受影响。'))return
   await api('validation',{action:'discard',id:d.id})
   await validationPanel()
 })
 action('reviewGo',async()=>{
   const d=eligible[$('pairReportId').selectedIndex]
   if(!d)throw Error('暂无可配对的真实报告')
   if(data.reviewed.includes(d.id)&&!confirm('用当前填写的全部字段替换上次复核？'))return
   const at=Math.floor(new Date($('externalTime').value).getTime()/1000)
   const external=$('externalScore').value
   await api('validation',{action:'review',id:d.id,at,external:external===''?null:Number(external),matched:$('sameTest').checked,truth:$('externalTruth').value,independent:$('independent').checked,source:$('verifiedBy').value,failed:Array.from(modal.querySelectorAll('[name=extFail]:checked'),el=>el.value)})
   await validationPanel();$('validationNotice').textContent='复核已保存'
 })
}
