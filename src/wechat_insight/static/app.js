/* Chat insight dashboard: renders ECharts from /api/analysis. */
const COLORS = { me: '#52786b', peer: '#a56c78', ink: '#373c37', muted: '#676b62', line: '#e3e1d8' };
const decalHatch = {symbol: 'rect', symbolSize: 1, dashArrayX: [1, 0], dashArrayY: [2, 5], rotation: -Math.PI / 4, color: 'rgba(55,60,55,.28)'};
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
const caption = (id, text) => { const el = $(id); if (el) el.textContent = text || ''; };
const readout = (id, items) => {
  const el = $(id);
  if (!el) return;
  el.innerHTML = (items || []).map(([label, value]) =>
    `<div class="readout"><small>${escapeHTML(label)}</small><strong>${escapeHTML(value ?? '—')}</strong></div>`).join('');
};
const duration = (value) => {
  const seconds = num(value);
  if (seconds === null) return '—';
  if (seconds < 90) return `${Math.round(seconds)} 秒`;
  if (seconds < 3600) return `${(seconds / 60).toFixed(1)} 分钟`;
  if (seconds < 86400) return `${(seconds / 3600).toFixed(1)} 小时`;
  return `${(seconds / 86400).toFixed(1)} 天`;
};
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

let resizeHandle;
window.addEventListener('resize', () => { clearTimeout(resizeHandle); resizeHandle = setTimeout(() => charts.forEach(chart => chart.resize()), 100); });

function renderMath(root) {
  if (!window.katex) return;
  (root || document).querySelectorAll('[data-tex]').forEach((el) => {
    const tex = el.dataset.tex;
    if (!tex || el.dataset.rendered === tex) return;
    try {
      katex.render(tex, el, {
        displayMode: el.dataset.display === '1',
        throwOnError: false,
        strict: 'ignore',
        output: 'html',
      });
      el.dataset.rendered = tex;
    } catch (error) {
      el.textContent = tex;
    }
  });
}

