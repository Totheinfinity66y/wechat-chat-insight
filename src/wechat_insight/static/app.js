/* Chat insight dashboard: renders ECharts from /api/analysis. */
const COLORS = { me: '#52786b', peer: '#a56c78', ink: '#373c37', muted: '#676b62', line: '#e3e1d8' };
const charts = [];
const deferred = new Map();
let currentData = null;
const modes = {river:"raw",calendar:"month",month:"avg",km:"cdf",session:"init",hour:"polar",word:"raw"};
const dateNotes = new Map();
let calendarPage = 0, selectedDay = null;
const num = v => v == null || v === "" || !Number.isFinite(Number(v)) ? null : Number(v);
const escapeHTML = v => String(v ?? "—").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;", "'":"&#39;"}[c]));
const $ = (id) => document.getElementById(id);
const fmt = (value) => Number(value).toLocaleString('zh-CN');
const axisDate = (value) => value.slice(5).replace('-', '/');

function mount(id, option) {
  const dom = $(id);
  if (!dom) return null;
  const old = echarts.getInstanceByDom(dom);
  if (old) { const i = charts.indexOf(old); if(i>=0) charts.splice(i,1); old.dispose(); }
  if (dom.closest('details:not([open])') || dom.closest('[hidden]')) { deferred.set(id, option); return null; }
  deferred.delete(id);
  dom.innerHTML = '';
  const chart = echarts.init(dom);
  const defaults = {
    animation: false,
    color: [COLORS.me, COLORS.peer, '#b79b70', '#a59d93'],
    textStyle: { fontFamily: '"Microsoft YaHei","PingFang SC",sans-serif', color: COLORS.ink },
    tooltip: { backgroundColor: '#fffdfa', borderColor: COLORS.line, textStyle: { color: COLORS.ink }, confine: true },
    grid: { left: 12, right: 20, top: 36, bottom: 24, containLabel: true },
  };
  chart.setOption({...defaults, ...option, tooltip: {...defaults.tooltip, ...option.tooltip}});
  charts.push(chart);
  return chart;
}

function placeholder(id, text) {
  const dom = $(id);
  deferred.delete(id);
  if (dom) {const old=echarts.getInstanceByDom(dom);if(old){const i=charts.indexOf(old);if(i>=0)charts.splice(i,1);old.dispose();} dom.innerHTML = `<p class="empty">${escapeHTML(text)}</p>`;}
}

let resizeTimer;
window.addEventListener('resize', () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(() => charts.forEach(chart => chart.resize()), 100); });

function table(target, head, rows, align) {
  const el = $(target);
  if (!el) return;
  const th = head.map((cell) => `<th>${escapeHTML(cell)}</th>`).join('');
  const body = rows.map((row) => `<tr>${row.map((cell, index) =>
    `<td${index === 0 ? ' style="text-align:left"' : ''}>${escapeHTML(cell)}</td>`).join('')}</tr>`).join('');
  el.innerHTML = `<thead><tr>${th}</tr></thead><tbody>${body}</tbody>`;
}

function bullets(target, lines) {
  const el = $(target);
  if (!el) return;
  el.innerHTML = (lines || []).map((line) => `<p>${escapeHTML(line)}</p>`).join('') || '<p>暂无可用结论。</p>';
}

function baseTimeAxis(dates) {
  return {
    type: 'category',
    data: dates,
    axisTick: { show: false },
    axisLine: { lineStyle: { color: COLORS.line } },
    axisLabel: { color: COLORS.muted, formatter: axisDate, interval: Math.max(0, Math.floor(dates.length / 7)), fontSize: 11 },
  };
}

function yAxis(name) {
  return {
    type: 'value',
    name,
    nameTextStyle: { color: COLORS.muted, fontSize: 11 },
    splitLine: { lineStyle: { color: COLORS.line } },
    axisLabel: { color: COLORS.muted },
  };
}

function renderOverview(data) {
  const meta = data.meta;
  const overview = data.overview;
  const peak = overview.peak || { date: '—', total: 0 };
  $('range-label').textContent = `${meta.first.slice(0, 10)} 至 ${meta.last.slice(0, 10)} · 共 ${meta.messages} 条消息`;
  $('hero-range').textContent = `${meta.first.slice(0,10)} — ${meta.last.slice(0,10)}`;
  const cards = [
    ['Messages exchanged', '累计消息', fmt(meta.messages), `我 ${fmt(meta.me)} / 对方 ${fmt(meta.peer)}`, 'featured'],
    ['Days of conversation', '活跃天数', `${overview.active_days}`, `共 ${meta.days} 个观测自然日`, ''],
    ['Longest streak', '最长连续活跃', `${overview.longest_active}`, '天 · 含观测末日（可能未完整）', 'streak'],
    ['Most active day', '单日峰值', fmt(peak.total), peak.date, ''],
    ['Longest gap', '最长空档', `${overview.longest_gap} 天`, overview.gap_start ? `${overview.gap_start} 起` : '—', ''],
    ['Text messages', '纯文本消息', fmt(meta.text), `占 ${(100 * meta.text / Math.max(1, meta.messages)).toFixed(1)}%`, ''],
  ];
  $('kpis').innerHTML = cards.map(([en,label,value,hint,kind]) =>
    `<div class="kpi ${kind}"><div class="kpi-en">${en}</div><div class="value">${value}</div><div class="label">${label}</div><div class="hint">${hint}</div></div>`).join('');
  const attributed = Number(meta.me) + Number(meta.peer);
  const share = attributed > 0 ? Number(meta.me) / attributed : null;
  $('balance-me').textContent = share === null ? '—' : `${(share*100).toFixed(1)}%`;
  $('balance-peer').textContent = share === null ? '—' : `${((1-share)*100).toFixed(1)}%`;
  $('count-me').textContent = `${fmt(meta.me)} 条`;
  $('count-peer').textContent = `${fmt(meta.peer)} 条`;
  $('balance-me-bar').style.width = `${share === null ? 0 : share*100}%`;
  $('balance-peer-bar').style.width = `${share === null ? 0 : (1-share)*100}%`;
  $('balance-track').setAttribute('aria-label', share === null ? '无可归属的消息' : `我 ${(share*100).toFixed(1)}%，对方 ${((1-share)*100).toFixed(1)}%`);
  $('balance-index').textContent = share === null ? '没有可归属的消息，无法计算平衡指数。' : `消息数量平衡指数 ${(1-2*Math.abs(share-.5)).toFixed(3)} · 仅衡量消息量，不代表情感投入。`;
  bullets('overview-conclusions', data.conclusions.overview);
  $('notes').textContent = (data.notes || []).join(' ');
}

