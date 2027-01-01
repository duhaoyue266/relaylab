const sideName=s=>s==='official'?'原厂':'中转'
const cell=v=>'<td>'+esc(v)+'</td>'
const box=(label,value,note)=>'<div class="card"><small>'+label+'</small><div class="num">'+esc(value)+'</div><small>'+esc(note)+'</small></div>'
function grid(head,rows){
 return '<div class="scroll"><table><thead><tr>'+head.map(h=>'<th>'+h+'</th>').join('')+'</tr></thead><tbody>'+rows.join('')+'</tbody></table></div>'
}
function fileOut(name,text){
 let link=document.createElement('a')
 link.href=URL.createObjectURL(new Blob([text],{type:'application/octet-stream'}))
 link.download=name;link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1500)
}
function pairForm(){
 pop('模型验真 · 原厂同题对照',`<p class="hint">五类客观题，逐题随机安排两端顺序。检验的是本批行为差异，无法证明权重、OAuth 来源或账号规模。</p>
 <label>实验类型<select id="profile" onchange="pairCost()"><option value="correctness">同题正确率 · 业务履约</option><option value="fingerprint">行为指纹 · 四组偏好分布（研究）</option></select></label><label>模式<select id="kind" onchange="pairCost()"><option>受控差异模拟</option><option>真实调用</option></select></label>
 <label>原厂接口<select id="pp" onchange="pairCost()"><option value="chat">OpenAI Chat · api.openai.com</option><option value="gemini">Gemini · generativelanguage.googleapis.com</option><option value="messages">Claude · api.anthropic.com</option><option value="responses">Responses · api.openai.com</option></select></label>
 <label>两端相同模型 ID<input id="pm" placeholder="输入精确版本" value="demo-model"></label>
 <label>样本规模<select id="pn" onchange="pairCost()"><option value="5">5 对 · 流程预检</option><option value="20" selected>20 对 · 行为筛查</option></select></label>
 <div id="remote" hidden><label>中转根地址<input id="pt" placeholder="https://api.example.com"></label>
 <label>中转专用密钥<input id="pk" type="password" autocomplete="off"></label>
 <label>原厂专用密钥 · 仅发往上方固定原厂<input id="pr" type="password" autocomplete="off"></label>
 <label><input type="checkbox" id="pc"> 两端均已授权并设置费用上限，接受真实费用</label></div>
 <p class="hint" id="pairCost"></p><button id="pairBtn" class="primary" onclick="goPair()">开始对照</button> <small id="msg"></small>`)
 pairCost()
}
function pairCost(){
 const live=$('kind').selectedIndex===1
 const fp=$('profile').value=='fingerprint'
 if(fp)$('pn').value=20
 $('pn').disabled=fp
 $('remote').hidden=!live
 $('pairCost').textContent='共 '+2*Number($('pn').value)+' 次 · '+(live?'每次输出上限 1,024 Tokens，费用未知，间隔 3 秒，最长 1 小时。需使用两把不同密钥。':fp?'离线零费用，预设两端偏好不同。':'离线零费用，预设每隔一题中转答错。')
}
async function goPair(){
 const live=!$('remote').hidden
 $('pairBtn').disabled=true
 try{
 let r=await api('pair',{live,profile:$('profile').value,protocol:$('pp').value,model:$('pm').value,count:$('pn').value,target:live?$('pt').value:'',refkey:live?$('pr').value:'',relaykey:live?$('pk').value:'',confirm:$('pc').checked})
 modal.close();view='report';await refresh(r.id)
 }catch(e){$('pairBtn').disabled=false;$('msg').textContent=e.message}
}
function pairReport(d){
 if(d.profile=='fingerprint')return fingerprintReport(d)
 const s=d.pairStats,sim=d.mode!='真实调用'
 const row=i=>d.rows[i-1]
 const shown=i=>!i?'—':esc(row(i).result)+' · '+sec(row(i).ms)+' <button onclick="detail('+i+')">#'+i+'</button>'
 const desc={both:'双方正确',neither:'双方答错',official:'仅原厂正确',relay:'仅中转正确',missing:'未成对'}
 page.innerHTML=`<div class="flex"><h1>${esc(d.name)}</h1><span class="tag">${d.mode}</span><div class="actions end">${d.state=='运行中'?'<button onclick="api(\'stop\',{})">停止</button>':''}<button onclick="bill()">计费审计</button><button onclick="download()">导出证据</button><button onclick="print()">打印</button></div></div>
 <small>${d.date}　·　${d.state}　·　${d.rows.length} / ${d.limit} 次尝试　·　${esc(d.reference)}　·　${esc(d.channel)}</small>
 <div class="grid">${box('有效配对',s.valid+' / '+d.limit/2,s.missing+' 对未纳入')+box('双方正确',s.both,'双方答错 '+s.neither)+box('仅原厂正确',s.official,'仅中转正确 '+s.relay)+box('精确检验 p',s.p==null?'—':s.p.toFixed(5),'不一致对 '+s.discordant)}</div>
 <section><h2>${sim?'模拟演练 · 不作真实判定':'行为筛查'}　${d.state==='已完成'?s.verdict:d.state}</h2>
 <p class="hint">双侧精确 McNemar 检验，只比较同题正确率。仅当 20 对全部有效且参考正确率至少 80% 时解释 p 值。题型相关及路由变化可能影响结果。差异需要跨期复验，不能据此认定模型替换。</p>
 <p>返回型号不同 ${d.rows.filter(x=>x.model_signal==='返回名不同').length} 次　·　未报告 ${d.rows.filter(x=>x.model_signal==='未报告').length} 次　·　OAuth 与账号调度未核实</p></section>
 <section><h2>逐题证据</h2>${grid(['题号','题族','原厂','中转','结果'],s.evidence.map(e=>'<tr>'+cell(e.pair)+cell(row(e.official||e.relay)?.case)+'<td>'+shown(e.official)+'</td><td>'+shown(e.relay)+'</td>'+cell(desc[e.group])+'</tr>'))}</section>`
}
let quote=null,billBatch=null
function bill(){
 if(!current)return
 view='bill';billBatch=current;quote=null
 const d=billBatch
 page.innerHTML=`<div class="flex"><h1>Token 计费审计</h1><span class="tag">${d.mode}</span><button class="end" onclick="if(current.check)dashboard(current);else{view='report';render()}">返回报告</button></div><small>${esc(d.name)} · ${d.date} · ${names[d.protocol]}</small>
 <section><div class="flex"><h2>合同价卡</h2><select id="bm" onchange="resetBill()">${[...new Set(gen(d).map(r=>r.model))].map(m=>'<option>'+esc(m)+'</option>').join('')}</select>
 <select id="side" onchange="resetBill()"><option value="relay">中转账单</option>${d.pairStats?'<option value="official">原厂账单</option>':''}</select><select id="currency"><option>USD</option><option>CNY</option></select><input id="version" placeholder="价卡版本，如 v1"></div>
 <div class="grid">${['非缓存输入 / 百万','缓存读取 / 百万','计费输出 / 百万','分组倍率','5 分钟写入 / 百万（可选）','1 小时写入 / 百万（可选）'].map((k,i)=>'<label>'+k+'<input id="price'+i+'" inputmode="decimal" value="'+(i==3?'1':'')+'"></label>').join('')}</div>
 <details><summary>长输入阶梯价（可选）</summary><div class="grid"><label>输入超过此 Token 数<input id="tierAt" inputmode="numeric"></label><label>整次请求附加倍率<input id="tierFactor" inputmode="decimal"></label></div>按含缓存总输入判断，超过阈值才对整笔计价乘倍率。仅适用此类合同。</details>
 <div class="flex"><button onclick="template()">下载流水模板</button><input id="csv" type="file" accept=".csv" style="max-width:100%"><button class="primary end" onclick="calc(true)">复算并对账</button><button onclick="exportBill()">导出核对单</button></div>
 <p class="hint">不填价卡可直接查字段。CSV 每笔一行，保留批次与请求号，填入唯一流水代号、类型 charge / refund / pending、非负金额与同一币种。只上传脱敏副本。流水上传到当前部署的测评服务处理。综合测评上传后将保存价卡、逐笔金额和核对结果并更新评分。</p><small id="berr"></small></section><div id="audit"></div>`
 page.querySelector('section').addEventListener('input',()=>{quote=null;$('audit').innerHTML='<p>参数已变更，请重新复算。</p>'})
 calc(false)
}
function resetBill(){$('tierAt').value='';$('tierFactor').value='';$('csv').value='';for(let i=0;i<6;i++)$('price'+i).value='';$('version').value='';$('price3').value='1';calc(false)}
function template(){
 const rows=billBatch.rows.filter(r=>['生成','验真','专项','首次试连','兼容复测'].includes(r.kind)).filter(r=>r.model===$('bm').value&&(r.side||'relay')===$('side').value)
 fileOut('ledger.csv','batch,seq,tx,type,amount,currency\r\n'+rows.map(r=>[billBatch.id,r.seq,'','charge','',$('currency').value].join(',')).join('\r\n'))
}
function exportBill(){
 if(!quote){$('berr').textContent='请先完成复算';return}
 fileOut('audit-'+billBatch.id.slice(0,8)+'.json',JSON.stringify(quote,null,2))
}
let generation=0
async function calc(price){
 const g=++generation
 quote=null;$('berr').textContent=''
 try{
 const f=$('csv').files[0]
 if(f?.size>500000)throw Error('文件超过 500 KB')
 const card=price?{tierAt:$('tierAt').value,tierFactor:$('tierFactor').value,input:$('price0').value,cache:$('price1').value,output:$('price2').value,factor:$('price3').value,write5:$('price4').value,write60:$('price5').value,currency:$('currency').value,version:$('version').value}:null
 const q=await api('ledger',{batch:billBatch.id,apply:!!(price&&f&&billBatch.check),model:$('bm').value,side:$('side').value,card,csv:price&&f?await f.text():''})
 if(g!==generation||view!='bill')return
 quote=q
 if(q.applied){$('berr').textContent='结果已计入综合分 · '+q.applied;await refresh(billBatch.id)}
 const n=q.rows.length
 $('audit').innerHTML=`<div class="grid">${box('字段提示',q.rows.filter(r=>r.notes.length).length,n+' 次生成尝试')+box('可估算金额',q.priced?q.expected:'—',q.priced+' 条可估算')+box('可比流水',q.matched+' / '+n,q.unmatched.length+' 条范围外编号')+box('实扣减估价',q.matched?q.delta:'—',card?.currency||'尚未填价卡')}</div><section><h2>逐笔核对</h2><p class="hint">按请求四舍五入至 8 位小数。输入含缓存读写。Claude 写入按时长分别计价，缺失时长或价格不估算。Gemini 输出含已报告思考量。空值不会补零，不同缓存费率缺缓存量时暂停估算。差额只汇总可比行，金额一致也不能证明分词正确。范围外编号 ${esc(q.unmatched.join(', ')||'无')}</p>${grid(['编号','档位','输入','缓存读','写 5 分','写 1 时','输出','估价','净扣','差额','状态','提示'],q.rows.map(r=>'<tr onclick="detail('+r.seq+')">'+[r.seq,r.tier,r.input,r.cache,r.write5,r.write60,r.output,r.fee,r.net,r.diff,r.state+(r.refunds?' · 退款 '+r.refunds+' 笔':''),r.notes.join(' · ')].map(cell).join('')+'</tr>'))}</section>`
 }catch(e){if($('berr'))$('berr').textContent=e.message}
}
function fingerprintReport(d){
 const s=d.pairStats
 page.innerHTML=`<div class="flex"><h1>${esc(d.name)}</h1><span class="tag">${d.mode} · 研究模式</span><div class="actions end">${d.state==='运行中'?'<button onclick="api(\'stop\',{})">停止</button>':''}<button onclick="bill()">计费审计</button><button onclick="download()">导出证据</button><button onclick="print()">打印</button></div></div>
 <small>${d.date} · ${d.state} · ${d.rows.length} / 40 次 · ${esc(d.reference)} · ${esc(d.channel)}</small>
 <div class="grid">${box('有效配对',s.valid+' / 20','缺失 '+s.missing+' 对')+box('选择不同',s.changed,'按选项含义还原')+box('总变差距离',s.distance==null?'—':s.distance.toFixed(3),'0 一致 · 1 无重叠')+box('配对置换 p',s.p==null?'—':s.p.toFixed(5),'4,095 次随机交换')}</div>
 <section><h2>${d.mode==='真实调用'?'实验结果':'模拟演练，非真实模型'} · ${s.verdict}</h2>
 <p class="hint">相同题面在两端随机交错发出，每组 5 对，选项顺序按种子打乱。按有效对数加权汇总各组分布距离。仅满 20 对计算探索性 p 值。题量小且路由可能相关，尚无独立误报校准。差异不能证明换模，一致也不能证明原厂身份。</p>
 ${grid(['题组','选项顺序','原厂计数','中转计数','距离'],s.groups.map(g=>'<tr>'+[g.title,g.options.join(' / '),g.a.join(' / '),g.b.join(' / '),g.distance?.toFixed(2)].map(cell).join('')+'</tr>'))}</section>
 <section><h2>采样记录</h2>${grid(['编号','配对','题组','端点','选择','返回型号','状态','耗时'],d.rows.map(r=>'<tr onclick="detail('+r.seq+')">'+[r.seq,r.pair,r.case,sideName(r.side),r.choice,r.model_signal,r.result,sec(r.ms)].map(cell).join('')+'</tr>'))}</section>`
}
