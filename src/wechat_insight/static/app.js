/* Chat insight dashboard: renders ECharts from /api/analysis. */
const COLORS = { me: '#557c73', peer: '#ad6879', ink: '#453d37', muted: '#786e66', line: '#eae2d9' };
const charts = [];
const $ = (id) => document.getElementById(id);
const fmt = (value) => Number(value).toLocaleString('zh-CN');
const axisDate = (value) => value.slice(5).replace('-', '/');

function mount(id, option) {
  const dom = $(id);
  if (!dom) return null;
  dom.innerHTML = '';
  const chart = echarts.init(dom);
  const defaults = {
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
  if (dom) dom.innerHTML = `<p class="empty">${text}</p>`;
}

let resizeTimer;
window.addEventListener('resize', () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(() => charts.forEach(chart => chart.resize()), 100); });

function table(target, head, rows, align) {
  const el = $(target);
  if (!el) return;
  const th = head.map((cell) => `<th>${cell}</th>`).join('');
  const body = rows.map((row) => `<tr>${row.map((cell, index) =>
    `<td${index === 0 ? ' style="text-align:left"' : ''}>${cell}</td>`).join('')}</tr>`).join('');
  el.innerHTML = `<thead><tr>${th}</tr></thead><tbody>${body}</tbody>`;
}

function bullets(target, lines) {
  const el = $(target);
  if (!el) return;
  el.innerHTML = (lines || []).map((line) => `<p>${line}</p>`).join('') || '<p>暂无可用结论。</p>';
}