function rolling(rows, key, i, w=7) {
  if(i<w-1) return null;
  const win=rows.slice(i-w+1,i+1), v=win.map(r=>num(r[key]));
  return v.some(x=>x===null)||win.some((r,j)=>j>0&&utcDate(r.date)-utcDate(win[j-1].date)!==86400000)?null:v.reduce((a,b)=>a+b,0)/w;
}
function renderRiver(data) {
  const rows=data.daily;
  if(!rows.length){placeholder('chart-daily-line','没有可用的日期记录。');return;}
  const values=key=>rows.map((r,i)=>modes.river==='mean'?rolling(rows,key,i):num(r[key]));
  const a=values('me'),b=values('peer'),max=Math.max(1,...a.filter(v=>v!==null),...b.filter(v=>v!==null));
  const lim=Math.ceil(max/Math.pow(10,Math.floor(Math.log10(max))))*Math.pow(10,Math.floor(Math.log10(max)));
  const series=(name,arr,color,sign)=>({name,type:'line',data:arr.map(v=>v===null?null:sign*v),showSymbol:false,smooth:false,connectNulls:false,lineStyle:{color,width:1.7},itemStyle:{color},areaStyle:{color,opacity:.36,origin:0},emphasis:{focus:'series'}});
  mount('chart-daily-line',{legend:{top:0,data:['我','对方']},grid:{left:12,right:18,top:45,bottom:24,containLabel:true},tooltip:{trigger:'axis',formatter:items=>`${escapeHTML(items[0]?.axisValue)}<br>${items.map(i=>`${i.marker}${i.seriesName}：${i.value==null?'—':Math.abs(i.value).toFixed(modes.river==='mean'?1:0)} 条`).join('<br>')}`},xAxis:{...baseTimeAxis(rows.map(r=>r.date)),axisLabel:{color:COLORS.muted,formatter:axisDate,hideOverlap:true}},yAxis:{...yAxis('条'),min:-lim,max:lim,axisLabel:{color:COLORS.muted,formatter:v=>Math.abs(v)},axisLine:{show:false}},series:[series('我',a,COLORS.me,1),series('对方',b,COLORS.peer,-1)]});
}
function renderBalance(data){
 const rows=data.daily, pct=(a,b)=>a+b>0?100*a/(a+b):null;
 const raw=rows.map(r=>num(r.me)===null||num(r.peer)===null?null:pct(+r.me,+r.peer));
 const mean=rows.map((r,i)=>{const a=rolling(rows,'me',i),b=rolling(rows,'peer',i);return a===null||b===null?null:pct(a,b);});
 if(!rows.length){placeholder('chart-balance','暂无日期记录。');return;}
 mount('chart-balance',{legend:{top:0,data:['每日比例','7 日加权比例']},tooltip:{trigger:'axis',valueFormatter:v=>v==null?'—':`${Number(v).toFixed(1)}%`},xAxis:baseTimeAxis(rows.map(r=>r.date)),yAxis:{...yAxis('我方占比'),min:0,max:100,axisLabel:{formatter:'{value}%',color:COLORS.muted}},series:[{name:'每日比例',type:'scatter',data:raw,symbolSize:6,itemStyle:{color:p=>p.value>=50?COLORS.me:COLORS.peer,opacity:.85},markArea:{silent:true,itemStyle:{color:'#edf1eb'},data:[[{yAxis:30},{yAxis:70}]]},markLine:{silent:true,symbol:'none',label:{show:false},lineStyle:{color:'#a29d91',type:'dashed'},data:[{yAxis:50}]}},{name:'7 日加权比例',type:'line',data:mean,showSymbol:false,connectNulls:false,lineStyle:{color:COLORS.ink,width:1.7},itemStyle:{color:COLORS.ink}}]});
}
function renderDaily(data){
 renderRiver(data);renderBalance(data);
 const rows=data.daily;
 mount('chart-daily-bar',{legend:{top:0},tooltip:{trigger:'axis'},xAxis:baseTimeAxis(rows.map(r=>r.date)),yAxis:yAxis('条'),series:[{name:'当日消息',type:'bar',data:rows.map(r=>r.total),itemStyle:{color:'#b7cbc2'},barMaxWidth:10},{name:'7 日均值',type:'line',data:rows.map(r=>r.ma7),showSymbol:false,lineStyle:{color:COLORS.me,width:2}}]});
}