function renderHypotheses(data) {
  const items = Array.isArray(data.hypotheses) ? data.hypotheses : [];
  const verdictNote = (item) => {
    if (item.p == null) return '';
    return item.passes_bonferroni
      ? `越过 Bonferroni α′ = ${item.bonferroni_alpha}`
      : `未越过 Bonferroni α′ = ${item.bonferroni_alpha}`;
  };
  items.forEach((item) => {
    const root = document.querySelector(`[data-hypothesis="${item.id}"]`);
    if (!root) return;
    root.dataset.decision = item.decision;
    const fill = (field, value) => {
      const el = root.querySelector(`[data-field="${field}"]`);
      if (el && value != null) el.textContent = value;
      return el;
    };
    ['code', 'kicker', 'title', 'question', 'test', 'n_label', 'stat_text', 'p_text', 'p_label',
      'effect_text', 'effect_ci', 'assumption', 'alt_note'].forEach((field) => fill(field, item[field]));
    fill('p_note', verdictNote(item));
    const verdict = fill('verdict', item.verdict);
    if (verdict) verdict.dataset.decision = item.decision;
    fill('plain', item.plain);
    [['null_tex', item.null_tex], ['alt_tex', item.alt_tex], ['effect_tex', item.effect_tex]]
      .forEach(([field, tex]) => {
        const el = root.querySelector(`[data-field="${field}"]`);
        if (el && tex) {
          el.dataset.tex = tex;
          el.dataset.display = el.dataset.display || '0';
        }
      });
    const extra = root.querySelector('[data-field="extra"]');
    if (extra) {
      const groups = item.extra || [];
      extra.hidden = !groups.length;
      extra.innerHTML = groups.map((group) => `<summary>${escapeHTML(group.label)}</summary>` +
        (group.items || []).map((entry) =>
          `<p class="extra-item" data-pass="${entry.pass ? 'yes' : 'no'}">${escapeHTML(entry.text)}</p>`).join('') +
        (group.note ? `<p class="caption">${escapeHTML(group.note)}</p>` : '')).join('');
    }
  });
}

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
  if(!rows.length){placeholder('chart-daily-line','没有可用的日期记录。');caption('river-caption','');readout('river-readout',[]);return;}
  const overview=data.overview||{}, peak=overview.peak, meanMode=modes.river==='mean';
  const zero=Math.max(0, rows.length-Number(overview.active_days ?? 0));
  const totalRoll=rows.map((r,i)=>rolling(rows,'total',i));
  const lastMean=[...totalRoll].reverse().find(v=>v!==null);
  const values=key=>rows.map((r,i)=>meanMode?rolling(rows,key,i):num(r[key]));
  const a=values('me'),b=values('peer'),max=Math.max(1,...a.filter(v=>v!==null),...b.filter(v=>v!==null));
  const lim=Math.ceil(max/Math.pow(10,Math.floor(Math.log10(max))))*Math.pow(10,Math.floor(Math.log10(max)));
  const single=rows.length===1;
  const peakIdx=peak?.date?rows.findIndex(r=>r.date===peak.date):-1;
  const peakLabel=peak?.date?(meanMode?`峰值日 ${axisDate(peak.date)}`:`峰值 ${axisDate(peak.date)} · ${fmt(peak.total)} 条`):'';
  const peakLine=peak?.date?{silent:true,symbol:'none',lineStyle:{color:COLORS.muted,width:1,type:'dashed'},label:{show:true,position:'insideEndTop',rotate:0,color:COLORS.muted,fontSize:10,formatter:peakLabel,...(peakIdx>=rows.length-3?{align:'right'}:{})},data:[{xAxis:peak.date}]}:undefined;
  const gapCount=Number(overview.longest_gap||0);
  const gapBand=gapCount>0&&overview.gap_start&&overview.gap_end?{silent:true,itemStyle:{color:'rgba(162,141,107,0.10)'},label:{show:gapCount>=14,position:'insideTop',color:COLORS.muted,fontSize:10,formatter:`空档 ${gapCount} 天`},data:[[{xAxis:overview.gap_start},{xAxis:overview.gap_end}]]}:undefined;
  const series=single
    ?(name,arr,color,sign)=>({name,type:'bar',data:arr.map(v=>v===null?null:sign*v),barMaxWidth:54,itemStyle:{color,borderRadius:sign>0?[4,4,0,0]:[0,0,4,4]},emphasis:{focus:'series'}})
    :(name,arr,color,sign)=>({name,type:'line',data:arr.map(v=>v===null?null:sign*v),showSymbol:false,smooth:false,connectNulls:false,lineStyle:{color,width:1.7},itemStyle:{color},areaStyle:{color,opacity:.36,origin:0},emphasis:{focus:'series'}});
  const meSeries=series('我',a,COLORS.me,1), peerSeries=series('对方',b,COLORS.peer,-1);
  meSeries.markLine=peakLine;meSeries.markArea=gapBand;
  caption('river-caption', (single
    ? `只有一天记录：${rows[0].date} 共 ${fmt(rows[0].total)} 条。`
    : peak?.date ? `聊得最多的一天是 ${peak.date}（${fmt(peak.total)} 条），其余日子按日期排列。` : '')
    + ` 共 ${rows.length} 个自然日，其中 ${zero} 天没有消息。纵轴 ±${lim} 条。`
    + (meanMode ? ' 前 6 天不足 7 日，不画均值。' : ''));
  readout('river-readout',[
    ['观测天数',`${rows.length} 天`],
    ['无消息天数',`${zero} 天`],
    ['活跃日占比',`${(100*(rows.length-zero)/Math.max(1,rows.length)).toFixed(1)}%`],
    ['单日峰值',peak?.date?`${fmt(peak.total)} 条（${axisDate(peak.date)}）`:'—'],
    ['末 7 日合计均值',lastMean==null?'不足 7 天':`${lastMean.toFixed(1)} 条`],
    ['最长空档',gapCount?`${gapCount} 天${overview.gap_start?`（${axisDate(overview.gap_start)}–${axisDate(overview.gap_end)}）`:''}`:'0 天'],
  ]);
  if (meanMode && rows.length < 7) {
    placeholder('chart-daily-line', '记录不足 7 个自然日，无法计算 7 日均值；切回「每日」查看原始条数。');
    return;
  }
  mount('chart-daily-line',{legend:{top:0,data:['我','对方']},grid:{left:12,right:18,top:45,bottom:24,containLabel:true},tooltip:{trigger:'axis',formatter:items=>{
    const index=items[0]?.dataIndex, row=rows[index]||{};
    const lines=[`${escapeHTML(row.date)}`];
    items.forEach(item=>lines.push(`${item.marker}${escapeHTML(item.seriesName)}：${item.value==null?'—':Math.abs(item.value).toFixed(meanMode?1:0)} 条`));
    lines.push(`合计：${fmt(row.total)} 条`, `纯文本：${fmt(row.text)} 条`);
    if(totalRoll[index]!=null) lines.push(`7 日合计均值：${totalRoll[index].toFixed(1)} 条`);
    return lines.join('<br>');
  }},xAxis:{...baseTimeAxis(rows.map(r=>r.date)),axisLabel:{color:COLORS.muted,formatter:axisDate,hideOverlap:true}},yAxis:{...yAxis('条'),min:-lim,max:lim,axisLabel:{color:COLORS.muted,formatter:v=>Math.abs(v)},axisLine:{show:false}},series:[meSeries,peerSeries]});
}
function renderBalance(data){
 const rows=data.daily, pct=(a,b)=>a+b>0?100*a/(a+b):null;
 const raw=rows.map(r=>num(r.me)===null||num(r.peer)===null?null:pct(+r.me,+r.peer));
 const mean=rows.map((r,i)=>{const a=rolling(rows,'me',i),b=rolling(rows,'peer',i);return a===null||b===null?null:pct(a,b);});
 if(!rows.length){placeholder('chart-balance','暂无日期记录。');return;}
 const points=raw.map((v,i)=>v===null?null:{value:[rows[i].date,v,(num(rows[i].me)||0)+(num(rows[i].peer)||0)],
   n:(num(rows[i].me)||0)+(num(rows[i].peer)||0),itemStyle:{color:v>=50?COLORS.me:COLORS.peer,opacity:.85}});
 const maxN=Math.max(1,...points.filter(Boolean).map(p=>p.n));
 const missing=[];let runStart=null;
 rows.forEach((r,i)=>{const n=(num(r.me)||0)+(num(r.peer)||0);if(n===0){if(runStart===null)runStart=r.date;}else if(runStart!==null){missing.push([{xAxis:runStart,itemStyle:{color:'rgba(82,120,107,.12)'}},{xAxis:rows[i-1].date}]);runStart=null;}});
 if(runStart!==null)missing.push([{xAxis:runStart,itemStyle:{color:'rgba(82,120,107,.12)'}},{xAxis:rows[rows.length-1].date}]);
 mount('chart-balance',{legend:{top:0,data:['每日比例','7 日加权比例']},tooltip:{trigger:'axis',formatter:items=>{const i=items[0]?.dataIndex,r=rows[i];if(!r)return '';const n=(num(r.me)||0)+(num(r.peer)||0),v=n?100*num(r.me)/n:null,m=mean[i];return `${escapeHTML(r.date)}<br>我 ${fmt(r.me)} · 对方 ${fmt(r.peer)} · 可归属 ${fmt(n)}${n?'':'（无可归属消息）'}<br>每日比例：${v==null?'—':v.toFixed(1)+'%'}<br>7 日加权比例：${m==null?'—':m.toFixed(1)+'%'}${n?`<br>点大小按 ${fmt(n)} 条缩放`:''}`;}},xAxis:baseTimeAxis(rows.map(r=>r.date)),yAxis:{...yAxis('我方占比'),min:0,max:100,axisLabel:{formatter:'{value}%',color:COLORS.muted}},series:[{name:'每日比例',type:'scatter',data:points,symbolSize:(value,params)=>{const n=params?.data?.n ?? (Array.isArray(value)?value[2]:null) ?? 1;return 4+8*Math.sqrt(n/maxN);},itemStyle:{opacity:.85},markArea:{silent:true,itemStyle:{color:'#edf1eb'},data:[...missing,[{yAxis:30},{yAxis:70}]]},markLine:{silent:true,symbol:'none',label:{show:true,formatter:'50%（对等）',position:'insideEndTop',color:COLORS.muted,fontSize:10},lineStyle:{color:'#a29d91',type:'dashed'},data:[{yAxis:50}]}},{name:'7 日加权比例',type:'line',data:mean,showSymbol:false,connectNulls:false,lineStyle:{color:COLORS.ink,width:1.7},itemStyle:{color:COLORS.ink}}]});
 const valid=rows.filter(r=>(num(r.me)||0)+(num(r.peer)||0)>0).length;
 caption('balance-note',`点大小 = 当日可归属条数（我+对方）；浅绿竖带 = 无可归属消息的自然日（系统消息不计入）；灰带 = 30%–70%（仅视觉参考）。共 ${valid} 天有效、${rows.length-valid} 天无可归属；7 日加权比例 = 7 日双方条数合计之比，从第 7 天开始，缺口不补；点色：≥50% 我方色，<50% 对方色。`);
}
function renderDaily(data){
 renderRiver(data);renderBalance(data);
 const rows=data.daily;
 if(!rows.length){placeholder('chart-daily-bar','暂无日期记录。');caption('daily-caption','');return;}
 const active=rows.filter(r=>r.total>0).length;
 const partialDays=rows.filter(r=>r.ma7_n<7).length;
 caption('daily-caption',`共 ${rows.length} 个自然日，${active} 天有消息（${(100*active/rows.length).toFixed(1)}%）；${partialDays?`前 ${partialDays} 天为不足 7 天的部分窗口`:'没有部分窗口'}；0 点表示当日无消息。`);
 mount('chart-daily-bar',{legend:{top:0},tooltip:{trigger:'axis',formatter:items=>{const r=rows[items[0]?.dataIndex];if(!r)return '';const lines=[escapeHTML(r.date),`当日消息：${fmt(r.total)} 条`,`我 ${fmt(r.me)} / 对方 ${fmt(r.peer)} / 纯文本 ${fmt(r.text)}`];if(r.total===0)lines.push('0 条（当日无消息）');if(num(r.ma7)!==null)lines.push(`7 日均值（${r.ma7_n}/7 天）：${r.ma7} 条/日`);return lines.join('<br>');}},xAxis:baseTimeAxis(rows.map(r=>r.date)),yAxis:{...yAxis('条/日'),min:0},series:[{name:'当日消息',type:'bar',data:rows.map(r=>r.total),itemStyle:{color:'#b7cbc2'},barMaxWidth:10},{name:'7 日均值',type:'line',data:rows.map(r=>r.ma7),showSymbol:false,lineStyle:{color:COLORS.me,width:2},markArea:{silent:true,itemStyle:{color:'rgba(82,120,107,.07)'},label:{show:true,position:'insideTop',formatter:'部分窗口（<7 天）',color:COLORS.muted,fontSize:10},data:[[{xAxis:rows[0].date},{xAxis:rows[Math.min(5,rows.length-1)].date}]]}},{name:'无消息日',type:'scatter',data:rows.map((r,i)=>r.total===0?[i,0]:null),symbolSize:4,itemStyle:{color:'#b7b3a8'},tooltip:{show:false}}]});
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
 if(!months.length){$('calendar-months').textContent='没有可用的日期记录。';caption('calendar-note','');return;}
 const groups=modes.calendar==='year'?[...new Set(months.map(m=>m.slice(0,4)))]:Array.from({length:Math.ceil(months.length/size)},(_,i)=>months.slice(i*size,i*size+size));
 calendarPage=Math.max(0,Math.min(calendarPage,groups.length-1));const group=groups[calendarPage];
 $('calendar-prev').disabled=calendarPage===0;$('calendar-next').disabled=calendarPage===groups.length-1;
 $('calendar-range').textContent=Array.isArray(group)?`${group[0]}${group.length>1?' — '+group.at(-1):''}`:group;
 const firstDay=data.daily[0].date,lastDay=data.daily[data.daily.length-1].date;
 caption('calendar-note',`色阶为固定阈值（非线性）；浅灰 = 范围内 0 条，空白 = 范围外无观测；当前 ${firstDay} 至 ${lastDay}，共 ${fmt(data.meta.days)} 天、${fmt(data.meta.messages)} 条；周一在左。`);
 if(modes.calendar==='year'){
 const rows=data.daily.filter(r=>r.date.startsWith(group)), dom=$('chart-calendar');dom.style.minWidth='760px';dom.style.height='210px';
 const pieces=[{lte:0,color:heatPalette[0],label:'0'},{min:1,max:10,color:heatPalette[1],label:'1–10'},{min:11,max:50,color:heatPalette[2],label:'11–50'},{min:51,max:150,color:heatPalette[3],label:'51–150'},{min:151,max:300,color:heatPalette[4],label:'151–300'},{min:301,color:heatPalette[5],label:'301+'}];
 const chart=mount('chart-calendar',{tooltip:{formatter:p=>{const item=p.data;return `${item.value[0]}：总 ${fmt(item.value[1])} 条（我 ${fmt(item.me)} / 对方 ${fmt(item.peer)} / 文本 ${fmt(item.text)}）`;}},visualMap:{show:false,type:'piecewise',pieces},calendar:{range:group,top:30,left:40,right:25,cellSize:['auto',20],dayLabel:{firstDay:1,nameMap:['日','一','二','三','四','五','六'],color:COLORS.muted},monthLabel:{color:COLORS.muted,nameMap:'cn'},yearLabel:{show:false},splitLine:{show:false},itemStyle:{color:'#fffefa',borderWidth:2,borderColor:'#fffefa'}},series:[{type:'heatmap',coordinateSystem:'calendar',data:rows.map(r=>({value:[r.date,r.total],me:r.me,peer:r.peer,text:r.text})),itemStyle:{borderRadius:2}}]});if(chart)chart.on('click',p=>chooseDay(p.value[0]));return;
 }
 const rowMap=new Map(data.daily.map(r=>[r.date,r]));
 const monthMap=new Map(data.monthly.map(r=>[r.month,r]));
 $('calendar-months').innerHTML=group.map(m=>{const first=utcDate(m+'-01'),offset=(first.getUTCDay()+6)%7,days=new Date(Date.UTC(first.getUTCFullYear(),first.getUTCMonth()+1,0)).getUTCDate();const stats=monthMap.get(m);const coverage=stats?(stats.partial?`覆盖 ${stats.calendar_days}/${stats.month_days} 天（部分月）`:`${stats.calendar_days} 天`)+` · ${fmt(stats.total)} 条 · ${stats.active_days}/${stats.calendar_days} 天有消息`:'覆盖信息不可用';let cells=['一','二','三','四','五','六','日'].map(d=>`<span class="weekday-label">${d}</span>`).join('')+'<span></span>'.repeat(offset);for(let d=1;d<=days;d++){const date=`${m}-${String(d).padStart(2,'0')}`,r=rowMap.get(date);if(!r){cells+='<span></span>';continue;}const level=heatLevel(r.total),label=`${date} · 总 ${fmt(r.total)} 条（我 ${fmt(r.me)} / 对方 ${fmt(r.peer)} / 文本 ${fmt(r.text)}）`;cells+=`<button type="button" class="day-cell${dateNotes.has(date)?' has-note':''}" data-date="${date}" data-level="${level}" style="--heat:${heatPalette[level]}" aria-pressed="${date===selectedDay}" aria-label="${escapeHTML(label)}" title="${escapeHTML(label)}">${d}</button>`;}return `<div><h3 class="month-title">${m.replace('-',' / ')}<small>${escapeHTML(coverage)}</small></h3><div class="month-days">${cells}</div></div>`;}).join('');
}

