let routerData,routeTab='sim',routeProject='',routePattern='random',routeTimer,routeGeneration=0,routeSim=''
const calls={consistent:'符合 A 特征',mixed:'疑似混合',different:'偏向 B 特征',abstain:'证据不足'}
const truth={same:'纯 A',mixed:'混合',different:'纯 B',config:'同源异配置',unknown:'库外型号',unverified:'无真值 · 仅查看'}
const patterns={random:'随机请求',session:'会话成组',block:'连续时段',switch:'后段切换'}
const stages={A:'采集 A',B:'采集 B',AA:'复采 A',BB:'复采 B',null:'同源校准',blind:'匿名复核'}
const matchColors={A:'#00897b',B:'#dd8150',X:'#6a66ac','?':'#b33a48','-':'#dce2e9'}
const optionsFor=o=>Object.entries(o).map(([v,t])=>'<option value="'+v+'">'+esc(t)+'</option>').join('')
function projectNow(){return routerData.projects.find(x=>x.id===routeProject)||routerData.projects[0]}
function scoreText(r){return r.n?pct(r.k,r.n)+' · '+r.k+'/'+r.n:'样本不足'}
function gateCards(s){
 if(!s)return ''
 return '<div class="grid">'+box('同源误报',scoreText(s.fp),'95% 单侧上界 '+(s.fp.n?pct(s.fp.limits[1],1):'—'))+box('完全替换识别',scoreText(s.tp),'95% 单侧下界 '+(s.tp.n?pct(s.tp.limits[0],1):'—'))+box('混合识别',scoreText(s.mix),'含弃判，合并所有混入档位')+box('已知场景可判率',scoreText(s.cover),'纯 A、纯 B 和混合批次')+'</div>'+
 '<details><summary>查看混淆矩阵与准入条件</summary>'+grid(['揭盲真值',...Object.values(calls)],Object.entries(s.matrix).map(([k,counts])=>'<tr>'+cell(truth[k])+Object.keys(calls).map(c=>cell(counts[c])).join('')+'</tr>'))+
 '<p class="hint">'+s.gates.map((v,i)=>(v?'✓ ':'待满足 ')+['同源误报上界 ≤ 5%','完全替换检出下界 ≥ 90%','可判覆盖 ≥ 90%'][i]).join('　')+'。按完整批次计算；同源误报剔除弃判，完全替换须明确偏向 B。独立同分布假设未核实，不能自动放行。</p></details>'
}
function routeShell(){
 const tabs={sim:'混合路由演练',experiment:'双参考盲测',bank:'题库与方法'}
 page.innerHTML=`<div class="lab"><div class="flex"><h1>路由盲测</h1>${badge('研究模式')}<button class="primary end" onclick="newRoute()">＋ 新建双参考实验</button></div>
 <p class="muted">检查声明型号 A 是否出现候选型号 B 的行为特征。结果只描述测试样本。</p>
 <div style="margin:22px 0" class="flex">${Object.entries(tabs).map(([k,v])=>`<button class="${routeTab===k?'sel':''}" onclick="routePage('${k}')">${v}</button>`).join('')}</div><div id="routePane"></div></div>`
 if(routeTab==='bank'){
 $('routePane').innerHTML=`<section><h2>12 个题组 · 60 道双语选择题</h2><p>每组 5 个独立题面。按实验种子固定选项顺序，同一题在两端保持一致。四轮原厂采集后只保留各自答案稳定且 A、B 不同的题。至少保留 20 题、覆盖 6 组。</p><p class="muted">${routerData.bank} · ${routerData.digest}</p></section>
 <div class="tiles">${routerData.groups.map(g=>'<section><h2>'+esc(g.title)+'</h2><ol>'+g.items.map(v=>'<li>'+esc(v)+'</li>').join('')+'</ol></section>').join('')}</div>
 <section><h2>如何解释结果</h2><p>有效答案不足 90%、可分题中 A/B 覆盖低于 80% 或库外选择超过 15%，均弃判。B 匹配比例超过锁定阈值且至少有 3 个 B 证据时触发偏离。A、B 两侧均有充分证据才提示混合。</p><p>选择偏好可能随系统指令、缓存、版本、负载变化。相邻的 B 匹配仅为时序线索，不能证明供应商切换路由。独立账号、时段和未用于调参的题族仍需复验。旧版 20 对和新版 60 题互不混用。</p></section>`
 } else if(routeTab==='sim')renderSim()
 else renderProject()
}
async function routePage(tab=routeTab){
 view='routing';routeTab=tab;clearTimeout(routeTimer)
 const version=++routeGeneration
 try{
 const data=await api('routing')
 if(view!=='routing'||version!==routeGeneration)return
 routerData=data;routeShell()
 if(tab==='experiment'&&data.projects.some(x=>x.state==='运行中'))routeTimer=setTimeout(()=>{if(view==='routing')routePage('experiment')},1250)
 }catch(e){if(view==='routing')page.textContent=e.message}
}
async function simulate(){
 $('simgo').disabled=true
 try{
 const r=await api('routing/sim',{seed:Number($('seed').value),noise:Number($('noise').value)})
 routeSim=r.id;await routePage('sim')
 }catch(e){alert(e.message);if($('simgo'))$('simgo').disabled=false}
}
function renderSim(){
 const all=routerData.simulations,s=all.find(v=>v.id===routeSim)||all[0]
 $('routePane').innerHTML=`<section><div class="flex"><h2>已知比例压力测试</h2>${badge('纯模拟 · 零 API 费用')}<label class="end">随机种子 <input type="number" min="0" id="seed" style="width:120px" value="${s?.seed??481}"></label>
 <label>答案扰动率 <select id="noise">${[0,.04,.08,.15,.25].map(n=>`<option value="${n}" ${(s?.noise??.08)===n?'selected':''}>${Math.round(n*100)}%</option>`).join('')}</select></label><button class="primary" id="simgo" onclick="simulate()">运行演练</button></div>
 <p class="muted">程序构造两个虚拟来源，先用 60 批纯 A 记录校准，再随机打乱另 2,500 个批次判定。每批 60 次虚拟选择。与真实 API 性能无关。</p>
 ${s?`<div class="flex"><select onchange="routeSim=this.value;renderSim()">${all.map(v=>`<option value="${v.id}" ${v.id===s.id?'selected':''}>${v.date.replace('T',' ')} · ${v.noise*100}% 扰动</option>`).join('')}</select><button onclick="fileOut('simulation.json',JSON.stringify(routerData.simulations.find(v=>v.id==='${s.id}'),null,2))">导出模拟结果</button></div>`:''}</section>`
 if(!s||s.error){$('routePane').innerHTML+='<section>'+esc(s?.error||'点击运行演练，查看四种路由策略的识别曲线。')+'</section>';return}
 const filter=s.curves.filter(x=>x.pattern==routePattern||x.rate===0||x.rate===100).sort((a,b)=>a.rate-b.rate)
 $('routePane').innerHTML+=`<section><div class="flex"><h2>不同混入比例的检出表现</h2><select class="end" onchange="routePattern=this.value;renderSim()">${Object.entries(patterns).map(([k,v])=>`<option value="${k}" ${k==routePattern?'selected':''}>${v}</option>`).join('')}</select></div>
 <p class="muted">保留 ${s.useful} 道可分题 · ${s.families} 个题组 · 本轮锁定阈值 ${pct(s.calibration.threshold,1)} · 每档 ${s.reps} 批</p>
 ${grid(['已知 B 比例','检出偏离','偏离率','判为混合','弃判','未报警且未弃判'],filter.map(r=>`<tr>${cell(r.rate+'%')}<td style="min-width:160px;width:32%"><div class="track"><div style="width:${pct(r.alarm,r.n)}"></div></div></td>${cell(pct(r.alarm,r.n))}${cell(r.mixed+'/'+r.n)}${cell(r.abstain)}${cell(r.n-r.abstain-r.alarm)}</tr>`))}
 <p class="hint">偏离包括混合与偏向 B。0% 列表示误报，100% 为纯 B。两端控制批次由四种策略共享。会话成组每组 3 次。缺失 20% 的专项样本弃判 ${s.missing}/${s.reps} 批。</p></section><h2>合成盲测 · 不代表线上准确率</h2>${gateCards(s.summary)}${powerChart(s)}`
}
function powerChart(s){
 if(!s.power)return '<section>请重新运行演练以生成多轮对照。</section>'
 const rows=s.power.rows
 return `<section><h2>追加采样能改善检出吗？</h2>
 <p class="muted">独立预算实验 · 逐请求按概率混入 · 对照 60 / 180 / 300 次虚拟请求 · 每档 ${s.reps} 批</p>
 ${grid(['B 路由概率','1 轮报警','3 轮报警','5 轮报警','5 轮弃判'],[0,5,10,20,30,50,100,-1].map(rate=>{
 const a=rows.filter(v=>v.rate===rate)
 return '<tr>'+cell(rate<0?'同源配置变化':rate===0?'纯 A · 误报':rate+'%')+a.map(r=>cell(r.threshold==null?'未校准':pct(r.alarm,r.n))).join('')+cell(a[2].abstain+'/'+a[2].n)+'</tr>'
 }))}
 <p class="hint">单独使用探索规则 excess-1。假设四选一噪声均匀，用 B 匹配数减去其他选项数的一半，再除以入选题数。每档以独立的 60 批纯 A 综合记录设阈值，噪声校准不通过则弃判。各档取同一模拟序列的前缀，未向任何端点发出请求。此表不修改已锁定规则。</p></section>`
}
function newRoute(){
 pop('新建双参考实验',`<p class="hint">先登记两款可区分的模型。四轮参考采集各 60 次，盲测每批 60 次。新建本身不发送请求。</p>${labMode().replace('labCost()','void 0')}${protocolPicker().replace('labCost()','void 0')}
 <label>声明型号 A<input id="ra" value="demo-primary"></label><label>候选型号 B<input id="rb" value="demo-alternate"></label><label>固定环境代号<input id="rreg" value="local"></label>
 <button class="primary" onclick="sendRoute({action:'create',protocol:$('lp').value,live:$('lm').value==='live',a:$('ra').value,b:$('rb').value,region:$('rreg').value})">创建空实验</button>`)
}
async function sendRoute(payload){
 try{
 const r=await api('routing',{id:projectNow()?.id,...payload})
 if(r.id)routeProject=r.id
 if(modal.open)modal.close()
 await routePage('experiment')
 }catch(e){alert(e.message)}
}
function routeCollect(role){
 const d=projectNow(),blind=role==='blind'
 pop(stages[role],`<p class="hint">${badge(d.live?'真实调用':'隔离模拟')}　${esc(role.startsWith('B')?d.b:d.a)} · ${names[d.protocol]}。本次 60 次，${d.live?'每次输出预算 1024 Tokens，费用未知，串行间隔 3 秒。':'仅本地执行。'}</p>
 ${d.live?`${blind?'<label>待测 HTTPS 根地址<input id="rurl"></label>':'<p>固定原厂 '+hosts[d.protocol]+'</p>'}<label>本轮独立密钥<input id="rkey" type="password" autocomplete="off"></label><label><input id="rok" type="checkbox"> 目标已授权且已设置上游费用上限</label>`:blind?`<label>模拟 B 比例<select id="rate">${[0,5,10,20,30,50,100].map(r=>'<option value="'+r+'" '+(r===30?'selected':'')+'>'+r+'%</option>').join('')}</select></label><label>模拟策略<select id="rpat">${optionsFor(patterns)}</select></label>`:''}
 <button class="primary" onclick="sendRoute({action:'collect',role:'${role}',rate:Number($('rate')?.value||0),pattern:$('rpat')?.value,target:$('rurl')?.value,key:$('rkey')?.value,confirmed:$('rok')?.checked})">开始本轮</button>`)
}
function routeReveal(id){
 pop('揭盲与登记真值',`<p class="hint">系统已封存预测。请依据独立路由记录填写真值，提交后不可修改。无可靠记录请选「仅查看」，不计入指标。</p><label>真值<select id="truth">${optionsFor({unverified:truth.unverified,...truth})}</select></label>
 <button class="primary" onclick="sendRoute({action:'reveal',batch:'${id}',label:$('truth').value})">确认并揭盲</button>`)
}
function routeSequence(b){
 const r=b.prediction
 return `<section><div class="flex"><h2>${esc(calls[r.call])}</h2>${badge(truth[b.label])}<small class="end">${esc(b.created)}</small></div>
 <p>匹配 A　${r.a}　·　匹配 B　${r.b}　·　其他 ${r.other}　·　无效 ${r.missing}　·　B 证据占比 ${r.frac===null?'—':pct(r.frac,1)}</p>
 <div style="display:flex;gap:2px">${Array.from(r.sequence,(v,i)=>`<div style="background:${matchColors[v]};flex:1;height:30px;border-radius:3px" title="#${i+1} · ${v}"></div>`).join('')}</div>
 <p class="muted">按发送顺序排列 · 绿 A / 橙 B / 紫 库外 / 红 无效 / 灰 未入选。最长连续 B 匹配 ${r.longest} 次（仅计匹配项）。${r.cut?'第 '+r.cut+' 次后出现分段差异，需跨期复核。':''}</p>
 <p class="hint">${esc(r.reason||'B 证据占比仅针对可分题中命中 A 或 B 的观察。不能解释为实际替换比例。')}</p></section>`
}
function renderProject(){
 const d=projectNow(),el=$('routePane')
 if(!d){el.innerHTML='<section><h2>登记声明型号 A 和候选型号 B</h2><p>先独立采集、复采，再冻结判定条件。点击右上角新建双参考实验，默认离线，可先熟悉流程。</p></section>';return}
 const busy=d.state==='运行中',stage=['A','B','AA','BB'][Object.keys(d.refs).length],f=d.frozen
 const blocked=d.expired||d.warning
 el.innerHTML=`<section><div class="flex"><select style="max-width:100%" onchange="routeProject=this.value;renderProject()">${routerData.projects.map(v=>`<option value="${v.id}" ${v.id===d.id?'selected':''}>${esc(v.a)} / ${esc(v.b)} · ${v.created}</option>`).join('')}</select>${badge(d.live?'真实实验':'模拟实验')}${badge(names[d.protocol])}
 <button class="end" onclick="api('routing',{id:'${d.id}',action:'export'}).then(r=>fileOut('route-'+r.id+'.json',JSON.stringify(r,null,2))).catch(e=>alert(e.message))">导出证据</button></div>
 <p class="muted">${esc(d.region)} · ${d.version} · ${stamp(d.expiry)} 前有效 · 参考 ${Object.keys(d.refs).length}/4 · 可分题 ${d.useful}/60 · 题组 ${Object.keys(d.groups).length}/12 · 同源校准 ${d.nullCount} 批</p>
 <div class="flex">${busy?'<button onclick="api(\'stop\',{})">停止当前轮</button>':blocked?esc(d.warning||'实验已过期'):stage?`<button class="primary" onclick="routeCollect('${stage}')">下一步 · ${stages[stage]}</button>`:!d.eligible?'可分题或题组不足，停止判读':f?`<button class="primary" onclick="routeCollect('blind')">发起匿名复核</button> 锁定阈值 ${pct(d.threshold,1)} · ${d.calibration?'同源校准':'固定规则，未经校准'}`:`<button onclick="routeCollect('null')">追加纯 A 校准</button><button class="primary" onclick="sendRoute({action:'freeze'})">锁定规则 · ${pct(d.calibration?.threshold??.15,1)}</button>`}</div>
 <p class="hint">每个按钮只执行一轮。四轮参考共 240 次。可直接锁定 15% 探索阈值，或先追加至少 19 个可判纯 A 校准批次（至少 1,140 次）。启动校准后必须达到样本条件。锁定后不再调参。揭盲结果依赖录入的独立真值。</p></section>
 ${d.summary?gateCards(d.summary):''}
 ${d.batches.filter(b=>b.prediction).slice(-3).reverse().map(routeSequence).join('')}
 <section><h2>批次与封存记录</h2>${grid(['时间','阶段','进度','状态','封存摘要','揭盲'],d.batches.slice().reverse().map(b=>`<tr>${[b.created,stages[b.role],b.progress+'/60',b.state,b.seal?.slice(0,14)].map(cell).join('')}<td>${b.label?esc(truth[b.label])+' · '+esc(calls[b.prediction.call]):b.seal?`<button onclick="routeReveal('${b.id}')">登记真值</button>`:'—'}</td></tr>`))}</section>`
}
if(location.hash==='#routing')routePage()
if(location.hash==='#blind')routePage('experiment')
if(location.hash==='#bank')routePage('bank')