const heatPalette=['#ece7df','#dce8df','#b9d1c2','#8eb19f','#557f70','#355d51'];
const heatLevel=v=>v<=0?0:v<=10?1:v<=50?2:v<=150?3:v<=300?4:5;
const utcDate=d=>new Date(`${d}T00:00:00Z`);
const isoDate=d=>d.toISOString().slice(0,10);
function monthList(rows){
 if(!rows.length)return [];
 const first=utcDate(rows[0].date.slice(0,7)+'-01'),last=rows[rows.length-1].date.slice(0,7),out=[];
 for(let d=first;isoDate(d).slice(0,7)<=last;d=new Date(Date.UTC(d.getUTCFullYear(),d.getUTCMonth()+1,1)))out.push(isoDate(d).slice(0,7));
 return out;
}
function chooseDay(date){
 selectedDay=date;
 const row=currentData.daily.find(r=>r.date===date); if(!row)return;
 $('calendar-detail').textContent=`${date} · 共 ${fmt(row.total)} 条 · 我 ${fmt(row.me)} / 对方 ${fmt(row.peer)} · 纯文本 ${fmt(row.text)}${dateNotes.has(date)?' · 注记：'+dateNotes.get(date):''}`;
 $('note-form').hidden=false;$('day-note').value=dateNotes.get(date)||'';
 document.querySelectorAll('.day-cell').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.date===date)));
}
function renderCalendar(data){
 const months=monthList(data.daily), size=modes.calendar==='year'?1:3;
 $('calendar-months').hidden=modes.calendar==='year';$('calendar-year').hidden=modes.calendar!=='year';
 if(!months.length){$('calendar-months').textContent='没有可用的日期记录。';return;}
 const groups=modes.calendar==='year'?[...new Set(months.map(m=>m.slice(0,4)))]:Array.from({length:Math.ceil(months.length/size)},(_,i)=>months.slice(i*size,i*size+size));
 calendarPage=Math.max(0,Math.min(calendarPage,groups.length-1));const group=groups[calendarPage];
 $('calendar-prev').disabled=calendarPage===0;$('calendar-next').disabled=calendarPage===groups.length-1;
 $('calendar-range').textContent=Array.isArray(group)?`${group[0]}${group.length>1?' — '+group.at(-1):''}`:group;
 if(modes.calendar==='year'){
 const rows=data.daily.filter(r=>r.date.startsWith(group)), dom=$('chart-calendar');dom.style.minWidth='760px';dom.style.height='210px';
 const pieces=[{lte:0,color:heatPalette[0],label:'0'},{min:1,max:10,color:heatPalette[1],label:'1–10'},{min:11,max:50,color:heatPalette[2],label:'11–50'},{min:51,max:150,color:heatPalette[3],label:'51–150'},{min:151,max:300,color:heatPalette[4],label:'151–300'},{min:301,color:heatPalette[5],label:'301+'}];
 const chart=mount('chart-calendar',{tooltip:{formatter:p=>`${p.value[0]}：${p.value[1]} 条`},visualMap:{show:false,type:'piecewise',pieces},calendar:{range:group,top:30,left:40,right:25,cellSize:['auto',20],dayLabel:{firstDay:1,nameMap:['日','一','二','三','四','五','六'],color:COLORS.muted},monthLabel:{color:COLORS.muted,nameMap:'cn'},yearLabel:{show:false},splitLine:{show:false},itemStyle:{color:'#fffefa',borderWidth:2,borderColor:'#fffefa'}},series:[{type:'heatmap',coordinateSystem:'calendar',data:rows.map(r=>[r.date,r.total]),itemStyle:{borderRadius:2}}]});if(chart)chart.on('click',p=>chooseDay(p.value[0]));return;
 }
 const rowMap=new Map(data.daily.map(r=>[r.date,r]));
 $('calendar-months').innerHTML=group.map(m=>{const first=utcDate(m+'-01'),offset=(first.getUTCDay()+6)%7,days=new Date(Date.UTC(first.getUTCFullYear(),first.getUTCMonth()+1,0)).getUTCDate();let cells=['一','二','三','四','五','六','日'].map(d=>`<span class="weekday-label">${d}</span>`).join('')+'<span></span>'.repeat(offset);for(let d=1;d<=days;d++){const date=`${m}-${String(d).padStart(2,'0')}`,r=rowMap.get(date);if(!r){cells+='<span></span>';continue;}const level=heatLevel(r.total);cells+=`<button type="button" class="day-cell${dateNotes.has(date)?' has-note':''}" data-date="${date}" data-level="${level}" style="--heat:${heatPalette[level]}" aria-pressed="${date===selectedDay}" aria-label="${date}，${r.total} 条" title="${date} · ${r.total} 条">${d}</button>`;}return `<div><h3 class="month-title">${m.replace('-',' / ')}</h3><div class="month-days">${cells}</div></div>`;}).join('');
}

function renderMonthlyChart(data){
 const rows=data.monthly, mode=modes.month;
 const configs=mode==='total'?[['消息总数','total','#668e80']]:mode==='active'?[['活跃日占比',null,'#668e80']]:[['活跃日日均','avg_active','#668e80'],['自然日日均','avg_day','#c4cfc4']];
 mount('chart-monthly-avg',{legend:{top:0},tooltip:{trigger:'axis',formatter:items=>{const r=rows[items[0].dataIndex];return `${escapeHTML(r.month)}<br>总量：${fmt(r.total)} 条<br>活跃日：${r.active_days}/${r.calendar_days}<br>活跃日日均：${r.avg_active}<br>自然日日均：${r.avg_day}`;}},xAxis:{type:'category',data:rows.map(r=>r.month),axisLabel:{color:COLORS.muted,hideOverlap:true},axisTick:{show:false}},yAxis:{...yAxis(mode==='active'?'%':'条'),...(mode==='active'?{min:0,max:100,axisLabel:{formatter:'{value}%'}}:{})},series:configs.map(([name,key,color])=>({name,type:'bar',data:rows.map(r=>key?r[key]:r.calendar_days?100*r.active_days/r.calendar_days:null),barMaxWidth:36,itemStyle:{color,borderRadius:[4,4,0,0]}}))});
}
function renderMonthly(data){
 renderMonthlyChart(data);
 table('monthly-table',['月份','消息总数','我','对方','活跃天数','活跃日日均','单日峰值','前五占比'],data.monthly.map(r=>[r.month,fmt(r.total),fmt(r.me),fmt(r.peer),`${r.active_days}/${r.calendar_days}`,r.avg_active,`${fmt(r.peak_total)}（${r.peak_date?.slice(5)||'—'}）`,`${(100*r.top5_share).toFixed(1)}%`]));
}

function renderPeaks(data){
 const top=[...data.daily].filter(r=>r.total>0).sort((a,b)=>b.total-a.total).slice(0,5);
 $('peak-timeline').innerHTML=[...top].sort((a,b)=>a.date.localeCompare(b.date)).map(r=>`<div class="peak-item"><time>${escapeHTML(r.date)}</time><strong>${fmt(r.total)}</strong><small>我 ${fmt(r.me)} / 对方 ${fmt(r.peer)}</small></div>`).join('')||'<p class="caption">没有活跃日期。</p>';
 table('peak-table',['日期','消息总数','我','对方','纯文本'],top.map(r=>[r.date,fmt(r.total),fmt(r.me),fmt(r.peer),fmt(r.text)]));
 $('peak-notes').innerHTML='<h3>月度集中度</h3>'+data.monthly.map(r=>`<p class="caption">${escapeHTML(r.month)}：前 5 天占 ${(100*r.top5_share).toFixed(1)}%，活跃日日均 ${r.avg_active} 条，自然日日均 ${r.avg_day} 条。</p>`).join('');
}

