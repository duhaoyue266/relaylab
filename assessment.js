function assessmentRules(){
 pop('综合评分 · 证据与门槛',`<p>新版固定满分 100。验真与掺水 30，能力 12，业务交付 15，Token 计量 8，扣费 5。参数、缓存、长文、稳定性各 5，推理 6，多模态 4。</p>
 <p>只累计已取得的证据，未核实项不折算、不算失败。单参考最多 18 分，无计量对照或读数不一致时字段质量最多 4 分。达到 80 分且双参考一致、没有关键异常才合格。证据不足时显示待复核。</p>
 <p>越界参数仍返回答案、结构化输出、工具闭环、流式等关键项失败最高 79 分。中断不评分。旧版按已覆盖权重折算，不能直接比较。原厂直采会增加 60 次参考采样。</p>
 <p>缓存仅比较四次报告读量。长文测试约 8 千和 3.2 万词元，按实际回报输入核验。单次答题和三次串行测速不代表完整能力或并发容量。HTTP 400 等仅表示此次请求被拒，不能直接证明不支持。</p>
 <p>来源按入口和响应标记描述，不凭单一字段认证供应商。只有与相同协议、型号及题面的完整参考比较，才提示疑似下降。授权方式与账号调度需要独立证明。</p>
 <p class="note">该规则用于本机筛查，尚未完成真实渠道误报率校准。</p>`)
}
function auditFacts(d){
 const v=d.grade.evidence
 if(!v)return {}
 return {...Object.fromEntries(d.grade.parts.map(x=>['分项 · '+x.name,(x.included?x.value+' / '+x.max:'未核实')+' · '+x.desc])),
 '参考类型':({none:'无独立参考',public:'LogitPing 社区参考',single:'本机单参考',dual:'本机双参考',enroll:'直连采集',numeric:'AI-Infra-Guard 辅助分布',repeat:'同源稳定题',initial:'原厂首轮参考'})[d.check]+(d.mode.includes('模拟')?' · 模拟':''),
 '模型验真':v.identity,'掺水筛查':v.route,'上游线索':v.source,'授权范围':v.warning,
 ...(v.origin?{'接入入口':v.origin.entry,'供应方信号':v.origin.families.join('、')||'无','网关线索':v.origin.gateways.join('、')||'无','响应结构':JSON.stringify(v.origin.structures),'有追踪标记':v.origin.traced+' / '+v.origin.samples,'计量参考':v.meter.reference?.source||'没有匹配参考','短 / 中 / 长输入':v.meter.actual.map(t=>t??'—').join(' / '),'参考值':v.meter.reference?.counts.join(' / ')||'—','输入偏差':v.meter.delta.map(t=>t??'—').join(' / '),'计量结论':v.meter.label}:{}),
 '能力表现':v.correct+' / '+v.valid+' 道有效题正确，共 12 道',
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
 return (g.version==='special-1'?'<details><summary>六项专项结果 · '+g.parts.slice(5).filter(x=>x.included).length+' 项有评分依据</summary>'+g.parts.slice(5).map(x=>'<p><b>'+esc(x.name)+' · '+(x.included?x.value+' / '+x.max:'未核实')+'</b><br><small>'+esc(x.desc)+'</small></p>').join('')+'</details>':'')+'<div class="compactFacts">'+[['模型验真',v.identity],['掺水检测',v.route],['上游线索',v.source],['能力变化',v.quality],['能力答题',v.correct+' / '+v.valid+' 道有效题正确'],['计量与扣费',(v.meter?.label||'计量 '+g.parts[3].value+'/10')+' · '+g.parts[4].desc]].map(([k,t])=>'<div><small>'+k+'</small><strong>'+short(t)+'</strong></div>').join('')+'</div>'
}

function autoShelf(){
 const direct=list.filter(d=>d.check==='enroll'&&d.mode==='真实调用')
 if(!direct.length)return '<section>尚无原厂采集。首页使用原厂地址、对应密钥及模型测评，即可留存参考。相同协议下两个不同型号各需两轮，72 小时内有效。</section>'
 return '<section>'+grid(['型号','协议','采集日期','样本状态','详情'],direct.map(d=>'<tr onclick="selectGrade('+list.indexOf(d)+')">'+[d.models[0],names[d.protocol],d.date,!d.enrolled?'未完整':Date.now()/1000-d.epoch>=259200?'已过期':'有效样本，需成对复采','查看 ›'].map(cell).join('')+'</tr>'))+'</section>'
}
