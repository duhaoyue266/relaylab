function assessmentRules(){
 pop('综合评分 · 证据与门槛',`<p>新版固定满分 100。验真与掺水 30，能力 12，业务交付 15，Token 计量 8，扣费 5。参数、缓存、长文、稳定性各 5，推理 6，多模态 4。</p>
 <p>校准版对未校准的双参考保留原始观察，验真结论暂不判定，不凭这项证据触发不合格。玄石配对分差和模拟回放不参与正式评分。</p>
 <p>性能版在稳定性 5 分内合并串行、并发按时交付、可见正文速率（20 字符/秒达标）及恢复观测；持续监控达到 3 轮后参与评分，缓存至少 3 对有效读数才影响缓存分。报价单列，低价不能抵消质量问题。</p>
 <p>深度版将能力 12 分拆为固定题、动态推理、材料核验各 4 分。跨段推理从长文中分配 3 分，工具纠错从交付中分配 3 分。按实际适用项计算，不重复计分。</p>
 <p>动态题至少 6 道有效才判分，正确率低于一半、缺证据题至少两次数值作答、工具必测未闭环或固定题连续两轮比此前中位数少答对至少 3 道，最高 79 分。单轮波动仅提示复核。</p>
 <p>只累计已取得的证据，未核实项不折算、不算失败。单参考最多 18 分，无计量对照或读数不一致时字段质量最多 4 分。达到 80 分且双参考一致、没有关键异常才合格。证据不足时显示待复核。</p>
 <p>有效与越界参数均获答案、结构化输出或流式等必测项失败最高 79 分。工具闭环按目录声明或验收要求判定；视觉业务必测图片。真实双参考须完成校准。中断不评分。旧版按已覆盖权重折算，不能直接比较。原厂直采会增加 60 次参考采样。</p>
 <p>缓存仅比较四次报告读量。长文测试约 8 千和 3.2 万词元，按实际回报输入核验。单次答题和三次串行测速不代表完整能力或并发容量。HTTP 400 等仅表示此次请求被拒，不能直接证明不支持。</p>
 <p>来源按入口和响应标记描述，不凭单一字段认证供应商。只有与相同协议、型号及题面的完整参考比较，才提示疑似下降。授权方式与账号调度需要独立证明。</p>
 <p class="note">该规则用于本机筛查，尚未完成真实渠道误报率校准。</p>`)
}
function auditFacts(d){
 const v=d.grade.evidence
 if(!v)return {...perfFacts(d),...receiptFacts(d)}
 return {...perfFacts(d),...depthFacts(d),...receiptFacts(d),...Object.fromEntries(d.grade.parts.map(x=>['分项 · '+x.name,(x.included?x.value+' / '+x.max:'未核实')+' · '+x.desc])),
 '参考类型':({none:'无独立参考',public:'LogitPing 社区参考',single:'本机单参考',dual:'本机双参考',enroll:'直连采集',numeric:'AI-Infra-Guard 辅助分布',repeat:'同源稳定题',initial:'原厂首轮参考'})[d.check]+(d.mode.includes('模拟')?' · 模拟':''),
 '模型验真':v.identity,'掺水筛查':v.route,'上游线索':v.source,'授权范围':v.warning,
 ...(v.origin?{'接入入口':v.origin.entry,'供应方信号':v.origin.families.join('、')||'无','网关线索':v.origin.gateways.join('、')||'无','响应结构':JSON.stringify(v.origin.structures),'有追踪标记':v.origin.traced+' / '+v.origin.samples,'计量参考':v.meter.reference?.source||'没有匹配参考','短 / 中 / 长输入':v.meter.actual.map(t=>t??'—').join(' / '),'参考值':v.meter.reference?.counts.join(' / ')||'—','输入偏差':v.meter.delta.map(t=>t??'—').join(' / '),'计量结论':v.meter.label}:{}),
 '固定能力表现':v.correct+' / '+v.valid+' 道有效题正确，共 12 道',
 '能力变化':v.quality,'能力对照':v.reference?v.reference+' · 退步 '+v.loss+' 题，改善 '+v.gain+' 题':'未取得完整对照',
 '辅助指纹':v.auxCount?v.auxMatch+' / '+v.auxCount+' 个高频答案相符':'未取得可比样本',
 ...(d.proof?.threshold!=null?{'对照型号':d.proof.candidate||'—','校准状态':(d.proof.calibrated?'已校准':'试用阈值')+' · 阈值 '+(100*d.proof.threshold).toFixed(1)+'% · 独立有效批次 '+(d.proof.calibration?.n??'未确认')}:{}),
 '参考批次':d.proof?.parents?.join('、')||d.proof?.source||'无',
 '返回版本':v.versionCount+' 种，'+v.aliases+' 次返回名不同',
 '耗时目标':d.rules.seconds+' 秒','计量规则':d.rules.usage,'批次请求数':d.rows.length+' / '+d.budget,
 '限分原因':d.grade.caps.join('，')||'未触发'}
}
function assessmentDetails(d){
 const v=d.grade.evidence
 if(!v)return ''
 return '<section><div class="flex"><h2>专项结论</h2><button class="end" onclick="assessmentRules()">评分规则</button><button onclick="bill()">核对扣费</button></div><div class="scroll">'+grid(['检查项','本次观察'],Object.entries(auditFacts(d)).map(([k,t])=>'<tr>'+cell(k)+cell(t)+'</tr>'))+'</div><h2 style="margin:18px 0 8px">能力题逐项复核</h2>'+grid(['编号','题型','本次结果','参考结果'],d.rows.filter(r=>r.task==='ability').map(r=>'<tr onclick="detail('+r.seq+')">'+[r.seq,r.case,r.result,d.baseline?(d.baseline.passed[r.index]?'通过':'未通过'):'—'].map(cell).join('')+'</tr>'))+'</section>'
}
function assessmentSummary(d){
 const g=d.grade,v=g.evidence
 if(!v)return ''
 const short=s=>esc(s)
 return depthPanel(d)+receiptSummary(d)+(['special-1','special-2','depth-1','service-7','validation-9'].includes(g.version)?'<details><summary>六项专项结果 · '+g.parts.slice(5,11).filter(x=>x.included).length+' 项有评分依据</summary>'+g.parts.slice(5,11).map(x=>'<p><b>'+esc(x.name)+' · '+(x.included?x.value+' / '+x.max:'未核实')+'</b><br><small>'+esc(x.desc)+'</small></p>').join('')+'</details>':'')+'<div class="compactFacts">'+[['模型验真',v.identity],['掺水检测',v.route],['上游线索',v.source],['能力变化',v.depth?.trend.alert?v.depth.trend.label:v.quality],['固定能力题',v.correct+' / '+v.valid+' 道有效题正确'],['计量与扣费',(v.meter?.label||'计量 '+g.parts[3].value+'/10')+' · '+g.parts[4].desc]].map(([k,t])=>'<div><small>'+k+'</small><strong>'+short(t)+'</strong></div>').join('')+'</div>'
}