function renderMonthlyChart(data){
 const rows=data.monthly, mode=modes.month;
 const configs=mode==='total'?[{name:'消息总数（条）',key:'total',color:'#668e80'}]
   :mode==='active'?[{name:'活跃日占比（%）',key:null,color:'#668e80'}]
   :[{name:'活跃日日均（条/活跃日）',key:'avg_active',color:'#668e80'},{name:'自然日日均（条/自然日）',key:'avg_day',color:'#c4cfc4'}];
 if(!rows.length){caption('monthly-caption','');caption('monthly-note','');return;}
 const value=mode==='total'?r=>r.total:mode==='active'?r=>r.calendar_days?100*r.active_days/r.calendar_days:null:r=>r.avg_active;
 const best=rows.map(r=>({r,v:value(r)})).filter(x=>num(x.v)!==null).sort((a,b)=>b.v-a.v)[0];
 if(best){
   const coverage=`${best.r.active_days}/${best.r.calendar_days} 天有消息${best.r.partial?'（部分月）':''}`;
   caption('monthly-caption', mode==='total'
     ? `${best.r.month} 消息最多（${fmt(best.v)} 条）；该月 ${coverage}；柱长从 0 起算。`
     : mode==='active' ? `${best.r.month} 活跃日占比最高（${best.v.toFixed(1)}%）；该月 ${fmt(best.r.total)} 条、${coverage}。`
     : `${best.r.month} 活跃日日均最高（${best.v} 条）；该月总量 ${fmt(best.r.total)} 条、${coverage}；两条柱分母不同：活跃日 / 自然日。`);
 }
 const reference=mode==='avg'?data.meta.messages/data.meta.days:mode==='active'?100*rows.reduce((a,r)=>a+r.active_days,0)/Math.max(1,rows.reduce((a,r)=>a+r.calendar_days,0)):null;
 mount('chart-monthly-avg',{legend:{top:0},tooltip:{trigger:'axis',formatter:items=>{const r=rows[items[0].dataIndex];return `${escapeHTML(r.month)}<br>总量：${fmt(r.total)} 条<br>活跃日：${r.active_days}/${r.calendar_days}<br>覆盖：${r.calendar_days}/${r.month_days} 天${r.partial?'（部分月）':''}<br>活跃日日均：${r.avg_active}<br>自然日日均：${r.avg_day}`;}},xAxis:{type:'category',data:rows.map(r=>r.month),axisLabel:{color:COLORS.muted,hideOverlap:true,formatter:(v,index)=>`${v.replace('-','/')}${rows[index]?.partial?'*':''}`},axisTick:{show:false}},yAxis:{...yAxis(mode==='active'?'%':mode==='total'?'条':'条/天'),min:0,...(mode==='active'?{max:100,axisLabel:{formatter:'{value}%'}}:{})},series:configs.map(({name,key,color},index)=>({name,type:'bar',itemStyle:{color},data:rows.map(r=>({value:key?r[key]:r.calendar_days?100*r.active_days/r.calendar_days:null,itemStyle:{color,borderRadius:[4,4,0,0],...(r.partial?{decal:decalHatch}:{})}})),barMaxWidth:36,...(index===0&&reference!==null?{markLine:{silent:true,symbol:'none',lineStyle:{color:COLORS.muted,type:'dashed'},label:{position:'insideMiddleTop',formatter:mode==='avg'?`全期自然日日均 ${reference.toFixed(2)} 条`:`全期活跃日占比 ${reference.toFixed(1)}%`,color:COLORS.muted,fontSize:10,backgroundColor:'rgba(255,254,250,.88)',padding:[2,4],borderRadius:2},data:[{yAxis:reference}]}}:{})}))});
 const partial=rows.filter(r=>r.partial).map(r=>`${r.month}（覆盖 ${r.calendar_days}/${r.month_days} 天）`).join('、');
 const method=mode==='avg'?'活跃日日均 = 月总量 ÷ 有消息天数；自然日日均 = 月总量 ÷ 覆盖自然日数；两条柱共用“条/天”轴，但分母不同。'
   :mode==='active'?'活跃日占比 = 有消息天数 ÷ 覆盖自然日数。':'消息总数 = 当月全部消息条数。';
 caption('monthly-note', `${method}${partial?`* 部分月：${partial}，柱体加斜纹理；总量与日均不可与整月直接比较。`:'没有部分月。'} 比例与日均均按所选日期范围计算。`);
}
function renderMonthly(data){
 renderMonthlyChart(data);
 table('monthly-table',['月份','消息总数','我','对方','活跃天数','活跃日日均','单日峰值','前五占比'],data.monthly.map(r=>[r.month,fmt(r.total),fmt(r.me),fmt(r.peer),`${r.active_days}/${r.calendar_days}`,r.avg_active,`${fmt(r.peak_total)}（${r.peak_date?.slice(5)||'—'}）`,`${(100*r.top5_share).toFixed(1)}%`]));
}

function renderPeaks(data){
 const top=[...data.daily].filter(r=>r.total>0).sort((a,b)=>b.total-a.total).slice(0,5);
 const rankMap=new Map(top.map((r,index)=>[r.date,index+1])),total=num(data.meta.messages)||0;
 $('peak-timeline').innerHTML=[...top].sort((a,b)=>a.date.localeCompare(b.date)).map(r=>`<div class="peak-item"><time>${escapeHTML(r.date)}</time><strong>${fmt(r.total)}</strong><small>第 ${rankMap.get(r.date)} 名 · 我 ${fmt(r.me)} / 对方 ${fmt(r.peer)} · 占全部 ${total?(100*r.total/total).toFixed(1):'0.0'}%</small></div>`).join('')||'<p class="caption">没有活跃日期。</p>';
 table('peak-table',['日期','消息总数','我','对方','纯文本'],top.map(r=>[r.date,fmt(r.total),fmt(r.me),fmt(r.peer),fmt(r.text)]));
 $('peak-notes').innerHTML='<h3>月度集中度</h3>'+data.monthly.map(r=>`<p class="caption">${escapeHTML(r.month)}：前 5 天占 ${(100*r.top5_share).toFixed(1)}%，活跃日日均 ${r.avg_active} 条，自然日日均 ${r.avg_day} 条。</p>`).join('');
}