function renderKM(data){
 const people=data.response?.by_person||[], survival=modes.km==='survival';
 if(!people.some(r=>r.km?.length)){placeholder('chart-km','暂无有效的回复等待记录。');return;}
 const series=people.map((r,i)=>{const pts=(r.km||[]).filter(p=>num(p[0])!==null&&+p[0]>=0&&num(p[1])!==null).map(p=>[+p[0]+1,survival?+p[1]:1-p[1]]);if(pts.length&&pts[0][0]>1)pts.unshift([1,survival?1:0]);const color=r.name==='我'||r.name==='我方'?COLORS.me:r.name==='对方'?COLORS.peer:i===0?COLORS.me:COLORS.peer;return {name:r.name,type:'line',step:'end',showSymbol:false,data:pts,itemStyle:{color},lineStyle:{color,width:2}};});
 const max=Math.max(10,...series.flatMap(r=>r.data.map(p=>p[0])));
 mount('chart-km',{legend:{top:0},grid:{left:12,right:22,top:38,bottom:36,containLabel:true},tooltip:{trigger:'axis',formatter:items=>items.map(i=>`${i.marker}${escapeHTML(i.seriesName)}：${(i.value[0]-1).toLocaleString('zh-CN',{maximumFractionDigits:3})} 分钟 · ${(i.value[1]*100).toFixed(1)}%`).join('<br>')},xAxis:{type:'log',logBase:10,min:1,max:Math.pow(10,Math.ceil(Math.log10(max))),name:'分钟',nameLocation:'middle',nameGap:26,axisLabel:{color:COLORS.muted,hideOverlap:true,formatter:v=>{const t=v-1;return t>=1440?`${(t/1440).toFixed(1)}天`:t>=60?`${(t/60).toFixed(1)}h`:`${t}分`; }},splitLine:{show:false}},yAxis:{type:'value',min:0,max:1,axisLabel:{color:COLORS.muted,formatter:v=>`${Math.round(100*v)}%`},splitLine:{lineStyle:{color:COLORS.line}}},series});
}
function renderResponse(data){
 const people=data.response.by_person;renderKM(data);
 $('response-highlights').innerHTML=[['within_1','1 分钟内'],['within_5','5 分钟内'],['within_30','30 分钟内']].map(([key,label])=>`<div class="response-stat"><small>${label}</small>${people.map((r,i)=>`<strong style="color:${r.name==='对方'?COLORS.peer:r.name==='我'||r.name==='我方'?COLORS.me:i===0?COLORS.me:COLORS.peer}">${escapeHTML(r.name)} ${num(r[key])===null?'—':`${escapeHTML(r[key])}%`}</strong>`).join('')}</div>`).join('');
 table('response-table',['接话方','机会数','右删失','中位等待（分）','1 分钟内','5 分钟内','30 分钟内','末条起算 5 分钟'],people.map(r=>[r.name,fmt(r.opportunities),fmt(r.censored),r.median_min??'—',`${r.within_1}%`,`${r.within_5}%`,`${r.within_30}%`,`${r.alt_within_5}%`]));bullets('response-conclusions',data.conclusions.response);
}

function renderSessionChart(data){
 const rows=data.sessions.thresholds,mode=modes.session;
 if(!rows.length){placeholder('chart-sessions','暂无会话数据。');return;}
 const labels=rows.map(r=>`${r.minutes} 分钟`), duration=mode==='duration';
 const values=rows.map(r=>mode==='init'?[r.count?100*r.init_me/r.count:null,r.count?100*r.init_peer/r.count:null]:[num(r.me_both),num(r.peer_both)]);
 $('session-caption').textContent=mode==='init'?'发起比例 = 发起次数 / 会话总数。':mode==='reply'?'使用后端返回的“发起且有回应”百分比，完整口径见附录。':'后端返回的全部会话持续时间中位数，未区分发起方。';
 const points=(i)=>values.map((r,j)=>[r[i],j]).filter(p=>p[0]!==null);
 const common={legend:{top:0},tooltip:{trigger:'item'},grid:{left:10,right:25,top:36,bottom:24,containLabel:true},xAxis:{...yAxis(duration?'分钟':'%'),min:0,...(!duration?{max:100,axisLabel:{formatter:'{value}%'}}:{})},yAxis:{type:'category',data:labels,inverse:true,axisTick:{show:false},axisLabel:{color:COLORS.muted}}};
 const series=duration?[{name:'持续时间中位数',type:'bar',data:rows.map(r=>r.median_minutes),barMaxWidth:18,itemStyle:{color:COLORS.me,borderRadius:[0,4,4,0]}}]:[{type:'custom',silent:true,renderItem:(p,api)=>{const a=api.coord([api.value(0),api.value(2)]),b=api.coord([api.value(1),api.value(2)]);return {type:'line',shape:{x1:a[0],y1:a[1],x2:b[0],y2:b[1]},style:{stroke:'#b6b5a9',lineWidth:2}};},data:values.map((r,i)=>[r[0],r[1],i]).filter(r=>r[0]!==null&&r[1]!==null),encode:{x:[0,1],y:2},tooltip:{show:false}},{name:'我',type:'scatter',data:points(0),symbolSize:12,itemStyle:{color:COLORS.me},tooltip:{formatter:p=>`我 · ${labels[p.value[1]]}：${p.value[0].toFixed(1)}%`}},{name:'对方',type:'scatter',data:points(1),symbolSize:10,symbol:'diamond',itemStyle:{color:COLORS.peer},tooltip:{formatter:p=>`对方 · ${labels[p.value[1]]}：${p.value[0].toFixed(1)}%`}}];
 mount('chart-sessions',{...common,series});
}
function renderSessions(data){
 const rows=data.sessions.thresholds;renderSessionChart(data);
 table('session-table',['静默阈值','会话数','我发起','对方发起','双方参与','我发起且有回应','对方发起且有回应','条数中位数','话轮中位数','持续中位数（分）'],rows.map(r=>[`${r.minutes} 分钟`,fmt(r.count),r.init_me,r.init_peer,`${r.both_share}%`,`${r.me_both}%`,`${r.peer_both}%`,r.median_messages,r.median_turns,r.median_minutes]));bullets('session-conclusions',data.conclusions.sessions);
}

function renderBurst(data) {
  const row = data.burstiness;
  if(!row?.hist?.length){placeholder('chart-burst','暂无突发性随机参照。');bullets('burst-conclusions',data.conclusions.burstiness);return;}
  mount('chart-burst', {
    tooltip: { trigger: 'axis' },
    xAxis: { type: 'value', name: '突发性系数 B', nameTextStyle: { color: COLORS.muted }, min: Math.min(...row.hist.map((item) => item.x)) - 0.01,
      max: Math.max(row.observed, row.null_hi) + 0.01, axisLabel: { color: COLORS.muted, formatter: (value) => value.toFixed(2) } },
    yAxis: yAxis('随机次数'),
    series: [{
      type: 'bar', data: row.hist.map((item) => [item.x, item.n]),
      itemStyle: { color: '#b7cbc2' }, barWidth: '82%',
      markLine: {
        symbol: 'none', label: { formatter: `观测 ${row.observed}`, color: COLORS.peer, fontSize: 11 },
        lineStyle: { color: COLORS.peer, width: 2 },
        data: [{ xAxis: row.observed }],
      },
      markArea: {
        silent: true,
        itemStyle: { color: 'rgba(85,124,115,0.10)' },
        label: { show: true, position: 'insideTop', color: COLORS.muted, fontSize: 10, formatter: '随机参照 95%' },
        data: [[{ xAxis: row.null_lo }, { xAxis: row.null_hi }]],
      },
    }],
  });
  bullets('burst-conclusions', data.conclusions.burstiness);
}