function autoShelf(){
 const direct=list.filter(d=>d.check==='enroll'&&d.mode==='真实调用')
 if(!direct.length)return '<section>尚无原厂采集。首页使用原厂地址、对应密钥及模型测评，即可留存参考。相同协议下两个不同型号各需两轮，72 小时内有效。</section>'
 return '<section>'+grid(['型号','协议','采集日期','样本状态','详情'],direct.map(d=>'<tr onclick="selectGrade('+list.indexOf(d)+')">'+[d.models[0],names[d.protocol],d.date,!d.enrolled?'未完整':Date.now()/1000-d.epoch>=259200?'已过期':'有效样本，需成对复采','查看 ›'].map(cell).join('')+'</tr>'))+'</section>'
}

function receiptFacts(d){
 const s=d.streamStats,t=d.retest,f=businessFacts(d),a=d.attemptStats
 if(d.acceptance&&!d.captureOnly){
   f['验收要求']=d.acceptance.title+(d.missingModel?' · 必测型号未列出 '+d.missingModel:'')
   for(const x of d.requirements||[])f[x.name+' · '+x.scope]=x.scope==='不适用'?'已跳过':x.result
   const skips=Object.entries(d.acceptance.skip||{}).map(([k,v])=>k+' · '+v)
   if(skips.length)f['跳过的专项']=skips.join('，')
 }
 if(d.channelVerdict){f['期望渠道']=d.channelVerdict.name;f['渠道核对']=d.channelVerdict.label+' · '+d.channelVerdict.detail}
 const u=d.tokenAudit,b=d.reservation
 if(u){
   f['用量审计']=u.valid+' / '+u.total+' 条正向 200 响应可核，缺失 '+u.missing+'，冲突或不可比 '+u.conflict+'，零输入 '+u.zero
   f['可核样本小计']='输入 '+u.input+' · 输出 '+u.output+' · 已知缓存读 '+u.cache+'（'+u.unknownCache+' 条未报告缓存）'
   if(u.issues.length)f['待核编号']=u.issues.map(x=>'#'+x.seq+' '+x.reason).join('，')
 }
 if(b)f['整组累计预留']=b.calls+' 次 · 输入 '+b.input+' / '+b.config.inputs+' · '+(b.amount==null?'未设金额上限':b.amount+' / '+b.config.amount+' '+b.config.currency)+' · '+b.config.minutes+' 分钟'+(b.reason?' · '+b.reason:'')

 if(a){
   f['已结束请求']=a.finished+' 次，含正向 '+a.positive+'、负向 '+a.negative+'。协议切换相关尝试 '+a.compat+' 次已含在正向内'
   f['正向 HTTP']=a.http+' / '+a.positive+' 次返回 2xx，其中 '+a.interrupted+' 次超时、协议或解析异常。另有 '+a.other400+' 次 HTTP 400'
   f['功能与能力']=a.passed+' / '+a.core+' 个已结束步骤通过，另有 '+a.remaining+' 个步骤尚未取得结果'
   if(a.negative)f['越界参数']=a.rejected+' 次明确拒绝，'+a.accepted+' 次仍返回答案，'+(a.negative-a.rejected-a.accepted)+' 次无法判断'
 }
 if(s){
   f['流式专项交付']=s.passed+' / '+s.total+' 通过，'+s.onTime+' 次按时，'+s.noText+' 次收到 200 未见正文，'+s.single+' 次仅一个正文片段'
   for(const [key,name] of Object.entries({headerMs:'收到响应头',firstEventMs:'首个数据事件',ttft:'首个可见答案',maxGapMs:'最长分段间隔',ms:'完整耗时',charsPerSecond:'可见字符速率',outputPerSec:'端到端输出速率'})){
     const v=s[key]
     if(!v)continue
     const u=key==='charsPerSecond'?' 字符/秒':key==='outputPerSec'?' Token/s':' ms'
     f['流式 · '+name]='中位 '+v.median+u+'，最大 '+v.maximum+u+'（'+v.n+' 个样本）'+(v.p95==null?'':' · '+(v.n<100?'探索性 ':'')+'P95 '+v.p95+u)
   }
 }
 if(t){
   f['同渠道复测']='对比 '+t.date+' · '+t.compared+' 项可比，新增失败 '+t.lost.length+' 项，恢复 '+t.gained.length+' 项'
   for(const [k,title] of [['lost','新增失败'],['gained','恢复']])if(t[k].length)f[title]=t[k].map(x=>x.title+'（原 #'+x.before+' → 本次 #'+x.after+'）').join('、')
   for(const [k,times] of Object.entries(t.change))f[k==='ttft'?'首答案中位变化':'完整耗时中位变化']=times.join(' → ')+' ms'
 }
 return f
}
function streamSummary(s){
 if(!s)return ''
 const f=receiptFacts({streamStats:s})
 return '<details style="margin:12px 0"><summary>流式交付 '+s.passed+' / '+s.total+' · 首答案中位 '+(s.ttft?s.ttft.median+' ms':'—')+'</summary><div class="scroll">'+grid(['观测项','结果'],Object.entries(f).map(a=>'<tr>'+a.map(cell).join('')+'</tr>'))+'</div><p class="hint">延迟只统计完整通过的流式样本，未到 20 次不展示 P95。速率从第二个可见片段开始计算，跨度不足 100 ms 不估算。单段返回不能单独证明伪流式。</p></details>'
}
function receiptSummary(d){
 const t=d.retest
 const breakdown=d.attemptStats?'<details style="margin:12px 0"><summary>请求统计 · 已结束 '+d.attemptStats.finished+' 次</summary><div class="scroll">'+grid(['范围','统计'],Object.entries(receiptFacts({...d,streamStats:null,retest:null})).map(a=>'<tr>'+a.map(cell).join('')+'</tr>'))+'</div></details>':''
 if(!t)return breakdown+streamSummary(d.streamStats)
 const i=list.findIndex(x=>x.id===t.id)
 return breakdown+'<details style="margin:12px 0"><summary>同渠道复测 · 新增失败 '+t.lost.length+' 项，恢复 '+t.gained.length+' 项</summary><div class="scroll">'+grid(['对照项','变化'],Object.entries(receiptFacts({retest:t})).map(a=>'<tr>'+a.map(cell).join('')+'</tr>'))+'</div>'+(i<0?'':'<button onclick="selectGrade('+i+')">查看上次报告 ›</button>')+'</details>'+streamSummary(d.streamStats)
}
function timeline(r){
 const marks=[['响应头',r.headerMs],['首事件',r.firstEventMs],['思考标记',r.firstThoughtMs],['工具增量',r.firstToolMs],['首答案',r.ttft],['末段正文',r.lastVisibleMs],['终止事件',r.endMs],['总耗时',r.ms]].filter(x=>x[1]!=null).sort((a,b)=>a[1]-b[1])
 if(!r.stream||!marks.length)return ''
 return '<h3>流式时间线</h3>'+marks.map(([k,v])=>'<div style="display:grid;grid-template-columns:84px 1fr 100px;align-items:center;margin:9px 0"><span>'+k+'</span><i style="height:6px;border-radius:4px;background:#6652db;width:'+Math.max(1,100*v/Math.max(1,marks.at(-1)[1]))+'%"></i><small style="text-align:right">'+esc(v)+' ms</small></div>').join('')+'<p class="hint">'+(r.ttft==null?'未观测到可见答案':'正文片段 '+(r.contentEvents??'—')+' · 最大间隔 '+(r.maxGapMs==null?'—':r.maxGapMs+' ms'))+'</p>'
}