function renderKM(data){
 const people=data.response?.by_person||[], survival=modes.km==='survival';
 if(!people.some(r=>r.km?.length)){placeholder('chart-km','暂无有效的回复等待记录。');return;}
 const series=people.map((r,i)=>{const pts=(r.km||[]).filter(p=>num(p[0])!==null&&+p[0]>=0&&num(p[1])!==null).map(p=>[+p[0]+1,survival?+p[1]:1-p[1]]);if(pts.length&&pts[0][0]>1)pts.unshift([1,survival?1:0]);const isMe=r.name==='我'||r.name==='我方',color=r.name==='我'||r.name==='我方'?COLORS.me:r.name==='对方'?COLORS.peer:i===0?COLORS.me:COLORS.peer;return {name:r.name,type:'line',step:'end',showSymbol:false,data:pts,itemStyle:{color},lineStyle:{color,width:2,type:isMe?'solid':'dashed'}};});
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
    yAxis: { ...yAxis('随机次数'), min: 0 },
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
 const series=[['我','me_pct',COLORS.me],['对方','peer_pct',COLORS.peer]].map(([name,key,color])=>({name,type:polar?'bar':'line',...(polar?{coordinateSystem:'polar',roundCap:true,barGap:'10%'}:{showSymbol:false,lineStyle:{color,width:2,type:name==='我'?'solid':'dashed'}}),data:rows.map(r=>r[key]),itemStyle:{color,opacity:.9,...(polar&&name==='对方'?{decal:decalHatch}:{})}}));
 const peak=data.circadian.peak||{},totals=data.circadian.totals||{};
 caption('hourly-caption', [['我','me'],['对方','peer']].map(([who,key])=>{const total=num(totals[who])||0,h=peak[who];if(!total)return `${who}无消息，占比不适用`;if(h==null)return `${who} ${fmt(total)} 条参与归一化`;const row=rows[h],pct=num(row[`${key}_pct`]);return `${who} ${fmt(total)} 条参与归一化，最活跃在 ${String(h).padStart(2,'0')}:00（${pct==null?'—':`${pct}%`}，${fmt(row[key])} 条）`;}).join('；')+'；0 点表示该小时无消息，不是缺失。');
 const max=Math.max(1,...rows.flatMap(r=>[r.me_pct,r.peer_pct]));
 const option=polar?{polar:{radius:['27%','72%'],center:['50%','53%']},angleAxis:{type:'category',data:labels,startAngle:90,clockwise:true,axisLabel:{interval:2,color:COLORS.muted,formatter:v=>v+':00'},axisLine:{lineStyle:{color:COLORS.line}},axisTick:{show:false},splitLine:{show:false}},radiusAxis:{min:0,max:Math.ceil(max/2)*2,axisLabel:{fontSize:9,color:COLORS.muted,formatter:'{value}%'},axisLine:{show:false},axisTick:{show:false},splitLine:{lineStyle:{color:COLORS.line,type:'dashed'}}}}:{xAxis:{type:'category',data:labels,axisLabel:{interval:2,color:COLORS.muted},axisTick:{show:false}},yAxis:{...yAxis('%'),min:0}};
 mount('chart-hourly',{...option,legend:{top:0},tooltip:{trigger:polar?'item':'axis',formatter:params=>{const index=Array.isArray(params)?params[0]?.dataIndex:params.dataIndex,row=rows[index];if(!row)return '';return `${String(row.hour).padStart(2,'0')}:00<br>我：${fmt(row.me)} 条（${row.me_pct}%）<br>对方：${fmt(row.peer)} 条（${row.peer_pct}%）<br>合计：${fmt(row.me+row.peer)} 条`;}},series});
}
function renderSyncNull(data) {
  const sync = data.circadian?.sync;
  if (!sync || !Array.isArray(sync.null) || !sync.null.length) {
    placeholder('chart-sync-null', '双方都有消息的日子太少，无法构造随机配对。');
    return;
  }
  const values = sync.null.slice().sort((a, b) => a - b);
  const low = values[0], high = values[values.length - 1];
  const bins = 18, width = (high - low) / bins || 0.001;
  const counts = new Array(bins).fill(0);
  values.forEach((value) => {
    counts[Math.min(bins - 1, Math.max(0, Math.floor((value - low) / width)))] += 1;
  });
  const labels = counts.map((_, index) => (low + width * (index + 0.5)).toFixed(2));
  const marker = Math.min(bins - 1, Math.max(0, Math.floor((sync.value - low) / width)));
  mount('chart-sync-null', {
    grid: { left: 8, right: 16, top: 28, bottom: 26, containLabel: true },
    tooltip: { trigger: 'item', formatter: (point) => `相似度 ${point.name} 附近：${point.value} 次` },
    xAxis: { type: 'category', data: labels, axisTick: { show: false },
      axisLabel: { color: COLORS.muted, interval: 3, fontSize: 10 } },
    yAxis: { ...yAxis('次数'), min: 0 },
    series: [{
      type: 'bar', data: counts, barWidth: '84%', itemStyle: { color: '#b7cbc2' },
      markLine: {
        symbol: 'none', lineStyle: { color: COLORS.peer, width: 2 },
        label: { formatter: `观测 ${sync.value.toFixed(3)}`, color: COLORS.peer, fontSize: 10, position: 'insideEndTop' },
        data: [{ xAxis: marker }],
      },
    }],
  });
}

function renderCircadian(data){
 renderHourly(data);
 renderSyncNull(data);
  const dowNames = ['周一', '周二', '周三', '周四', '周五', '周六', '周日'];
  const heat = data.circadian.heat || [];
  const values = heat.filter((row) => row.days > 0 && num(row.avg) !== null)
    .map((row) => ({value: [row.hour, row.dow, row.avg], n: row.n, days: row.days, active_days: row.active_days}));
  if (!values.length) {
    placeholder('chart-weekday', '所选范围内没有可用的星期 × 小时数据。');
    caption('weekday-caption', '');
  } else {
    const top = Math.max(...values.map((row) => Number(row.value[2])), 0.01);
    const busiest = values.slice().sort((a, b) => Number(b.value[2]) - Number(a.value[2]))[0];
    caption('weekday-caption', `${dowNames[busiest.value[1]]} ${String(busiest.value[0]).padStart(2, '0')} 时：平均 ${Number(busiest.value[2]).toFixed(2)} 条/天（该格合计 ${fmt(busiest.n)} 条；分母 ${busiest.days} 个${dowNames[busiest.value[1]]}）；颜色是顺序色阶，越深越忙。`);
    mount('chart-weekday', {
      tooltip: { formatter: (params) => {
        const item = params.data;
        return `${dowNames[item.value[1]]} ${String(item.value[0]).padStart(2, '0')} 时：平均 ${Number(item.value[2]).toFixed(2)} 条/天<br>该格合计 ${fmt(item.n)} 条；分母 ${item.days} 个${dowNames[item.value[1]]}（其中 ${item.active_days} 天有消息）`;
      } },
      grid: { left: 46, right: 62, top: 14, bottom: 34, containLabel: true },
      xAxis: { type: 'category', data: [...Array(24).keys()],
        axisLabel: { color: COLORS.muted, interval: 5, fontSize: 10 }, axisTick: { show: false }, splitArea: { show: false } },
      yAxis: { type: 'category', inverse:true, data: dowNames,
        axisLabel: { color: COLORS.muted, fontSize: 11 }, axisTick: { show: false }, splitArea: { show: false } },
      visualMap: { min: 0, max: top, calculable: false,
        orient: 'vertical', right: 2, top: 'center', itemWidth: 10, itemHeight: 90,
        textStyle: { color: COLORS.muted, fontSize: 10 },
        formatter: (value) => Number(value).toFixed(2),
        inRange: { color: ['#f4efe6', '#dbe7df', '#b3cec0', '#7fa596', '#4f7568'] } },
      series: [{ type: 'heatmap', data: values, itemStyle: { borderColor: '#fffefa', borderWidth: 1.5 } }],
    });
  }
  const denominators = dowNames.map((name, dow) => {
    const row = heat.find((item) => item.dow === dow);
    return `${name} ${row ? row.days : 0}/${row ? row.active_days : 0}`;
  }).join('、');
  caption('weekday-note', `分母（自然日/其中有消息）：${denominators}。空白 = 所选范围内没有该星期几；0 条/天 = 有该星期几但该小时无消息。`);
  bullets('circadian-conclusions', data.conclusions.circadian);
}

