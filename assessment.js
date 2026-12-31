function assessmentRules(){
 pop('综合评分 · 80 分合格',`<p class="hint">验真与掺水共用最多 35 分，单参考或社区参考最多 20 分，同一份指纹证据只计一次。模型能力 25 分，业务交付 20 分，Token 计量和扣费各 10 分。</p>
 <p>没有匹配基线、有效样本不足或缺少账单时，对应项不计入分母。覆盖权重指实际参与评分的项目满分。缺少可判双参考时最多显示基础合格。直接选择原厂地址会追加 60 次参考采样。</p>
 <p class="hint">检测到行为偏离、混合、版本变化、能力下降或实扣差额，关键功能未完成、能力题有效数不足 9 道或正确率低于 70%、无可核用量等，最高 79 分。复核时请查看具体原因。</p>
 <p>来源按入口和响应标记描述，不凭单一字段认证供应商。只有与相同协议、型号及题面的完整参考比较，才提示疑似下降。授权方式与账号调度需要独立证明。</p>
 <p class="note">该规则用于本机筛查，尚未完成真实渠道误报率校准。</p>`)
}
function auditFacts(d){
 const v=d.grade.evidence
 if(!v)return {}
 return {'参考类型':({none:'无独立参考',public:'LogitPing 社区参考',single:'本机单参考',dual:'本机双参考',enroll:'直连采集',numeric:'AI-Infra-Guard 辅助分布',repeat:'同源稳定题'})[d.check]+(d.mode.includes('模拟')?' · 模拟':''),
 '模型验真':v.identity,'掺水筛查':v.route,'上游线索':v.source,'授权范围':v.warning,
 ...(v.origin?{'接入入口':v.origin.entry,'供应方信号':v.origin.families.join('、')||'无','网关线索':v.origin.gateways.join('、')||'无','响应结构':JSON.stringify(v.origin.structures),'有追踪标记':v.origin.traced+' / '+v.origin.samples,'计量参考':v.meter.reference?.source||'没有匹配参考','短 / 中 / 长输入':v.meter.actual.map(t=>t??'—').join(' / '),'参考值':v.meter.reference?.counts.join(' / ')||'—','输入偏差':v.meter.delta.map(t=>t??'—').join(' / '),'计量结论':v.meter.label}:{}),
 '能力表现':v.correct+' / '+v.valid+' 道有效题正确，共 12 道',
 '能力变化':v.quality,'能力对照':v.reference?v.reference+' · 退步 '+v.loss+' 题，改善 '+v.gain+' 题':'未取得完整对照',
 '辅助指纹':v.auxCount?v.auxMatch+' / '+v.auxCount+' 个高频答案相符':'未取得可比样本',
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
 return '<div class="compactFacts">'+[['模型验真',v.identity],['掺水检测',v.route],['上游线索',v.source],['能力变化',v.quality],['能力答题',v.correct+' / '+v.valid+' 道有效题正确'],['计量与扣费',(v.meter?.label||'计量 '+g.parts[3].value+'/10')+' · '+g.parts[4].desc]].map(([k,t])=>'<div><small>'+k+'</small><strong>'+short(t)+'</strong></div>').join('')+'</div>'
}

function autoShelf(){
 const direct=list.filter(d=>d.check==='enroll'&&d.mode==='真实调用')
 if(!direct.length)return '<section>尚无原厂采集。首页使用原厂地址、对应密钥及模型测评，即可留存参考。相同协议下两个不同型号各需两轮，72 小时内有效。</section>'
 return '<section>'+grid(['型号','协议','采集日期','样本状态','详情'],direct.map(d=>'<tr onclick="selectGrade('+list.indexOf(d)+')">'+[d.models[0],names[d.protocol],d.date,!d.enrolled?'未完整':Date.now()/1000-d.epoch>=259200?'已过期':'有效样本，需成对复采','查看 ›'].map(cell).join('')+'</tr>'))+'</section>'
}