function depthFacts(d){
 const x=d.grade.evidence?.depth
 if(!x)return {}
 const points=x.trend.points
 const count=o=>o.correct+' / '+o.valid+' 有效题通过'
 return {'有据作答与引用':count(x.grounding.answerable),'缺证据拒答':count(x.grounding.absent),
    '动态推理趋势':x.trend.freshDelta==null?'可比完整动态轮次不足':('较此前完整批次中位数变化 '+x.trend.freshDelta+' 题，仅供观察'),
    '能力趋势':x.trend.label,'固定题历史':points.map(p=>p.date+' · '+p.score+'/12').join(' → ')||'无完整同题记录',
   '材料核验结果':x.unsupported+' 次缺依据仍给出数值；仅限本次合成材料',
   ...Object.fromEntries(x.items.map(q=>['#'+q.seq+' · '+q.name,q.result]))}
}
function depthPanel(d){
 const x=d.grade.evidence?.depth
 if(!x)return ''
 const pts=x.trend.points
 const parts=d.grade.parts.slice(11)
 const signal=x.trend.alert?'连续两轮下降':x.unsupported?'缺依据作答 '+x.unsupported+' 次':x.trend.label
 return `<details style="margin:14px 0"><summary>深度能力 · ${esc(signal)}</summary>
 <div class="compactFacts">${parts.map(p=>'<div><small>'+esc(p.name)+'</small><strong>'+(p.included?p.value+' / '+p.max+' 分':'证据不足')+'</strong><small>'+esc(p.desc)+'</small></div>').join('')}</div>
 <p class="hint">材料有答案时正确 ${x.grounding.answerable.correct} / ${x.grounding.answerable.valid}，材料不足时正确拒答 ${x.grounding.absent.correct} / ${x.grounding.absent.valid}。只计有效回答。</p>
 <p><b>固定题趋势</b> · ${esc(x.trend.label)}</p>
 ${pts.map(pt=>'<div style="display:grid;grid-template-columns:8em 1fr 4em;align-items:center;gap:8px;font-size:13px;margin:8px 0"><span>'+esc(pt.date.slice(5))+'</span><span style="background:#ebeff9;border-radius:8px"><i style="display:block;border-radius:8px;height:9px;width:'+pt.score/12*100+'%;background:'+(pt.id===d.id?'#6753d7':'#7e9dcc')+'"></i></span><b>'+pt.score+' / 12</b></div>').join('')}
 <p class="hint">仅比较近 14 天同渠道、型号、协议、要求及题面一致的完整实测，最多 8 轮。动态题每轮更换，不混入同题趋势。材料核验不代表通用事实准确率。</p>
 ${grid(['题目','观察结果'],x.items.map(q=>'<tr onclick="detail('+q.seq+')">'+cell('#'+q.seq+' '+q.name)+cell(q.result+(q.input?' · 输入 '+q.input+' Token':''))+'</tr>'))}</details>`
}