function renderLanguage(data){
 const block=data.language;
 if(!block.available){placeholder('chart-language',block.reason||'当前没有足够的语言分析数据。');caption('language-caption','');$('language-table').innerHTML='';bullets('language-conclusions',data.conclusions.language);return;}
 const days=block.blocks.map(r=>`第 ${r.day} 天`),titles=['功能词风格','字面相似度','语义相似度与错配基线'];
 const shapes={style:'circle',lexical:'triangle',semantic:'diamond',baseline:'rect'};
 const last=block.blocks[block.blocks.length-1];
 caption('language-caption',last&&num(last.semantic)!==null
   ? `最近一段（第 ${last.day} 天）语义相似度 ${Number(last.semantic).toFixed(2)}${num(last.baseline)!==null?`，错配基线 ${Number(last.baseline).toFixed(2)}`:''}；线型与点形状同时区分系列，不只靠颜色。`
   : '');
 const series=[['功能词风格','style',COLORS.me,0],['字面相似度','lexical','#a28d6b',1],['语义相似度','semantic',COLORS.peer,2],['语义错配基线','baseline','#96988e',2]].map(([name,key,color,index])=>({name,type:'line',xAxisIndex:index,yAxisIndex:index,data:block.blocks.map(r=>r[key]),showSymbol:true,symbolSize:5,symbol:shapes[key],connectNulls:false,lineStyle:{color,width:1.8,type:key==='baseline'?'dashed':'solid'},itemStyle:{color}}));
 mount('chart-language',{tooltip:{trigger:'axis'},legend:{top:0,textStyle:{fontSize:10}},title:titles.map((text,i)=>({text,left:10,top:`${8+i*30}%`,textStyle:{fontSize:12,fontWeight:500,color:COLORS.ink}})),grid:[{top:'13%',height:'23%',left:35,right:16},{top:'43%',height:'23%',left:35,right:16},{top:'73%',height:'20%',left:35,right:16}],xAxis:titles.map((_,i)=>({type:'category',gridIndex:i,data:days,axisLabel:{show:i===2,color:COLORS.muted,hideOverlap:true},axisTick:{show:false}})),yAxis:titles.map((_,i)=>({type:'value',gridIndex:i,min:0,max:1,splitNumber:2,axisLabel:{color:COLORS.muted},splitLine:{lineStyle:{color:COLORS.line}}})),series});
 table('language-table',['指标','前半段中位数','后半段中位数','每周变化'],block.medians.map(r=>[r.metric,r.first,r.second,r.slope]));bullets('language-conclusions',data.conclusions.language);
}
function renderLandscape(data){
 const rows=data.daily,points=[],skipped=[],w=14;let candidates=0;
 for(let i=w-1;i<rows.length;i+=7){candidates++;const win=rows.slice(i-w+1,i+1),active=win.filter(r=>r.total>0),gaps=active.slice(1).map((r,j)=>(utcDate(r.date)-utcDate(active[j].date))/86400000);const total=win.reduce((a,b)=>a+Number(b.total),0),broken=win.some((r,j)=>j>0&&utcDate(r.date)-utcDate(win[j-1].date)!==86400000);if(gaps.length<3||broken){skipped.push({start:win[0].date,end:win[win.length-1].date,total,active:active.length,reason:gaps.length<3?'活跃日少于 4（间隔 <3）':'日期不连续'});continue;}const n=gaps.length,mu=gaps.reduce((a,b)=>a+b,0)/n,r=Math.sqrt(gaps.reduce((a,b)=>a+(b-mu)**2,0)/n)/mu;const B=(Math.sqrt(n+1)*r-Math.sqrt(n-1))/((Math.sqrt(n+1)-2)*r+Math.sqrt(n-1));points.push([total/w,B,win[0].date,win[win.length-1].date,i,total,active.length,n]);}
 const reasonA=skipped.filter(s=>s.reason.startsWith('活跃日')).length,reasonB=skipped.length-reasonA;
 $('landscape-note').textContent=`14 个连续自然日窗口，每 7 天取样；候选 ${candidates}，有效 ${points.length}，跳过 ${skipped.length}（活跃日少于 4：${reasonA}；日期不连续：${reasonB}）。相邻窗口重叠 7 天，点之间不独立；连线只表示时间顺序，不是趋势拟合；颜色浅→深 = 窗口时间从早到晚。活跃日间隔突发性与逐消息突发性不同；不作关系分类。`;
 const skipEl=$('landscape-skipped');
 if(skipEl){skipEl.hidden=!skipped.length;if(skipped.length)table('landscape-skipped',['窗口起','窗口止','14 日总量','活跃日数','跳过原因'],skipped.map(s=>[s.start,s.end,fmt(s.total),s.active,s.reason]));else skipEl.innerHTML='';}
 if(!points.length){placeholder('chart-landscape','没有足够的活跃日期估计有限样本突发性。');return;}
 const colors=points.map((_,i)=>heatPalette[Math.round(i/Math.max(1,points.length-1)*(heatPalette.length-1))]);
 const segments=[];for(let i=1;i<points.length;i++)if(points[i][4]-points[i-1][4]===7)segments.push({type:'line',silent:true,symbol:'none',data:[points[i-1],points[i]],lineStyle:{color:'#a6b6a8',width:1.5},tooltip:{show:false}});
 mount('chart-landscape',{grid:{left:10,right:25,top:24,bottom:38,containLabel:true},tooltip:{trigger:'item',formatter:p=>`${p.value[2]} — ${p.value[3]}<br>14 日总量 ${fmt(p.value[5])} 条<br>日均 ${p.value[0].toFixed(1)} 条<br>活跃日 ${p.value[6]} 天，间隔 ${p.value[7]} 个<br>活跃日突发性 ${p.value[1].toFixed(3)}`},xAxis:{...yAxis(''),name:'日均消息数',nameLocation:'middle',nameGap:26,min:0},yAxis:{...yAxis('活跃日 Bₙ'),min:-1,max:1},series:[...segments,{type:'scatter',data:points.map((p,i)=>({value:p,itemStyle:{color:colors[i]},label:{show:i===0||i===points.length-1,formatter:i===0?'最早有效窗口':'最近有效窗口',position:i===0?'top':'left',align:i===0?'center':'right',distance:8,color:COLORS.muted,fontSize:10}})),symbolSize:10,markLine:{silent:true,symbol:'none',lineStyle:{color:'#a29d91',type:'dashed'},label:{position:'insideEndTop',formatter:'B=0：与随机间隔水平相当',color:COLORS.muted,fontSize:10},data:[{yAxis:0}]}}]});
}

function wordDenominators(words){
 // Only use explicit, sender-specific effective token totals if provided by API.
 const a=num(words?.tokens_me),b=num(words?.tokens_peer);return a>0&&b>0?[a,b]:null;
}
function renderWordChart(data){
 const words=data.words,top=(words?.top||[]).slice(0,20).reverse(),den=wordDenominators(words),rate=modes.word==='rate'&&den;
 document.querySelector('[data-word="rate"]').disabled=!den;
 $('word-rate-note').textContent=den?'每千词频率按双方各自的有效词总数归一化；词汇按合计原始次数选取。':'当前接口未提供双方各自有效词总数，仅展示原始次数；不以消息数冒充有效词分母。';
 if(!top.length){placeholder('chart-words','没有可用正文，无法统计词频。');caption('words-caption','');return;}
 const lead=words.top[0];
 caption('words-caption', lead ? `「${lead.word}」出现 ${fmt(lead.count)} 次（我 ${fmt(lead.me)} / 对方 ${fmt(lead.peer)}），是记录里最常见的词；柱长从中间零线向两侧生长。` : '');
 const a=top.map(r=>rate?1000*r.me/den[0]:Number(r.me)),b=top.map(r=>rate?1000*r.peer/den[1]:Number(r.peer)),lim=Math.max(1,...a,...b);
 mount('chart-words',{legend:{top:0},grid:{left:26,right:26,top:42,bottom:28,containLabel:true},tooltip:{trigger:'axis',formatter:items=>`${escapeHTML(items[0]?.axisValue)}<br>${items.map(i=>`${i.marker}${i.seriesName}：${Math.abs(i.value).toFixed(rate?2:0)}`).join('<br>')}`},xAxis:{type:'value',min:-lim,max:lim,axisLabel:{color:COLORS.muted,formatter:v=>Math.abs(v)},splitLine:{lineStyle:{color:COLORS.line}}},yAxis:{type:'category',data:top.map(r=>r.word),axisLabel:{color:COLORS.ink,width:80,overflow:'truncate'},axisTick:{show:false},axisLine:{show:false}},series:[{name:'我',type:'bar',stack:'mirror',data:a.map(v=>-v),barMaxWidth:15,itemStyle:{color:COLORS.me,borderRadius:[4,0,0,4]}},{name:'对方',type:'bar',stack:'mirror',data:b,barMaxWidth:15,itemStyle:{color:COLORS.peer,borderRadius:[0,4,4,0]}}]});
}
function renderWordOdds(data) {
  const rows = data.words?.log_odds || [];
  const el = $('word-odds-table');
  if (!el) return;
  if (!rows.length) {
    el.innerHTML = '<tbody><tr><td class="caption" style="text-align:left">重复出现的词太少，无法比较双方的用词倾向。</td></tr></tbody>';
    return;
  }
  table('word-odds-table', ['词', '我', '对方', 'z', 'q（校正）'],
    rows.slice(0, 8).map((row) => [row.word, fmt(row.me), fmt(row.peer), Number(row.z).toFixed(2), Number(row.q).toFixed(4)]));
}

function renderWords(data,clouds){
 const words=data.words;renderWordChart(data);renderWordOdds(data);
 if(!words?.top?.length){['word-table','emoji-note','clouds','month-word-table'].forEach(id=>$(id).innerHTML='');bullets('word-conclusions',data.conclusions.words);return;}
 table('word-table',['词','次数','出现消息数','我 / 对方'],words.top.map(r=>[r.word,fmt(r.count),fmt(r.messages),`${r.me} / ${r.peer}`]));
 $('emoji-note').textContent=words.emoji?.length?`方括号表情共 ${words.emoji_total} 个，最常见：${words.emoji.slice(0,6).map(r=>`${r.name} ${r.count}`).join('、')}。`:'没有方括号表情记录。';
 bullets('word-conclusions',data.conclusions.words);
 const target = $('clouds');
 target.replaceChildren();
 const url = clouds?.['全部'];
 if (url) {
   const card = document.createElement('div');
   card.className = 'cloud';
   const heading = document.createElement('h3');
   heading.textContent = '总体词云';
   const image = document.createElement('img');
   image.alt = '总体词云';
   image.loading = 'lazy';
   image.addEventListener('error', () => {
     const message = document.createElement('p');
     message.className = 'caption cloud-message';
     message.textContent = '词云暂时无法加载，仍可查看上方词频。';
     image.replaceWith(message);
   });
   image.src = url;
   card.append(heading, image);
   target.append(card);
 }
 table('month-word-table',['月份','文本条数','有效词次','高频词'],(words.months||[]).map(m=>{const r=words.per_month[m];return [m,fmt(r.messages),fmt(r.tokens),r.top.slice(0,6).map(i=>`${i.word}(${i.count})`).join('、')];}));
}