function renderHourly(data){
 const rows=data.circadian.hourly,polar=modes.hour==='polar',labels=rows.map(r=>String(r.hour).padStart(2,'0'));
 const series=[['我','me_pct',COLORS.me],['对方','peer_pct',COLORS.peer]].map(([name,key,color])=>({name,type:polar?'bar':'line',...(polar?{coordinateSystem:'polar',roundCap:true,barGap:'10%'}:{showSymbol:false,lineStyle:{color,width:2}}),data:rows.map(r=>r[key]),itemStyle:{color,opacity:.9}}));
 const max=Math.max(1,...rows.flatMap(r=>[r.me_pct,r.peer_pct]));
 const option=polar?{polar:{radius:['27%','72%'],center:['50%','53%']},angleAxis:{type:'category',data:labels,startAngle:90,clockwise:true,axisLabel:{interval:2,color:COLORS.muted,formatter:v=>v+':00'},axisLine:{lineStyle:{color:COLORS.line}},axisTick:{show:false},splitLine:{show:false}},radiusAxis:{min:0,max:Math.ceil(max/2)*2,axisLabel:{fontSize:9,color:COLORS.muted,formatter:'{value}%'},axisLine:{show:false},axisTick:{show:false},splitLine:{lineStyle:{color:COLORS.line,type:'dashed'}}}}:{xAxis:{type:'category',data:labels,axisLabel:{interval:2,color:COLORS.muted},axisTick:{show:false}},yAxis:yAxis('%')};
 mount('chart-hourly',{...option,legend:{top:0},tooltip:{trigger:polar?'item':'axis',valueFormatter:v=>`${v}%`},series});
}
function renderCircadian(data){
 renderHourly(data);
  const values = data.circadian.heat.map((row) => [row.hour, row.dow, row.avg]);
  mount('chart-weekday', {
    tooltip: { formatter: (params) => `${['周一', '周二', '周三', '周四', '周五', '周六', '周日'][params.value[1]]} ${params.value[0]} 时：每天平均 ${params.value[2]} 条` },
    grid: { left: 56, right: 76, top: 16, bottom: 44, containLabel: true },
    xAxis: { type: 'category', data: [...Array(24).keys()], splitArea: { show: true },
      axisLabel: { color: COLORS.muted, interval: 2 }, axisTick: { show: false } },
    yAxis: { type: 'category', inverse:true, data: ['周一', '周二', '周三', '周四', '周五', '周六', '周日'],
      axisLabel: { color: COLORS.muted }, axisTick: { show: false }, splitArea: { show: true } },
    visualMap: { min: 0, max: Math.max(...data.circadian.heat.map((row) => row.avg), 1), calculable: false,
      orient: 'vertical', right: 4, top: 'center', itemWidth: 12, itemHeight: 100,
      textStyle: { color: COLORS.muted, fontSize: 11 },
      inRange: { color: ['#f7f2eb', '#e1eae3', '#c1d5c9', '#96b5a7', '#668e80'] } },
    series: [{ type: 'heatmap', data: values, itemStyle: { borderColor: '#fff', borderWidth: 1 } }],
  });
  bullets('circadian-conclusions', data.conclusions.circadian);
}

function renderLanguage(data){
 const block=data.language;
 if(!block.available){placeholder('chart-language',block.reason||'当前没有足够的语言分析数据。');$('language-table').innerHTML='';bullets('language-conclusions',data.conclusions.language);return;}
 const days=block.blocks.map(r=>`第 ${r.day} 天`),titles=['功能词风格','字面相似度','语义相似度与错配基线'];
 const series=[['功能词风格','style',COLORS.me,0],['字面相似度','lexical','#a28d6b',1],['语义相似度','semantic',COLORS.peer,2],['语义错配基线','baseline','#96988e',2]].map(([name,key,color,index])=>({name,type:'line',xAxisIndex:index,yAxisIndex:index,data:block.blocks.map(r=>r[key]),showSymbol:true,symbolSize:4,connectNulls:false,lineStyle:{color,width:1.8,type:key==='baseline'?'dashed':'solid'},itemStyle:{color}}));
 mount('chart-language',{tooltip:{trigger:'axis'},legend:{top:0,textStyle:{fontSize:10}},title:titles.map((text,i)=>({text,left:10,top:`${8+i*30}%`,textStyle:{fontSize:12,fontWeight:500,color:COLORS.ink}})),grid:[{top:'13%',height:'23%',left:35,right:16},{top:'43%',height:'23%',left:35,right:16},{top:'73%',height:'20%',left:35,right:16}],xAxis:titles.map((_,i)=>({type:'category',gridIndex:i,data:days,axisLabel:{show:i===2,color:COLORS.muted,hideOverlap:true},axisTick:{show:false}})),yAxis:titles.map((_,i)=>({type:'value',gridIndex:i,min:0,max:1,splitNumber:2,axisLabel:{color:COLORS.muted},splitLine:{lineStyle:{color:COLORS.line}}})),series});
 table('language-table',['指标','前半段中位数','后半段中位数','每周变化'],block.medians.map(r=>[r.metric,r.first,r.second,r.slope]));bullets('language-conclusions',data.conclusions.language);
}
function renderLandscape(data){
 const rows=data.daily,points=[],w=14;let skipped=0;
 for(let i=w-1;i<rows.length;i+=7){const win=rows.slice(i-w+1,i+1),active=win.filter(r=>r.total>0),gaps=active.slice(1).map((r,j)=>(utcDate(r.date)-utcDate(active[j].date))/86400000);if(gaps.length<3||win.some((r,j)=>j>0&&utcDate(r.date)-utcDate(win[j-1].date)!==86400000)){skipped++;continue;}const n=gaps.length,mu=gaps.reduce((a,b)=>a+b,0)/n,r=Math.sqrt(gaps.reduce((a,b)=>a+(b-mu)**2,0)/n)/mu;const B=(Math.sqrt(n+1)*r-Math.sqrt(n-1))/((Math.sqrt(n+1)-2)*r+Math.sqrt(n-1));points.push([win.reduce((a,b)=>a+Number(b.total),0)/w,B,win[0].date,win.at(-1).date,i]);}
 $('landscape-note').textContent=`14 个连续自然日窗口，每 7 天取样；有效窗口 ${points.length}，因活跃日间隔不足或日期不连续跳过 ${skipped}。活跃日间隔突发性与逐消息突发性不同；不作关系分类。`;
 if(!points.length){placeholder('chart-landscape','没有足够的活跃日期估计有限样本突发性。');return;}
 const colors=points.map((_,i)=>{const t=i/Math.max(1,points.length-1);return `rgb(${Math.round(188-106*t)},${Math.round(172-52*t)},${Math.round(146-39*t)})`;});
 const segments=[];for(let i=1;i<points.length;i++)if(points[i][4]-points[i-1][4]===7)segments.push({type:'line',silent:true,symbol:'none',data:[points[i-1],points[i]],lineStyle:{color:'#a6b6a8',width:1.5},tooltip:{show:false}});
 mount('chart-landscape',{grid:{left:10,right:25,top:24,bottom:38,containLabel:true},tooltip:{trigger:'item',formatter:p=>`${p.value[2]} — ${p.value[3]}<br>日均 ${p.value[0].toFixed(1)} 条<br>活跃日突发性 ${p.value[1].toFixed(3)}`},xAxis:{...yAxis(''),name:'日均消息数',nameLocation:'middle',nameGap:26,min:0},yAxis:{...yAxis('活跃日 Bₙ'),min:-1,max:1},series:[...segments,{type:'scatter',data:points.map((p,i)=>({value:p,itemStyle:{color:colors[i]},label:{show:i===0||i===points.length-1,formatter:i===0?'最早有效窗口':'最近有效窗口',position:i===0?'top':'left',align:i===0?'center':'right',distance:8,color:COLORS.muted,fontSize:10}})),symbolSize:10}]});
}