function baseTimeAxis(dates) {
  return {
    type: 'category',
    data: dates.map(axisDate),
    axisTick: { show: false },
    axisLine: { lineStyle: { color: COLORS.line } },
    axisLabel: { color: COLORS.muted, interval: Math.max(0, Math.floor(dates.length / 9)), fontSize: 11 },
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
    ['Longest streak', '最长连续活跃', `${overview.longest_active}`, '天 · 连续每天都有消息', 'streak'],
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
  $('notes').innerHTML = (data.notes || []).join(' ');
}

function renderDaily(data) {
  const rows = data.daily;
  const dates = rows.map((row) => row.date);
  const total = rows.map((row) => row.total);

  mount('chart-daily-line', {
    tooltip: { trigger: 'axis' },
    xAxis: baseTimeAxis(dates),
    yAxis: yAxis('条'),
    series: [{
      name: '日消息量', type: 'line', data: total, showSymbol: false, smooth: false,
      lineStyle: { width: 1.6, color: COLORS.me },
      areaStyle: { color: 'rgba(85,124,115,0.12)' },
      markPoint: {
        symbolSize: 46,
        label: { fontSize: 10, color: '#fff' },
        data: [{ type: 'max', name: '峰值' }],
        itemStyle: { color: COLORS.peer },
      },
    }],
  });

  mount('chart-daily-bar', {
    tooltip: { trigger: 'axis' },
    xAxis: baseTimeAxis(dates),
    yAxis: yAxis('条'),
    series: [
      { name: '当日消息', type: 'bar', data: total, itemStyle: { color: '#b7cbc2' }, barMaxWidth: 10 },
      { name: '7 日均值', type: 'line', data: rows.map((row) => row.ma7), showSymbol: false,
        lineStyle: { width: 2, color: COLORS.me } },
    ],
  });
}

function renderCalendar(data) {
  const dom = $('chart-calendar');
  if (!data.daily.length) { placeholder('chart-calendar', '没有可用的日期记录。'); return; }
  const first = data.daily[0].date.slice(0, 7);
  const last = data.daily[data.daily.length - 1].date.slice(0, 7);
  const days = data.daily.length;
  const weeks = Math.ceil((days + new Date(data.daily[0].date).getDay()) / 7);
  const rangeStart = new Date(`${first}-01T00:00:00Z`);
  const [yr,mo] = last.split('-').map(Number);
  const rangeEnd = new Date(Date.UTC(yr,mo,0));
  const fullWeeks = Math.ceil(((rangeEnd-rangeStart)/86400000+1+(rangeStart.getUTCDay()+6)%7)/7);
  dom.style.minWidth = `${Math.max(320, fullWeeks*10+100)}px`;
  const available = Math.max(240, (dom.clientWidth || 1050) - 100);
  const cell = Math.max(7, Math.min(22, Math.floor(available / Math.max(1, fullWeeks))));
  const heights = 7 * cell + 54;
  const thresholds = [1, 10, 50, 150].filter((value) => value < Math.max(...data.daily.map((row) => row.total)));
  const palette = ['#e1eae3', '#c1d5c9', '#96b5a7', '#668e80', '#48766a'];
  const pieces = [{ lte: 0, label: '0', color: '#ece5dc' }];
  let lower = 1;
  thresholds.forEach((upper, index) => {
    pieces.push({ min: lower, max: upper, label: `${lower}–${upper}`, color: palette[index] });
    lower = upper + 1;
  });
  pieces.push({ min: lower, label: `${lower}+`, color: '#355d51' });
  dom.style.height = `${heights}px`;
  dom.innerHTML = '';
  const chart = echarts.init(dom);
  chart.setOption({
    textStyle: { fontFamily: '"Microsoft YaHei","PingFang SC",sans-serif', color: COLORS.ink },
    tooltip: { formatter: (params) => `${params.value[0]}：${params.value[1]} 条` },
    visualMap: {
      type: 'piecewise', pieces, orient: 'horizontal', left: 'center', bottom: 0,
      itemWidth: 12, itemHeight: 10, itemGap: 9, textStyle: { color: COLORS.muted, fontSize: 11 },
    },
    calendar: {
      top: 34, left: 'center', range: [first, last], cellSize: [cell, cell], orient: 'horizontal',
      dayLabel: { firstDay: 1, nameMap: ['日', '一', '二', '三', '四', '五', '六'], color: COLORS.muted, fontSize: 10, margin: 4 },
      monthLabel: { show: true, position: 'start', color: COLORS.muted, fontSize: 11, margin: 6,
        nameMap: ['1月', '2月', '3月', '4月', '5月', '6月', '7月', '8月', '9月', '10月', '11月', '12月'] },
      yearLabel: { show: false },
      splitLine: { show: false },
      itemStyle: { color: 'transparent', borderWidth: 2, borderColor: '#fff' },
    },
    series: [{
      type: 'heatmap', coordinateSystem: 'calendar',
      data: data.daily.map((row) => [row.date, row.total]),
      itemStyle: { borderRadius: 2 },
    }],
  });
  charts.push(chart);
}

function renderMonthly(data) {
  const rows = data.monthly;
  const months = rows.map((row) => row.month);
  mount('chart-monthly-total', {
    tooltip: { trigger: 'axis' },
    xAxis: { type: 'category', data: months, axisTick: { show: false }, axisLabel: { color: COLORS.muted } },
    yAxis: yAxis('条'),
    series: [{
      type: 'bar', data: rows.map((row) => row.total), barMaxWidth: 38,
      itemStyle: { color: COLORS.me, borderRadius: [4, 4, 0, 0] },
      label: { show: true, position: 'top', color: COLORS.muted, fontSize: 11 },
    }],
  });
  mount('chart-monthly-avg', {
    tooltip: { trigger: 'axis' },
    legend: { data: ['活跃日日均', '自然日日均'], right: 0, top: 0, textStyle: { color: COLORS.muted, fontSize: 11 } },
    xAxis: { type: 'category', data: months, axisTick: { show: false }, axisLabel: { color: COLORS.muted } },
    yAxis: yAxis('条'),
    series: [
      { name: '活跃日日均', type: 'bar', data: rows.map((row) => row.avg_active), barMaxWidth: 24,
        itemStyle: { color: COLORS.me, borderRadius: [4, 4, 0, 0] } },
      { name: '自然日日均', type: 'bar', data: rows.map((row) => row.avg_day), barMaxWidth: 24,
        itemStyle: { color: '#d8b8be', borderRadius: [4, 4, 0, 0] } },
    ],
  });
  table('monthly-table', ['月份', '消息总数', '我', '对方', '活跃天数', '活跃日日均', '单日峰值', '前五占比'],
    rows.map((row) => [row.month, fmt(row.total), fmt(row.me), fmt(row.peer),
      `${row.active_days}/${row.calendar_days}`, row.avg_active, `${fmt(row.peak_total)}（${row.peak_date.slice(5)}）`,
      `${(100 * row.top5_share).toFixed(1)}%`]));
}

function renderPeaks(data) {
  const top = [...data.daily].sort((a, b) => b.total - a.total).slice(0, 5);
  table('peak-table', ['日期', '消息总数', '我', '对方', '纯文本'],
    top.map((row) => [row.date, fmt(row.total), fmt(row.me), fmt(row.peer), fmt(row.text)]));
  $('peak-notes').innerHTML = `<h3 style="margin:0 0 8px;font-size:14px;font-weight:500">月度集中度</h3>` +
    data.monthly.map((row) => `<p style="margin:0 0 6px">${row.month}：前 5 天占 <strong>${(100 * row.top5_share).toFixed(1)}%</strong>，
      活跃日日均 ${row.avg_active} 条，自然日日均 ${row.avg_day} 条。</p>`).join('');
}

function renderResponse(data) {
  const people = data.response.by_person;
  const series = people.map((row, index) => {
    const points = row.km.filter((pair) => pair[0] > 0).map((pair) => [Math.max(0.1, pair[0]), pair[1]]);
    return {
      name: `${row.name}接话`,
      type: 'line',
      step: 'end',
      showSymbol: false,
      data: [[0.1, 1], ...points],
      lineStyle: { width: 2, color: row.name === '我' || row.name === '我方' ? COLORS.me : (row.name === '对方' ? COLORS.peer : index === 0 ? COLORS.me : COLORS.peer) },
    };
  });
  mount('chart-km', {
    tooltip: { trigger: 'axis', formatter: (items) => items.map((item) => `${item.seriesName}：${item.value[0]} 分钟，剩余 ${(item.value[1] * 100).toFixed(1)}%`).join('<br>') },
    legend: { right: 0, top: 0, textStyle: { color: COLORS.muted, fontSize: 11 } },
    xAxis: { type: 'log', min: 0.1, max: 720, name: '分钟', nameLocation: 'middle', nameGap: 30,
      axisLabel: { color: COLORS.muted, formatter: (value) => (value < 1 ? String(Number(value.toFixed(2))) : String(value)) },
      splitLine: { lineStyle: { color: COLORS.line } } },
    yAxis: { type: 'value', min: 0, max: 1, axisLabel: { color: COLORS.muted, formatter: (value) => `${Math.round(value * 100)}%` },
      splitLine: { lineStyle: { color: COLORS.line } } },
    series,
  });
  table('response-table', ['接话方', '机会数', '右删失', '中位等待（分）', '1 分钟内', '5 分钟内', '30 分钟内', '末条起算 5 分钟'],
    people.map((row) => [row.name, fmt(row.opportunities), fmt(row.censored),
      row.median_min == null ? '—' : row.median_min, `${row.within_1}%`, `${row.within_5}%`,
      `${row.within_30}%`, `${row.alt_within_5}%`]));
  bullets('response-conclusions', data.conclusions.response);
}

function renderSessions(data) {
  const rows = data.sessions.thresholds;
  table('session-table', ['静默阈值', '会话数', '我发起', '对方发起', '双方参与', '我发起且有回应', '对方发起且有回应', '条数中位数', '话轮中位数', '持续中位数（分）'],
    rows.map((row) => [`${row.minutes} 分钟`, fmt(row.count), row.init_me, row.init_peer,
      `${row.both_share}%`, `${row.me_both}%`, `${row.peer_both}%`, row.median_messages, row.median_turns, row.median_minutes]));
  bullets('session-conclusions', data.conclusions.sessions);
}

function renderBurst(data) {
  const row = data.burstiness;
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

function renderCircadian(data) {
  const rows = data.circadian.hourly;
  mount('chart-hourly', {
    tooltip: { trigger: 'axis', formatter: (items) => items.map((item) => `${item.seriesName}：${item.value}%`).join('<br>') },
    legend: { right: 0, top: 0, textStyle: { color: COLORS.muted, fontSize: 11 } },
    xAxis: { type: 'category', data: rows.map((row) => row.hour), name: '时', nameTextStyle: { color: COLORS.muted },
      axisLabel: { color: COLORS.muted, interval: 2 }, axisTick: { show: false } },
    yAxis: yAxis('占该方总量 %'),
    series: [
      { name: '我', type: 'line', data: rows.map((row) => row.me_pct), showSymbol: false,
        lineStyle: { width: 2, color: COLORS.me }, areaStyle: { color: 'rgba(85,124,115,0.10)' } },
      { name: '对方', type: 'line', data: rows.map((row) => row.peer_pct), showSymbol: false,
        lineStyle: { width: 2, color: COLORS.peer, type: 'dashed' } },
    ],
  });
  const values = data.circadian.heat.map((row) => [row.hour, 6 - row.dow, row.avg]);
  mount('chart-weekday', {
    tooltip: { formatter: (params) => `${['周一', '周二', '周三', '周四', '周五', '周六', '周日'][6 - params.value[1]]} ${params.value[0]} 时：每天平均 ${params.value[2]} 条` },
    grid: { left: 56, right: 76, top: 16, bottom: 44, containLabel: true },
    xAxis: { type: 'category', data: [...Array(24).keys()], splitArea: { show: true },
      axisLabel: { color: COLORS.muted, interval: 2 }, axisTick: { show: false } },
    yAxis: { type: 'category', data: ['周一', '周二', '周三', '周四', '周五', '周六', '周日'],
      axisLabel: { color: COLORS.muted }, axisTick: { show: false }, splitArea: { show: true } },
    visualMap: { min: 0, max: Math.max(...data.circadian.heat.map((row) => row.avg), 1), calculable: false,
      orient: 'vertical', right: 4, top: 'center', itemWidth: 12, itemHeight: 100,
      textStyle: { color: COLORS.muted, fontSize: 11 },
      inRange: { color: ['#f7f2eb', '#e1eae3', '#c1d5c9', '#96b5a7', '#668e80'] } },
    series: [{ type: 'heatmap', data: values, itemStyle: { borderColor: '#fff', borderWidth: 1 } }],
  });
  bullets('circadian-conclusions', data.conclusions.circadian);
}

function renderLanguage(data) {
  const block = data.language;
  if (!block.available) {
    placeholder('chart-language', block.reason || '当前没有足够的语言分析数据。');
    $('language-table').innerHTML = '';
    bullets('language-conclusions', data.conclusions.language);
    return;
  }
  const days = block.blocks.map((row) => `第 ${row.day} 天`);
  const series = [
    ['功能词风格', 'style', COLORS.me, 'solid'],
    ['字面相似度', 'lexical', '#95aaa0', 'dashed'],
    ['语义相似度', 'semantic', COLORS.peer, 'solid'],
    ['语义错配基线', 'baseline', '#a39a90', 'dotted'],
  ].map(([name, key, color, type]) => ({
    name, type: 'line', data: block.blocks.map((row) => row[key]), showSymbol: true, symbolSize: 5,
    lineStyle: { width: name.includes('基线') ? 1.6 : 2, color, type },
    itemStyle: { color },
  }));
  mount('chart-language', {
    tooltip: { trigger: 'axis' },
    legend: { right: 0, top: 0, textStyle: { color: COLORS.muted, fontSize: 11 } },
    xAxis: { type: 'category', data: days, axisLabel: { color: COLORS.muted, fontSize: 11, interval: 'auto' }, axisTick: { show: false } },
    yAxis: { type: 'value', min: 0, max: 1, axisLabel: { color: COLORS.muted }, splitLine: { lineStyle: { color: COLORS.line } } },
    series,
  });
  table('language-table', ['指标', '前半段中位数', '后半段中位数', '每周变化'],
    block.medians.map((row) => [row.metric, row.first, row.second, row.slope]));
  bullets('language-conclusions', data.conclusions.language);
}

function renderWords(data, contact, clouds) {
  const words = data.words;
  if (!words || !words.top || !words.top.length) {
    placeholder('chart-words', '没有可用正文，无法统计词频。');
    ['word-table','emoji-note','clouds','month-word-table'].forEach(id => $(id).innerHTML = '');
    bullets('word-conclusions', data.conclusions.words);
    return;
  }
  const top = words.top.slice(0, 20).reverse();
  mount('chart-words', {
    tooltip: { trigger: 'axis' },
    grid: { left: 70, right: 40, top: 16, bottom: 30, containLabel: true },
    xAxis: yAxis('次'),
    yAxis: { type: 'category', data: top.map((row) => row.word), axisLabel: { color: COLORS.ink }, axisTick: { show: false } },
    series: [{
      type: 'bar', data: top.map((row) => row.count), barMaxWidth: 14,
      itemStyle: { color: COLORS.me, borderRadius: [0, 4, 4, 0] },
      label: { show: true, position: 'right', color: COLORS.muted, fontSize: 11 },
    }],
  });
  table('word-table', ['词', '次数', '出现消息数', '我 / 对方'],
    words.top.slice(0, 10).map((row) => [row.word, fmt(row.count), fmt(row.messages), `${row.me} / ${row.peer}`]));
  $('emoji-note').textContent = words.emoji.length
    ? `方括号表情共 ${words.emoji_total} 个，最常见：${words.emoji.slice(0, 6).map((row) => `${row.name} ${row.count}`).join('、')}。`
    : '没有方括号表情记录。';
  bullets('word-conclusions', data.conclusions.words);

  const target = $('clouds');
  const cards = [];
  const add = (title, url) => cards.push(`<div class="cloud"><h3>${title}</h3><img alt="${title}词云" src="${url}"></div>`);
  add('全部', clouds['全部']);
  add('我', clouds['我']);
  add('对方', clouds['对方']);
  (words.months || []).forEach((month) => add(`${month}`, clouds[month]));
  target.innerHTML = cards.join('');

  table('month-word-table', ['月份', '文本条数', '有效词次', '高频词'],
    (words.months || []).map((month) => {
      const row = words.per_month[month];
      return [month, fmt(row.messages), fmt(row.tokens), row.top.slice(0, 6).map((item) => `${item.word}(${item.count})`).join('、')];
    }));
}

function buildCloudMap(data, contact) {
  const map = {};
  const base = `/api/wordcloud?contact=${encodeURIComponent(contact)}&month=all&who=all`;
  map['全部'] = base;
  map['我'] = `/api/wordcloud?contact=${encodeURIComponent(contact)}&month=all&who=${encodeURIComponent('我')}`;
  map['对方'] = `/api/wordcloud?contact=${encodeURIComponent(contact)}&month=all&who=${encodeURIComponent('对方')}`;
  (data.words?.months || []).forEach((month) => {
    map[month] = `/api/wordcloud?contact=${encodeURIComponent(contact)}&month=${month}&who=all`;
  });
  return map;
}

function renderAll(data, contact, clouds) {
  $('empty').hidden = true;
  $('result').hidden = false;
  $('chapter-nav').hidden = false;
  charts.splice(0).forEach((chart) => chart.dispose());
  const safe = (label, fn) => {
    try { fn(); } catch (error) { console.error(label, error); }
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
  safe('language', () => renderLanguage(data));
  safe('words', () => renderWords(data, contact, clouds || buildCloudMap(data, contact)));
}

async function loadContacts() {
  try {
    const response = await fetch('/api/contacts');
    if (!response.ok) return;
    const body = await response.json();
    $('contact-list').innerHTML = body.contacts
      .slice(0, 40).map((item) => `<option value="${item.label}"></option>`).join('');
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
    renderAll(body, contact);
    status.textContent = `完成 · ${body.meta.messages} 条消息 · ${body.meta.source}`;
  } catch (error) {
    status.textContent = error.message;
  } finally {
    $('run').disabled = false;
  }
}

(function boot() {
  if (window.__INSIGHT__) {
    const { data, clouds } = window.__INSIGHT__;
    $('contact').value = data.meta.contact || '';
    renderAll(data, data.meta.contact, clouds);
    $('status').textContent = `离线报告 · ${data.meta.messages} 条消息`;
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