function renderGaps(data) {
  const rhythm = data.rhythm || {};
  const rows = rhythm.hist || [];
  if (!rows.length || !rhythm.gaps) {
    placeholder('chart-gaps', '消息太少，无法估计间隔分布。');
    $('gap-caption').textContent = '';
    readout('gap-readout', []);
    return;
  }
  const gaps = Number(rhythm.gaps) || 0;
  const medianIndex = Number.isInteger(rhythm.median_bucket) ? rhythm.median_bucket : -1;
  let running = 0;
  const cumulative = rows.map((row, index) => {
    running += row.n;
    return [gaps ? Math.round(1000 * running / gaps) / 10 : 0, index];
  });
  mount('chart-gaps', {
    grid: { left: 62, right: 26, top: 26, bottom: 22, containLabel: false },
    tooltip: { trigger: 'item', formatter: (point) => {
      const row = rows[point.dataIndex] || {};
      return `${escapeHTML(point.name)}：${fmt(row.n)} 个间隔（${row.share}%）`
        + `<br>累计到本区间：${cumulative[point.dataIndex][0]}%`;
    }},
    xAxis: [
      { type: 'value', min: 0, splitLine: { lineStyle: { color: COLORS.line } }, axisLabel: { color: COLORS.muted } },
      { type: 'value', min: 0, max: 100, position: 'top',
        axisLine: { show: false }, axisTick: { show: false },
        splitLine: { show: false }, axisLabel: { color: COLORS.muted, fontSize: 10, formatter: '{value}%' } },
    ],
    yAxis: { type: 'category', inverse: true, data: rows.map((row) => row.label),
      axisTick: { show: false }, axisLine: { show: false },
      axisLabel: { color: COLORS.muted, fontSize: 10 } },
    series: [
      { type: 'bar', barMaxWidth: 13,
        data: rows.map((row, index) => ({
          value: row.n,
          itemStyle: { color: index === medianIndex ? COLORS.peer : '#b7cbc2', borderRadius: [0, 4, 4, 0] },
        })) },
      { name: '累计占比', type: 'line', xAxisIndex: 1, yAxisIndex: 0, step: 'end',
        showSymbol: false, silent: true, tooltip: { show: false }, data: cumulative,
        lineStyle: { color: COLORS.muted, width: 1.2, type: 'dashed' },
        itemStyle: { color: COLORS.muted }, z: 4 },
    ],
  });
  $('gap-caption').textContent =
    `中位间隔 ${duration(rhythm.median_sec)}；深色柱是它所在的区间。`
    + ` 共 ${fmt(gaps)} 个间隔；≤1 分 ${rhythm.within_1}%、≤5 分 ${rhythm.within_5}%、≤30 分 ${rhythm.within_30}%、≤60 分 ${rhythm.within_60}%。`
    + ' 上轴是累计占比（灰色阶梯线），下轴是条数；累计按各区间上界累加（边界秒数计入下一区间），读数使用精确的 ≤ 口径；区间宽度不等，柱长是条数而非密度。';
  readout('gap-readout', [
    ['间隔数', fmt(gaps)],
    ['P25', duration(rhythm.p25)],
    ['中位', duration(rhythm.median_sec)],
    ['P75', duration(rhythm.p75)],
    ['P90', duration(rhythm.p90)],
    ['最长间隔', duration(Number(rhythm.longest_min) * 60)],
  ]);
}

function renderReplyBars(data) {
  const people = data.response?.by_person || [];
  if (!people.length) {
    placeholder('chart-reply-bars', '暂无接话记录。');
    $('reply-caption').textContent = '';
    readout('reply-readout', []);
    if ($('reply-ci-note')) $('reply-ci-note').textContent = '';
    return;
  }
  const thresholds = [['1 分钟内', 'within_1'], ['5 分钟内', 'within_5'], ['30 分钟内', 'within_30']];
  const colorOf = (person, index) => person.name === '对方' ? COLORS.peer
    : person.name === '我' || person.name === '我方' ? COLORS.me : (index === 0 ? COLORS.me : COLORS.peer);
  const valueOf = (person, key) => Number(person.opportunities) > 0 && num(person[key]) !== null ? num(person[key]) : null;
  const bars = people.map((person, index) => ({
    name: person.name, type: 'bar', barMaxWidth: 20,
    data: thresholds.map(([, key]) => valueOf(person, key)),
    itemStyle: {
      color: colorOf(person, index), borderRadius: [0, 4, 4, 0],
      ...(person.name === '对方' ? { decal: { symbol: 'rect', dashArrayX: [1, 0], dashArrayY: [2, 4], rotation: -Math.PI / 4, color: 'rgba(255,255,255,.45)' } } : {}),
    },
    label: { show: true, position: 'right', distance: 14, offset: [0, -13], color: COLORS.muted, fontSize: 11, formatter: '{a} {c}%',
      backgroundColor: 'rgba(255,254,250,.9)', padding: [1, 3], borderRadius: 3 },
  }));
  const whiskers = people.map((person) => ({
    name: `${person.name} 95% 区间`, type: 'custom', silent: true, z: 5,
    encode: { x: [0, 1], y: 2 },
    data: thresholds.map(([, key], index) => {
      const ci = person[`${key}_ci`];
      return Array.isArray(ci) && ci.length === 2 && Number(person.opportunities) > 0 ? [ci[0], ci[1], index] : null;
    }).filter(Boolean),
    renderItem: (params, api) => {
      const left = api.coord([api.value(0), api.value(2)]);
      const right = api.coord([api.value(1), api.value(2)]);
      const cap = 5, style = { stroke: COLORS.ink, lineWidth: 1.4, opacity: 0.55 };
      return { type: 'group', children: [
        { type: 'line', shape: { x1: left[0], y1: left[1], x2: right[0], y2: right[1] }, style },
        { type: 'line', shape: { x1: left[0], y1: left[1] - cap, x2: left[0], y2: left[1] + cap }, style },
        { type: 'line', shape: { x1: right[0], y1: right[1] - cap, x2: right[0], y2: right[1] + cap }, style },
      ] };
    },
  }));
  mount('chart-reply-bars', {
    legend: { top: 0, data: people.map((person) => person.name) },
    grid: { left: 12, right: 48, top: 36, bottom: 22, containLabel: true },
    tooltip: { trigger: 'axis', formatter: (items) => items.filter((item) => people.some((person) => person.name === item.seriesName)).map((item) => {
      const person = people.find((entry) => entry.name === item.seriesName);
      const key = thresholds[item.dataIndex]?.[1];
      if (!person || !key) return '';
      if (!person.opportunities) return `${item.marker}${escapeHTML(person.name)}：无接话机会`;
      const ci = person[`${key}_ci`];
      const interval = Array.isArray(ci) ? ` · Wilson 95% [${ci[0]}, ${ci[1]}]%` : '';
      return `${item.marker}${escapeHTML(person.name)}：${item.value}%（${person[`${key}_n`]}/${person.opportunities}）${interval}`;
    }).filter(Boolean).join('<br>') },
    xAxis: { type: 'value', min: 0, max: 100,
      axisLabel: { color: COLORS.muted, formatter: '{value}%' },
      splitLine: { lineStyle: { color: COLORS.line } } },
    yAxis: { type: 'category', inverse: true, data: thresholds.map(([label]) => label),
      axisTick: { show: false }, axisLine: { show: false },
      axisLabel: { color: COLORS.muted } },
    series: [...bars, ...whiskers],
  });
  $('reply-caption').textContent = people.map((person) => {
    if (!person.opportunities) return `${person.name}：观察期内没有接话机会`;
    return person.median_min == null
      ? `${person.name}：观察期内没有降到一半`
      : `${person.name}中位等待 ${person.median_min} 分钟`;
  }).join(' · ');
  if ($('reply-ci-note')) {
    $('reply-ci-note').textContent = people.some((person) => Array.isArray(person.within_5_ci))
      ? '区间为 Wilson 95%，把每次接话机会视为独立观测；同一段对话内的多次机会可能相关，区间会偏窄。删失：12 小时内没有下一条。'
      : '';
  }
  readout('reply-readout', [
    ...people.flatMap((person) => [
      [`${person.name} 接话机会`, person.opportunities ? `${fmt(person.opportunities)} 次` : '0 次'],
      [`${person.name} 12 小时删失`, `${fmt(person.censored || 0)} 次`],
      [`${person.name} 中位等待`, !person.opportunities ? '—' : (person.median_min == null ? '未降到一半' : `${person.median_min} 分钟`)],
    ]),
    ['敏感性：5 分钟内（连发最后一条起算）', people.map((person) => person.opportunities ? `${person.name} ${person.alt_within_5}%` : `${person.name} —`).join(' · ')],
  ]);
}

function renderStory(data) {
  const meta = data.meta;
  const story = Array.isArray(data.story) ? data.story : [];
  const firstDay = meta.first.slice(0, 10);
  const lastDay = meta.last.slice(0, 10);
  const span = firstDay === lastDay ? `${firstDay}（单日）` : `${firstDay} 至 ${lastDay}`;
  $('story-scope').textContent = `${meta.contact} · ${span} · 共 ${fmt(meta.messages)} 条消息`;
  $('story-findings').innerHTML = story.length
    ? story.map((item) => `<article class="takeaway"><p class="caption">${escapeHTML(item.kicker)}</p>` +
        `<div class="story-value">${escapeHTML(item.value)}</div>` +
        `<h3>${escapeHTML(item.title)}</h3>` +
        `<p class="story-hint">${escapeHTML(item.hint)}</p>` +
        `<details><summary>查看依据</summary><p>${escapeHTML(item.basis)}</p></details></article>`).join('')
    : '<p class="caption">这段记录还不足以形成稳定的数字结论。</p>';
  bullets('story-conclusions', data.conclusions.story);
  renderGaps(data);
  renderReplyBars(data);
}

function renderNotation(data) {
  const rows = data.notation || [];
  const el = $('notation-table');
  if (!el || !rows.length) return;
  el.innerHTML = '<thead><tr><th>符号</th><th>含义</th></tr></thead><tbody>' +
    rows.map((row) => `<tr><td><span class="tex-inline" data-tex="${escapeHTML(row.symbol)}" data-display="0"></span></td>` +
      `<td>${escapeHTML(row.meaning)}</td></tr>`).join('') + '</tbody>';
  renderMath(el);
}