function wordDenominators(words){
 // Only use explicit, sender-specific effective token totals if provided by API.
 const a=num(words?.tokens_me),b=num(words?.tokens_peer);return a>0&&b>0?[a,b]:null;
}
function renderWordChart(data){
 const words=data.words,top=(words?.top||[]).slice(0,20).reverse(),den=wordDenominators(words),rate=modes.word==='rate'&&den;
 document.querySelector('[data-word="rate"]').disabled=!den;
 $('word-rate-note').textContent=den?'每千词频率按双方各自的有效词总数归一化；词汇按合计原始次数选取。':'当前接口未提供双方各自有效词总数，仅展示原始次数；不以消息数冒充有效词分母。';
 if(!top.length){placeholder('chart-words','没有可用正文，无法统计词频。');return;}
 const a=top.map(r=>rate?1000*r.me/den[0]:Number(r.me)),b=top.map(r=>rate?1000*r.peer/den[1]:Number(r.peer)),lim=Math.max(1,...a,...b);
 mount('chart-words',{legend:{top:0},grid:{left:26,right:26,top:42,bottom:28,containLabel:true},tooltip:{trigger:'axis',formatter:items=>`${escapeHTML(items[0]?.axisValue)}<br>${items.map(i=>`${i.marker}${i.seriesName}：${Math.abs(i.value).toFixed(rate?2:0)}`).join('<br>')}`},xAxis:{type:'value',min:-lim,max:lim,axisLabel:{color:COLORS.muted,formatter:v=>Math.abs(v)},splitLine:{lineStyle:{color:COLORS.line}}},yAxis:{type:'category',data:top.map(r=>r.word),axisLabel:{color:COLORS.ink,width:80,overflow:'truncate'},axisTick:{show:false},axisLine:{show:false}},series:[{name:'我',type:'bar',stack:'mirror',data:a.map(v=>-v),barMaxWidth:15,itemStyle:{color:COLORS.me,borderRadius:[4,0,0,4]}},{name:'对方',type:'bar',stack:'mirror',data:b,barMaxWidth:15,itemStyle:{color:COLORS.peer,borderRadius:[0,4,4,0]}}]});
}
function renderWords(data,contact,clouds){
 const words=data.words;renderWordChart(data);
 if(!words?.top?.length){['word-table','emoji-note','clouds','month-word-table'].forEach(id=>$(id).innerHTML='');bullets('word-conclusions',data.conclusions.words);return;}
 table('word-table',['词','次数','出现消息数','我 / 对方'],words.top.map(r=>[r.word,fmt(r.count),fmt(r.messages),`${r.me} / ${r.peer}`]));
 $('emoji-note').textContent=words.emoji?.length?`方括号表情共 ${words.emoji_total} 个，最常见：${words.emoji.slice(0,6).map(r=>`${r.name} ${r.count}`).join('、')}。`:'没有方括号表情记录。';
 bullets('word-conclusions',data.conclusions.words);
 const target=$('clouds');target.replaceChildren();const url=clouds?.['全部'];if(url){const card=document.createElement('div');card.className='cloud';const h=document.createElement('h3');h.textContent='总体词云 · 词汇印象';const img=document.createElement('img');img.alt='总体词云';img.loading='eager';img.src=url;card.append(h,img);target.append(card);}
 table('month-word-table',['月份','文本条数','有效词次','高频词'],(words.months||[]).map(m=>{const r=words.per_month[m];return [m,fmt(r.messages),fmt(r.tokens),r.top.slice(0,6).map(i=>`${i.word}(${i.count})`).join('、')];}));
}

function buildCloudMap(data, contact) {
  const map = {};
  const range = new URLSearchParams();
  if ($('start').value) range.set('start', $('start').value);
  if ($('end').value) range.set('end', $('end').value);
  const suffix = range.toString() ? `&${range}` : '';
  const base = `/api/wordcloud?contact=${encodeURIComponent(contact)}&month=all&who=all${suffix}`;
  map['全部'] = base;
  map['我'] = `/api/wordcloud?contact=${encodeURIComponent(contact)}&month=all&who=${encodeURIComponent('我')}${suffix}`;
  map['对方'] = `/api/wordcloud?contact=${encodeURIComponent(contact)}&month=all&who=${encodeURIComponent('对方')}`;
  (data.words?.months || []).forEach((month) => {
    map[month] = `/api/wordcloud?contact=${encodeURIComponent(contact)}&month=${month}&who=all`;
  });
  return map;
}