function renderAll(data, clouds) {
  currentData=data; calendarPage=0; selectedDay=null; dateNotes.clear();
  $('calendar-detail').textContent='选择日期查看消息明细。';$('note-form').hidden=true;
  Object.assign(modes,{river:'raw',calendar:'month',month:'avg',km:'cdf',session:'init',hour:'polar',word:'raw'});
  Object.entries(modes).forEach(([key,value])=>document.querySelectorAll(`[data-${key}]`).forEach(b=>b.setAttribute('aria-pressed',String(b.dataset[key]===value))));
  deferred.clear();
  $('empty').hidden = true;
  $('result').hidden = false;
  $('chapter-nav').hidden = false;
  $('report-details').open = false;
  charts.splice(0).forEach((chart) => chart.dispose());
  const failures=[];const safe = (label, fn) => {
    try { fn(); } catch (error) { console.error(label, error);failures.push(label); }
  };
  safe('story', () => renderStory(data));
  safe('overview', () => renderOverview(data));
  safe('hypotheses', () => renderHypotheses(data));
  safe('notation', () => renderNotation(data));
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
  safe('words', () => renderWords(data, clouds));
  safe('math', () => renderMath());
  return failures;
}

const rerenders={river:renderRiver,calendar:renderCalendar,month:renderMonthlyChart,km:renderKM,session:renderSessionChart,hour:renderHourly,word:renderWordChart};
Object.entries(rerenders).forEach(([key,render])=>document.querySelectorAll(`[data-${key}]`).forEach(b=>b.addEventListener('click',()=>{if(!currentData||b.disabled)return;modes[key]=b.dataset[key];document.querySelectorAll(`[data-${key}]`).forEach(x=>x.setAttribute('aria-pressed',String(x===b)));if(key==='calendar')calendarPage=0;render(currentData);}))); 
$('calendar-prev').addEventListener('click',()=>{if(currentData){calendarPage--;renderCalendar(currentData);}});
$('calendar-next').addEventListener('click',()=>{if(currentData){calendarPage++;renderCalendar(currentData);}});
$('calendar-months').addEventListener('click',e=>{const b=e.target.closest('.day-cell');if(b)chooseDay(b.dataset.date);});
$('note-form').addEventListener('submit',e=>{e.preventDefault();if(!selectedDay)return;const note=$('day-note').value.trim();if(note)dateNotes.set(selectedDay,note);else dateNotes.delete(selectedDay);chooseDay(selectedDay);if(modes.calendar==='month')renderCalendar(currentData);});
document.querySelectorAll('details').forEach(d=>d.addEventListener('toggle',()=>{if(!d.open)return;requestAnimationFrame(()=>{for(const [id,option] of [...deferred])if(d.contains($(id)))mount(id,option);charts.forEach(c=>{if(d.contains(c.getDom()))c.resize();});renderMath(d);});}));
function bootOffline({ data, clouds }) {
  $('setup-bar').remove();
  $('analysis-form').remove();
  $('report-panel').remove();
  const failures = renderAll(data, clouds);
  if (failures.length) {
    const message = document.createElement('p');
    message.className = 'caption';
    message.textContent = '部分图表无法显示：' + failures.join('、');
    $('result').prepend(message);
  }

  const keys = window.__REPORT_SECTIONS__;
  if (!Array.isArray(keys) || !keys.length) return;
  document.querySelectorAll('[data-report-key]').forEach((section) => {
    if (!keys.includes(section.dataset.reportKey)) section.remove();
  });
  document.querySelectorAll('#chapter-nav a').forEach((link) => {
    if (!$(link.hash.slice(1))) link.remove();
  });
  if (!$('chapter-nav').querySelector('a')) $('chapter-nav').hidden = true;
  $('report-details').hidden = !$('detail-sections').querySelector('[data-report-key]');
  $('report-details').open = !$('report-details').hidden;
  renderMath();
}

async function request(url) {
  const response = await fetch(url);
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error.error || `本地服务返回错误（${response.status}）。`);
  }
  return response;
}

async function getJSON(url) {
  return (await request(url)).json();
}

function bootLive() {
  const params = new URLSearchParams(location.search);
  const previewMode = params.get('demo') === '1';
  const input = $('contact');
  const suggestions = $('contact-suggest');
  const form = $('analysis-form');
  const run = $('run');
  const status = $('status');
  const setupForm = $('setup-form');
  const profilePath = $('profile-path');
  const reportPanel = $('report-panel');
  const reportButton = $('make-report');
  const reportStatus = $('report-status');
  const download = $('report-download');
  const preview = $('report-preview');
  const mobile = $('mobile-export');
  function clearReport() {
    download.hidden = true;
    preview.hidden = true;
    reportStatus.textContent = '';
  }
  let profile = null;
  let source = null;
  let setupInfo = null;
  let sourcesInfo = [];
  let sourceReady = false;
  let checkingSource = false;
  let analysing = false;
  let selected = null;
  let completed = null;
  let sectionRequest = null;
  let timer;
  let searchVersion = 0;
  let options = [];
  let active = -1;

  function api(path, query = new URLSearchParams()) {
    if (profile && source !== 'qq') query.set('profile', profile);
    if (source) query.set('source', source);
    if (previewMode) query.set('demo', '1');
    return '/api/' + path + (query.size ? '?' + query : '');
  }

  function updateControls() {
    run.disabled = checkingSource || !sourceReady || analysing;
    input.disabled = checkingSource || !sourceReady;
    $('setup-rescan').disabled = checkingSource || analysing;
    $('setup-manual').disabled = checkingSource || analysing;
    $('setup-apply').disabled = checkingSource || analysing;
    paintSourceButtons();
  }

  function closeSuggestions() {
    clearTimeout(timer);
    searchVersion++;
    options = [];
    active = -1;
    suggestions.replaceChildren();
    suggestions.hidden = true;
    input.setAttribute('aria-expanded', 'false');
    input.removeAttribute('aria-activedescendant');
  }

  function showSuggestions(items, message) {
    options = items;
    active = -1;
    input.removeAttribute('aria-activedescendant');
    suggestions.replaceChildren();
    if (!items.length) {
      const empty = document.createElement('p');
      empty.className = 's-empty';
      empty.textContent = message;
      suggestions.append(empty);
    }
    items.forEach((item, index) => {
      const option = document.createElement('div');
      option.id = `contact-option-${index}`;
      option.dataset.index = index;
      option.setAttribute('role', 'option');
      option.setAttribute('aria-selected', 'false');
      const name = document.createElement('span');
      name.className = 's-remark';
      name.textContent = item.label;
      option.append(name);
      const sameName = items.some((other) => other !== item && other.label === item.label);
      const details = [
        item.nickname !== item.label ? item.nickname : '',
        sameName ? item.wxid : '',
      ].filter(Boolean);
      if (details.length) {
        const detail = document.createElement('span');
        detail.className = 's-nick';
        detail.textContent = details.join(' · ');
        option.append(detail);
      }
      suggestions.append(option);
    });
    suggestions.hidden = false;
    input.setAttribute('aria-expanded', 'true');
  }

  async function searchContacts(value, version) {
    try {
      const query = new URLSearchParams({ q: value });
      const data = await getJSON(api('contacts', query));
      if (version === searchVersion) {
        showSuggestions(data.contacts.slice(0, 8), '没有匹配的联系人。');
      }
    } catch (error) {
      if (version === searchVersion) showSuggestions([], error.message);
    }
  }

  function selectContact(index) {
    selected = options[index];
    input.value = selected.label;
    closeSuggestions();
    noteFilterChange();
  }

  function scheduleSearch() {
    selected = null;
    closeSuggestions();
    noteFilterChange();
    const version = searchVersion;
    if (sourceReady) timer = setTimeout(() => searchContacts(input.value.trim(), version), 180);
  }

  input.addEventListener('input', (event) => { if (!event.isComposing) scheduleSearch(); });
  input.addEventListener('compositionend', scheduleSearch);
  input.addEventListener('focus', () => {
    if (sourceReady && !input.value) scheduleSearch();
  });
  input.addEventListener('blur', closeSuggestions);
  suggestions.addEventListener('pointerdown', (event) => event.preventDefault());
  suggestions.addEventListener('click', (event) => {
    const option = event.target.closest('[data-index]');
    if (option) selectContact(Number(option.dataset.index));
  });
  input.addEventListener('keydown', (event) => {
    if (event.isComposing) return;
    if (event.key === 'Escape') closeSuggestions();
    if (event.key === 'Enter' && active >= 0) {
      event.preventDefault();
      selectContact(active);
      return;
    }
    if (!['ArrowDown', 'ArrowUp'].includes(event.key)) return;
    event.preventDefault();
    if (!options.length) {
      scheduleSearch();
      return;
    }
    if (active >= 0) suggestions.children[active].setAttribute('aria-selected', 'false');
    const direction = event.key === 'ArrowDown' ? 1 : -1;
    active = active < 0 ? (direction > 0 ? 0 : options.length - 1)
      : (active + direction + options.length) % options.length;
    const option = suggestions.children[active];
    option.setAttribute('aria-selected', 'true');
    input.setAttribute('aria-activedescendant', option.id);
    option.scrollIntoView({ block: 'nearest' });
  });

  function resetResults() {
    currentData = null;
    completed = null;
    charts.splice(0).forEach((chart) => chart.dispose());
    deferred.clear();
    $('hero-range').textContent = '';
    $('chapter-nav').hidden = true;
    $('result').hidden = true;
    reportPanel.hidden = true;
    clearReport();
    $('empty').hidden = false;
    status.textContent = '';
  }

  function currentSourceInfo() {
    return sourcesInfo.find((item) => item.key === source) || null;
  }

  function paintSourceButtons() {
    const field = $('source-field');
    if (field) field.hidden = !!(setupInfo && setupInfo.demo) || !sourcesInfo.length;
    document.querySelectorAll('#source-switch [data-source]').forEach((button) => {
      const item = sourcesInfo.find((entry) => entry.key === button.dataset.source);
      button.hidden = !item;
      button.disabled = !item || !item.found || checkingSource || analysing;
      button.setAttribute('aria-pressed', String(button.dataset.source === source));
      button.title = item ? (item.found ? `${item.label}聊天记录` : (item.message || '不可用')) : '';
    });
  }

  function rememberSource(key) {
    try {
      const url = new URL(location.href);
      if (url.searchParams.get('source') === key) return;
      url.searchParams.set('source', key);
      history.replaceState(null, '', url);
    } catch (error) { /* ignore in restricted contexts */ }
  }

  function paintSetup() {
    const info = setupInfo || {};
    const current = currentSourceInfo();
    const found = current ? !!current.found : !!info.found;
    const label = current ? current.label : '数据源';
    $('setup-bar').classList.toggle('ok', found);
    $('setup-bar').classList.toggle('warn', !found);
    $('setup-title').textContent = info.demo ? '正在使用演示数据'
      : found ? `已配置数据源：${label}` : `无法使用${label}`;
    $('setup-detail').textContent = info.demo ? '演示使用内置的合成对话。'
      : (current ? current.message : (info.profile || info.message || ''));
    $('setup-demo').hidden = info.demo_only === true;
    $('setup-demo').textContent = previewMode ? '返回本机数据' : '查看演示';
    $('setup-demo').href = previewMode ? '/' : '/?demo=1';
    $('setup-rescan').hidden = !!info.demo;
    $('setup-manual').hidden = !!info.demo || source !== 'wechat';
    setupForm.hidden = !!info.demo || found || source !== 'wechat';
    paintSourceButtons();
  }

  function selectSource(key, { reset = true } = {}) {
    if (!key || key === source) return;
    const current = sourcesInfo.find((item) => item.key === key);
    if (!current || !current.found) return;
    source = key;
    sourceReady = true;
    profile = key === 'wechat' ? (current.profile || null) : null;
    if (reset) {
      input.value = '';
      selected = null;
      closeSuggestions();
      resetResults();
      clearReport();
      status.textContent = '';
    }
    try {
      rememberSource(key);
    } catch (error) { /* ignore in restricted contexts */ }
    paintSetup();
    updateControls();
  }

  async function setup(path, { initial = false, auto = false } = {}) {
    checkingSource = true;
    updateControls();
    closeSuggestions();
    $('setup-title').textContent = '正在查找数据源…';
    try {
      const query = new URLSearchParams();
      if (path) query.set('profile', path);
      if (previewMode) query.set('demo', '1');
      const info = await getJSON('/api/setup?' + query);
      setupInfo = info;
      sourcesInfo = Array.isArray(info.sources) && info.sources.length
        ? info.sources
        : [{ key: 'wechat', label: '微信', found: !!info.found, profile: info.profile || null,
             message: info.message || '' }];
      const requested = params.get('source') || source;
      let nextSource;
      if (requested && sourcesInfo.some((item) => item.key === requested)) {
        nextSource = requested;
      } else if (info.default && sourcesInfo.some((item) => item.key === info.default)) {
        nextSource = info.default;
      } else {
        nextSource = (sourcesInfo.find((item) => item.found) || sourcesInfo[0] || {}).key || 'wechat';
      }
      const current = sourcesInfo.find((item) => item.key === nextSource) || {};
      const nextProfile = nextSource === 'wechat' ? (current.profile || info.profile || null) : null;
      const nextReady = !!current.found;
      if (nextSource !== source || nextProfile !== profile || sourceReady !== nextReady) {
        resetResults();
        if (!initial) input.value = '';
        selected = null;
      }
      source = nextSource;
      profile = nextProfile;
      sourceReady = nextReady;
      if (nextReady && requested && nextSource !== requested) rememberSource(nextSource);
      paintSetup();
      if (auto && profile && source === 'wechat') profilePath.value = profile;
      if (initial && info.demo && !input.value) input.value = '演示好友';
    } catch (error) {
      $('setup-title').textContent = '无法检查数据源';
      $('setup-detail').textContent = error.message;
      $('setup-bar').classList.add('warn');
      $('setup-bar').classList.remove('ok');
    } finally {
      checkingSource = false;
      updateControls();
    }
  }

  $('setup-rescan').addEventListener('click', () => setup(null, { auto: true }));
  $('setup-manual').addEventListener('click', () => {
    setupForm.hidden = !setupForm.hidden;
    if (!setupForm.hidden) profilePath.focus();
  });
  setupForm.addEventListener('submit', (event) => {
    event.preventDefault();
    const path = profilePath.value.trim().replace(/^"(.*)"$/, '$1');
    if (path) setup(path);
  });
  $('source-switch').addEventListener('click', (event) => {
    const button = event.target.closest('[data-source]');
    if (!button || button.disabled) return;
    selectSource(button.dataset.source);
  });

  function filters() {
    return {
      source,
      contact: selected?.wxid || input.value.trim(),
      start: $('start').value,
      end: $('end').value,
    };
  }

  function noteFilterChange() {
    if (analysing) return;
    const next = filters();
    const draft = completed && Object.keys(next).some((key) => next[key] !== completed.filters[key]);
    status.textContent = draft ? '筛选条件已修改。点击「查看记录」应用。' : (completed?.status || '');
  }

  function loadSections() {
    if (!sectionRequest) {
      sectionRequest = getJSON(api('sections')).then((data) => {
        const labels = data.sections.map((item) => {
          const label = document.createElement('label');
          const checkbox = document.createElement('input');
          checkbox.type = 'checkbox';
          checkbox.value = item.key;
          checkbox.checked = data.default.includes(item.key);
          label.append(checkbox, item.label);
          return label;
        });
        $('report-options').replaceChildren(...labels);
      }).catch((error) => {
        sectionRequest = null;
        throw error;
      });
    }
    return sectionRequest;
  }

  async function analyse(event) {
    event?.preventDefault();
    if (run.disabled) return;
    closeSuggestions();
    const view = filters();
    if (!view.contact) {
      status.textContent = '请先填写联系人。';
      input.focus();
      return;
    }
    if (view.start && view.end && view.start > view.end) {
      status.textContent = '开始日期不能晚于结束日期。';
      $('end').focus();
      return;
    }
    const query = new URLSearchParams(Object.entries(view).filter(([, value]) => value));
    analysing = true;
    updateControls();
    status.textContent = '正在读取记录并计算图表…';
    form.setAttribute('aria-busy', 'true');
    try {
      const data = await getJSON(api('analysis', new URLSearchParams(query)));
      const failures = renderAll(data, data.clouds);
      completed = {
        filters: view,
        query,
        contact: data.meta.contact,
        status: `完成 · ${data.meta.messages} 条消息 · ${data.meta.source}`
          + (failures.length ? ' · 部分图表无法显示：' + failures.join('、') : ''),
      };
      status.textContent = completed.status;
      $('report-scope').textContent = `${data.meta.contact} · ${data.meta.first.slice(0, 10)} — ${data.meta.last.slice(0, 10)}`;
      clearReport();
      mobile.href = api('mobile', new URLSearchParams(query));
      mobile.hidden = data.meta.messages > 250000;
      reportPanel.hidden = false;
      try {
        await loadSections();
      } catch (error) {
        reportStatus.textContent = '加载报告内容失败，可以点击生成报告重试。';
      }
    } catch (error) {
      status.textContent = error.message;
    } finally {
      analysing = false;
      form.removeAttribute('aria-busy');
      updateControls();
    }
  }

  form.addEventListener('submit', analyse);
  ['start', 'end'].forEach((id) => $(id).addEventListener('change', noteFilterChange));
  for (const [id, checked] of [['select-all', true], ['select-none', false]]) {
    $(id).addEventListener('click', () => {
      document.querySelectorAll('#report-options input').forEach((item) => { item.checked = checked; });
      clearReport();
    });
  }
  $('report-options').addEventListener('change', clearReport);

  reportButton.addEventListener('click', async () => {
    if (!completed) return;
    const selectedAnalysis = completed;
    reportButton.disabled = true;
    clearReport();
    reportStatus.textContent = '正在生成离线报告…';
    try {
      await loadSections();
      const keys = Array.from(document.querySelectorAll('#report-options input:checked'), (item) => item.value);
      if (!keys.length) {
        reportStatus.textContent = '至少勾选一项报告内容。';
        return;
      }
      const downloadQuery = new URLSearchParams(selectedAnalysis.query);
      downloadQuery.set('sections', keys.join(','));
      const links = await getJSON(api('report/prepare', downloadQuery));
      if (completed !== selectedAnalysis) return;
      download.href = links.download;
      preview.href = links.preview;
      download.hidden = false;
      preview.hidden = false;
      reportStatus.textContent = '报告已准备好，可以保存为 HTML，或打开后打印。';
      download.focus();
    } catch (error) {
      reportStatus.textContent = error.message;
    } finally {
      reportButton.disabled = false;
    }
  });

  input.value = params.get('contact') || '';
  $('start').value = params.get('start') || '';
  $('end').value = params.get('end') || '';
  profilePath.value = params.get('profile') || '';
  source = params.get('source') || null;
  setup(profilePath.value, { initial: true, auto: true }).then(() => {
    if (sourceReady && params.get('contact')) analyse();
  });
}

if (window.__INSIGHT__) bootOffline(window.__INSIGHT__);
else bootLive();