function renderAll(data, contact, clouds) {
  currentData=data; calendarPage=0; selectedDay=null; dateNotes.clear();
  $('calendar-detail').textContent='选择日期查看消息明细。';$('note-form').hidden=true;
  Object.assign(modes,{river:'raw',calendar:'month',month:'avg',km:'cdf',session:'init',hour:'polar',word:'raw'});
  Object.entries(modes).forEach(([key,value])=>document.querySelectorAll(`[data-${key}]`).forEach(b=>b.setAttribute('aria-pressed',String(b.dataset[key]===value))));
  deferred.clear();
  $('empty').hidden = true;
  $('result').hidden = false;
  $('chapter-nav').hidden = false;
  charts.splice(0).forEach((chart) => chart.dispose());
  const failures=[];const safe = (label, fn) => {
    try { fn(); } catch (error) { console.error(label, error);failures.push(label); }
  };
  safe('overview', () => renderOverview(data));
  safe('daily', () => renderDaily(data));
  safe('calendar', () => renderCalendar(data));
  safe('monthly', () => renderMonthly(data));
  safe('peaks', () => renderPeaks(data));
  safe('response', () => renderResponse(data));
  safe('sessions', () => renderSessions(data));
  safe('burst', () => renderBurst(data));
  safe('circadian', () => renderCircadian(data));
  safe('landscape', () => renderLandscape(data));
  safe('language', () => renderLanguage(data));
  safe('words', () => renderWords(data, contact, clouds || buildCloudMap(data, contact)));
  return failures;
}

async function loadContacts() {
  try {
    const response = await fetch('/api/contacts');
    if (!response.ok) return;
    const body = await response.json();
    $('contact-list').innerHTML = body.contacts
      .slice(0, 40).map((item) => `<option value="${escapeHTML(item.label)}"></option>`).join('');
  } catch (error) { /* contact list is optional */ }
}

async function run() {
  const contact = $('contact').value.trim();
  const start = $('start').value;
  const end = $('end').value;
  const status = $('status');
  if (!contact) { status.textContent = '请先填写联系人。'; return; }
  if (start && end && start > end) { status.textContent = '开始日期不能晚于结束日期。'; return; }
  status.textContent = '正在解析本地数据库并计算…';
  $('run').disabled = true;
  try {
    const params = new URLSearchParams({ contact });
    if (start) params.set('start', start);
    if (end) params.set('end', end);
    const response = await fetch(`/api/analysis?${params}`);
    const body = await response.json();
    if (!response.ok) throw new Error(body.error || '分析失败');
    const failures=renderAll(body, contact);
    status.textContent = `完成 · ${body.meta.messages} 条消息 · ${body.meta.source}${failures.length?' · 未渲染：'+failures.join('、'):''}`;
  } catch (error) {
    status.textContent = error.message;
  } finally {
    $('run').disabled = false;
  }
}


const rerenders={river:renderRiver,calendar:renderCalendar,month:renderMonthlyChart,km:renderKM,session:renderSessionChart,hour:renderHourly,word:renderWordChart};
Object.entries(rerenders).forEach(([key,render])=>document.querySelectorAll(`[data-${key}]`).forEach(b=>b.addEventListener('click',()=>{if(!currentData||b.disabled)return;modes[key]=b.dataset[key];document.querySelectorAll(`[data-${key}]`).forEach(x=>x.setAttribute('aria-pressed',String(x===b)));if(key==='calendar')calendarPage=0;render(currentData);}))); 
$('calendar-prev').addEventListener('click',()=>{if(currentData){calendarPage--;renderCalendar(currentData);}});
$('calendar-next').addEventListener('click',()=>{if(currentData){calendarPage++;renderCalendar(currentData);}});
$('calendar-months').addEventListener('click',e=>{const b=e.target.closest('.day-cell');if(b)chooseDay(b.dataset.date);});
$('note-form').addEventListener('submit',e=>{e.preventDefault();if(!selectedDay)return;const note=$('day-note').value.trim();if(note)dateNotes.set(selectedDay,note);else dateNotes.delete(selectedDay);chooseDay(selectedDay);if(modes.calendar==='month')renderCalendar(currentData);});
document.querySelectorAll('details').forEach(d=>d.addEventListener('toggle',()=>{if(!d.open)return;requestAnimationFrame(()=>{for(const [id,option] of [...deferred])if(d.contains($(id)))mount(id,option);charts.forEach(c=>{if(d.contains(c.getDom()))c.resize();});});}));
(function boot() {
  if (window.__INSIGHT__) {
    const { data, clouds } = window.__INSIGHT__;
    $('contact').value = data.meta.contact || '';
    const failures=renderAll(data, data.meta.contact, clouds);
    $('status').textContent = `离线报告 · ${data.meta.messages} 条消息${failures.length?' · 未渲染：'+failures.join('、'):''}`;
    $('analysis-form').addEventListener('submit', (event) => event.preventDefault());
    $('run').disabled = true;
    ['contact','start','end'].forEach(id => $(id).disabled = true);
    return;
  }
  loadContacts();
  $('analysis-form').addEventListener('submit', (event) => { event.preventDefault(); run(); });
  const preset = new URLSearchParams(location.search).get('contact');
  if (preset) {
    $('contact').value = preset;
    const start = new URLSearchParams(location.search).get('start');
    const end = new URLSearchParams(location.search).get('end');
    if (start) $('start').value = start;
    if (end) $('end').value = end;
    run();
  }
})();

/* ---------- 数据源发现、联系人联想、按章节生成报告 ---------- */
(function () {
  const el = (id) => document.getElementById(id);
  const params = new URLSearchParams(location.search);
  const state = { profile: params.get('profile') || null, sections: [], timer: null };

  document.documentElement.classList.add('js-ready');

  /* 1. 离线报告：隐藏数据源与报告面板，并按勾选裁剪章节 */
  if (window.__INSIGHT__) {
    el('setup-bar')?.remove();
    el('report-panel')?.remove();
    const keys = window.__REPORT_SECTIONS__;
    if (Array.isArray(keys) && keys.length) {
      setTimeout(() => {
        document.querySelectorAll('main section[id]').forEach((section) => {
          const key = section.id === 'appendix' ? 'appendix' : section.id.replace(/^sec-/, '');
          if (!keys.includes(key)) section.remove();
        });
        document.querySelectorAll('#chapter-nav .nav-link').forEach((link) => {
          const target = (link.getAttribute('href') || '').replace('#', '');
          if (target && !document.getElementById(target)) link.remove();
        });
      }, 0);
    }
    return;
  }

  /* 2. 所有 API 请求自动带上当前数据源 */
  const rawFetch = window.fetch.bind(window);
  window.fetch = (input, init) => {
    let url = typeof input === 'string' ? input : input.url;
    if (state.profile && url.startsWith('/api/') && !url.includes('profile=')) {
      url += (url.includes('?') ? '&' : '?') + 'profile=' + encodeURIComponent(state.profile);
    }
    return rawFetch(url, init);
  };

  /* 3. 数据源状态 */
  function paintSetup(info) {
    const bar = el('setup-bar');
    if (!bar) return;
    bar.classList.toggle('ok', !!info.found);
    bar.classList.toggle('warn', !info.found);
    el('setup-title').textContent = info.found
      ? (info.demo ? '演示模式：使用内置合成数据' : '已找到本机微信数据')
      : '没有找到可用的聊天数据';
    const detail = info.found
      ? [info.profile, info.db_dir].filter(Boolean).join(' · ')
      : (info.message || '请手动指定密钥目录');
    el('setup-detail').textContent = detail.length > 110 ? detail.slice(0, 108) + '…' : detail;
    if (!info.found) el('setup-form').hidden = false;
  }

  async function scan(profile) {
    const query = profile ? '?profile=' + encodeURIComponent(profile) : '';
    const response = await rawFetch('/api/setup' + query);
    return response.json();
  }

  scan(state.profile).then((info) => {
    if (!state.profile && info.profile) state.profile = info.profile;
    paintSetup(info);
  }).catch(() => paintSetup({ found: false, message: '无法连接到本地服务' }));

  el('setup-rescan')?.addEventListener('click', async () => {
    el('setup-title').textContent = '正在重新查找…';
    try { paintSetup(await scan(state.profile)); }
    catch { paintSetup({ found: false, message: '查找失败，请手动指定目录' }); }
  });

  el('setup-manual')?.addEventListener('click', () => {
    const form = el('setup-form');
    form.hidden = !form.hidden;
    if (!form.hidden) el('profile-path').focus();
  });

  el('setup-form')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const path = el('profile-path').value.trim();
    if (!path) return;
    const info = await scan(path).catch(() => null);
    if (info?.found) {
      const next = new URL(location.href);
      next.searchParams.set('profile', path);
      const contact = el('contact')?.value.trim();
      if (contact) next.searchParams.set('contact', contact);
      location.href = next.toString();
    } else {
      paintSetup({ found: false, message: info?.message || '这个目录里没有 config.json 与 all_keys.json' });
    }
  });

  /* 4. 联系人关键词联想 */
  const input = el('contact');
  const box = el('contact-suggest');
  if (input && box) {
    const close = () => { box.hidden = true; box.innerHTML = ''; };
    input.addEventListener('input', () => {
      clearTimeout(state.timer);
      const value = input.value.trim();
      if (!value) return close();
      state.timer = setTimeout(async () => {
        try {
          const data = await (await fetch('/api/contacts?q=' + encodeURIComponent(value))).json();
          const items = (data.contacts || []).slice(0, 8);
          if (!items.length) { box.innerHTML = '<div class="s-empty">没有匹配的联系人</div>'; box.hidden = false; return; }
          box.innerHTML = items.map((item) => {
            const nick = item.nickname && item.nickname !== item.label ? `<span class="s-nick">${item.nickname}</span>` : '';
            return `<button type="button" role="option" data-label="${encodeURIComponent(item.label)}"><span class="s-remark">${item.label}</span>${nick}</button>`;
          }).join('');
          box.hidden = false;
        } catch { close(); }
      }, 220);
    });
    box.addEventListener('click', (event) => {
      const button = event.target.closest('button[data-label]');
      if (!button) return;
      input.value = decodeURIComponent(button.dataset.label);
      close();
      el('analysis-form')?.requestSubmit();
    });
    input.addEventListener('keydown', (event) => { if (event.key === 'Escape') close(); });
    document.addEventListener('click', (event) => {
      if (!box.contains(event.target) && event.target !== input) close();
    });
  }

  /* 5. 报告章节勾选与下载 */
  async function buildReportPanel() {
    const panel = el('report-panel');
    if (!panel || state.sections.length) return;
    try {
      const data = await (await fetch('/api/sections')).json();
      state.sections = data.sections;
      el('report-options').innerHTML = data.sections.map((item, index) =>
        `<label><input type="checkbox" value="${item.key}" ${index < data.sections.length ? 'checked' : ''}>${item.label}</label>`).join('');
    } catch { return; }
    panel.hidden = false;
  }

  function chosen() {
    return Array.from(document.querySelectorAll('#report-options input:checked')).map((item) => item.value);
  }

  el('select-all')?.addEventListener('click', () => {
    document.querySelectorAll('#report-options input').forEach((item) => { item.checked = true; });
  });
  el('select-none')?.addEventListener('click', () => {
    document.querySelectorAll('#report-options input').forEach((item) => { item.checked = false; });
  });

  el('make-report')?.addEventListener('click', async () => {
    const contact = el('contact')?.value.trim();
    if (!contact) { el('report-status').textContent = '先填写联系人。'; return; }
    const keys = chosen();
    if (!keys.length) { el('report-status').textContent = '至少勾选一个章节。'; return; }
    const status = el('report-status');
    const button = el('make-report');
    status.textContent = '正在生成报告（首次需要生成词云，约 20 秒）…';
    button.disabled = true;
    const query = new URLSearchParams({ contact, sections: keys.join(',') });
    const start = el('start')?.value;
    const end = el('end')?.value;
    if (start) query.set('start', start);
    if (end) query.set('end', end);
    if (state.profile) query.set('profile', state.profile);
    try {
      const response = await rawFetch('/api/report?' + query.toString());
      if (!response.ok) throw new Error((await response.json()).error || '生成失败');
      const blob = await response.blob();
      const link = document.createElement('a');
      link.href = URL.createObjectURL(blob);
      link.download = `聊天记录报告-${contact}.html`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 4000);
      status.textContent = `已生成：包含 ${keys.length} 个章节，可直接打开或打印为 PDF。`;
    } catch (error) {
      status.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });

  /* 6. 分析完成后显示报告面板 */
  const statusNode = el('status');
  if (statusNode) {
    new MutationObserver(() => {
      if ((statusNode.textContent || '').startsWith('完成')) buildReportPanel();
    }).observe(statusNode, { childList: true, characterData: true, subtree: true });
  }
  if (params.get('contact')) setTimeout(buildReportPanel, 1500);
})();
