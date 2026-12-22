(() => {
  const get = id => document.getElementById(id);
  const escape = value => String(value ?? '—').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;');
  const number = value => value == null ? '—' : Number(value).toLocaleString('zh-CN', {maximumFractionDigits: 8});
  const pct = value => value == null ? '—' : (value * 100).toFixed(2) + '%';
  const stamp = value => value == null ? '—' : new Date(value).toLocaleString('zh-CN', {timeZone: 'Asia/Shanghai', hour12: false});
  const fetchJSON = async url => {
    const response = await fetch(url);
    if (!response.ok) throw Error('请求失败 HTTP ' + response.status);
    return response.json();
  };
  async function post(path, payload) {
    const response = await fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload)});
    if (!response.ok) throw Error('请求失败 HTTP ' + response.status);
    if (path === '/history-ai') {
      const data = await response.json();
      if (data.error) throw Error(data.error);
      return data.text;
    }
  }
  function matrix(headers, rows) {
    return '<div class="v03-scroll"><table><thead><tr>' + headers.map(x => '<th scope="col">'+escape(x)+'</th>').join('') +
      '</tr></thead><tbody>' + rows.map(row => '<tr>'+row.map(x => '<td>'+x+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';
  }
  const delayNames = {15:'15分钟',60:'1小时',240:'4小时',1440:'24小时',0:'跟随巨鲸退出'};
  const summaries = ['🟢 已通过跟单验证','🟡 等待入场确认','🔴 风险过高','⚪ 数据不足'];
  let wallet;
  let fillsPage = 0;
  let selected = 0;
  let reportVersion = 0;
  let historyRows = [];
  let focusMode;
  let selectionVersion = 0;
  const modal = get('v03-wallet');
  function strategy() {return get('v03-delay').value+'/'+get('v03-hold').value;}
  function scoreText(score, eligible) {
    return score == null || score === '—' ? '—' : score + (eligible ? '' : '（暂估）');
  }
  function combined(row, stats) {
    return row.ws != null && stats?.score != null ? Math.round(row.ws*.3 + stats.score*.7) : '—';
  }
  function paintHistory() {
    const key = strategy();
    const q = get('v03-search').value.toLowerCase();
    const rows = historyRows.filter(r => (r.name+' '+r.address).toLowerCase().includes(q));
    rows.sort((a,b) => {
      const x = a.results?.[key], y = b.results?.[key];
      return Number(y?.eligible)-Number(x?.eligible) ||
        Number(y?.n > 0)-Number(x?.n > 0) || (y?.avg ?? -Infinity)-(x?.avg ?? -Infinity) || a.i-b.i;
    });
    let rank = 0;
    get('v03-progress').textContent = '钱包 '+historyRows.length+' 个 · 已生成报告 '+historyRows.filter(r => r.results).length+
      ' 个 · 运行或排队 '+historyRows.filter(r => r.status !== '空闲').length+' 个 · 当前组合可排名 '+historyRows.filter(r => r.results?.[key]?.eligible).length+' 个';
    get('v03-ranking').innerHTML = matrix(
      ['排名','钱包','已结/开仓反手','胜率','平均净收益','累计净收益','盈亏比','最大回撤','历史跟单分','历史综合分','成交跨度','状态与操作'],
      rows.map(r => {
        const x = r.results?.[key], hasCoverage = r.fills > 0;
        return [x?.eligible ? ++rank : '—', escape(r.name)+' · '+escape(r.address.slice(-6)), x ? x.n+'/'+r.events : '—',
          pct(x?.win),pct(x?.avg),pct(x?.total),number(x?.payoff),pct(x?.dd),scoreText(x?.score,x?.eligible),scoreText(combined(r,x),x?.eligible),
          hasCoverage ? r.days.toFixed(1)+' 天 / '+r.trade_days+' 个成交日' : '—',
          escape(r.error || (r.status !== '空闲' ? r.status : x ? !x.eligible ? '样本或覆盖不足' : '已评估' : '待获取'))+
          ' <button type="button" data-wallet="'+r.i+'">详情及操作</button>'];
      }));
  }
  async function refreshHistory() {
    try {
      historyRows = await fetchJSON('/api/history');
      paintHistory();
      if (modal.open && focusMode === 'report') {
        const row = historyRows.find(r => r.i === wallet);
        if (reportVersion !== row?.at) await openPane('report');
      }
    } catch (error) {get('v03-progress').textContent = error.message;}
  }
  async function refreshCenter() {
    try {
      const items = await fetchJSON('/api/opportunities');
      get('v03-opps').innerHTML = summaries.map(label => {
        const rows = items.filter(item => item.tag === label.slice(label.indexOf(' ')+1));
        return '<details '+(rows.length?'open':'')+'><summary>'+label+' · '+rows.length+'</summary>'+
          (rows.length ? matrix(['钱包','币种','方向','巨鲸操作时间','巨鲸成交价','当前标记价','价格偏离','历史胜率 / 样本','盈亏比','模拟入场条件','止损','止盈','失效时间','状态依据'],
            rows.map(r => [escape(r.name)+' <button data-wallet="'+r.i+'">查看</button>',escape(r.coin),r.side>0?'多':'空',
              stamp(r.t),number(r.price),number(r.current),pct(r.deviation),pct(r.stats?.win)+' / '+(r.stats?.n ?? '—'),
              number(r.stats?.payoff),'自 '+stamp(r.entry_time)+' 起，偏离≤0.5%，且通过当前风控',
              number(r.stop),number(r.target),stamp(r.expires*1000),escape(r.why)])) : '<p>暂无机会</p>')+'</details>';
      }).join('');
    } catch (error) {get('v03-opps').textContent = error.message;}
  }
  function positionLink(id, section) {return '/wallet?i='+id+(section ? '&section='+section : '');}
  async function openWallet(id) {
    wallet = id;
    const r = historyRows.find(x => x.i === id);
    get('v03-title').textContent = r ? r.name+' · '+r.address : '钱包详情';
    get('v03-position').href = positionLink(id, 'positions');
    get('v03-msg').textContent = '';
    if (!modal.open) modal.showModal();
    await openPane('report');
  }
  async function openPane(mode) {
    focusMode = mode;
    const epoch = ++selectionVersion;
    const id = wallet;
    const pane = get('v03-pane');
    pane.textContent = '正在读取…';
    try {
      if (mode === 'fills') {
        const fills = await fetchJSON('/api/history?i='+id+'&page='+fillsPage);
        if (epoch !== selectionVersion) return;
        pane.innerHTML = '<p>已采集的90天公开成交 · 第 '+(fillsPage+1)+' 页 · '+fills.length+' 条。<a href="'+
          positionLink(id, 'journal')+'">逐日查询与导出</a></p><button data-page="-1" '+(!fillsPage?'disabled':'')+
          '>上一页</button> <button data-page="1" '+(fills.length<100?'disabled':'')+'>下一页</button>'+
          matrix(['时间','币种','动作','价格','数量','成交前仓位','平仓毛利','实际手续费'], fills.map(f =>
            [stamp(f.time),escape(f.coin),escape(f.dir),number(f.px),number(f.sz),number(f.startPosition),number(f.closedPnl),number(f.fee)]));
        return;
      }
      if (mode === 'ai') {
        pane.innerHTML = '<p>提交会将回测汇总及至多20组入场和退出样本发给所选服务，可能收费。</p><form id="v03-ai">'+
          '<select name="provider" aria-label="服务"><option>OpenAI</option><option>DeepSeek</option></select> '+
          '<input name="model" required placeholder="模型 ID" aria-label="模型 ID"> '+
          '<input name="key" type="password" autocomplete="off" placeholder="API Key 或环境变量" aria-label="API Key"> '+
          '<button>分析历史策略</button></form><pre id="v03-aiout"></pre>';
        get('v03-ai').onsubmit = async event => {
          event.preventDefault();
          const form = event.currentTarget, output = get('v03-aiout'), button = form.querySelector('button');
          const args = Object.fromEntries(new FormData(form));
          form.elements.key.value = '';
          button.disabled = true;
          output.textContent = '正在分析…';
          try {output.textContent = await post('/history-ai', {i:id, ...args});}
          catch (error) {output.textContent = error.message;}
          finally {button.disabled = false;}
        };
        return;
      }
      const r = await fetchJSON('/api/history?i='+id);
      if (epoch !== selectionVersion) return;
      if (!r.results) {
        reportVersion = r.at;
        pane.textContent = r.error || '尚无历史报告。启动时自动回测，也可点击「立即回测」优先处理。';
        return;
      }
      if (mode === 'chart') {
        selected = 0;
        if (!r.points.length) {pane.textContent = '5分钟延迟、1小时持仓组暂无可画的历史结算。';return;}
        const select = document.createElement('select');
        select.setAttribute('aria-label','选择历史交易');
        r.points.forEach((p,index) => select.add(new Option(p.coin+' '+(p.side>0?'多':'空')+' '+stamp(p.t), index)));
        const caption = document.createElement('p');
        const canvas = document.createElement('canvas');
        canvas.width = 1100;
        canvas.height = 340;
        canvas.setAttribute('aria-label','一分钟K线与巨鲸、模拟买卖点');
        pane.replaceChildren(select, caption, canvas);
        const plot = async () => {
          const index = +select.value;
          selected = index;
          try {
            const data = await fetchJSON('/api/history?i='+id+'&chart='+index);
            if (epoch === selectionVersion && index === selected) plotCandles(canvas, caption, data);
          } catch (error) {caption.textContent = error.message;}
        };
        select.onchange = plot;
        await plot();
        return;
      }
      reportVersion = r.at;
      const coverage = r.first == null ? '无成交' : stamp(r.first)+' 至 '+stamp(r.last)+'，跨度 '+r.days.toFixed(2)+' 天，'+r.trade_days+' 个 UTC 成交日';
      const row = historyRows.find(x => x.i === id);
      pane.innerHTML = '<p>请求窗口 '+stamp(r.start)+' 至 '+stamp(r.at)+'。可见真实成交 '+r.fills+' 笔（其中范围外 '+r.excluded+' 笔），'+r.events+
        ' 次主永续开仓或反手。'+coverage+'。</p><p>'+escape([r.error,...r.notes].filter(Boolean).join('；'))+'</p>'+
        matrix(['延迟','持仓','样本','胜率','平均净收益','累计净收益','盈亏比','平均手续费','平均滑点成本','平均资金费','最大回撤','历史跟单分','历史综合分','已结行情跨度','跳过原因'],
          Object.entries(r.results).map(([key,x]) => {
            const [d,h] = key.split('/');
            return [d+'分钟',delayNames[h],x.n,pct(x.win),pct(x.avg),pct(x.total),number(x.payoff),pct(x.fee),pct(x.slip),pct(x.funding),pct(x.dd),scoreText(x.score,x.eligible),
              row ? scoreText(combined(row,x),x.eligible) : '—',x.first == null ? '—' : ((x.last-x.first)/86400000).toFixed(2)+' 天',
              escape(Object.entries(x.missing).map(([k,v])=>k+' '+v+' 笔').join('；') || '—')];
          }));
    } catch (error) {if (epoch === selectionVersion) pane.textContent = error.message;}
  }
  function plotCandles(canvas, caption, {trial, bars}) {
    const context = canvas.getContext('2d');
    context.fillStyle = '#0b1420';
    context.fillRect(0,0,canvas.width,canvas.height);
    const points = [[trial.t, trial.price, '巨鲸成交', '#f3cd73'],
      [trial.entry, trial.px, trial.side>0?'模拟买入':'模拟卖出', '#59ddbc'],
      [trial.out, trial.exit_px, trial.side>0?'模拟卖出':'模拟买入', '#ff928a']];
    const lo = Math.min(...bars.map(b=>b[3]),...points.map(p=>p[1]));
    const hi = Math.max(...bars.map(b=>b[2]),...points.map(p=>p[1]));
    const start = Math.min(bars[0]?.[0] ?? trial.t,trial.t);
    const end = bars.at(-1)?.[0] ?? trial.out;
    const x = t => 80+(t-start)/Math.max(60000,end-start)*(canvas.width-105);
    const y = p => 300-(p-lo)/Math.max(1e-12,hi-lo)*265;
    const w = Math.max(1,Math.min(10, (x(start+60000)-x(start))*.66));
    context.font = '13px system-ui';
    for (let i=0;i<=4;i++) {
      const price=lo+(hi-lo)*i/4;
      context.strokeStyle='#253c50';
      context.beginPath();context.moveTo(80,y(price));context.lineTo(1080,y(price));context.stroke();
      context.fillStyle='#a4bacc';context.fillText(number(price),5,y(price)+4,70);
    }
    for (const [t,o,h,l,c] of bars) {
      context.fillStyle = context.strokeStyle = c>=o?'#59ddbc':'#ff928a';
      context.beginPath();context.moveTo(x(t),y(h));context.lineTo(x(t),y(l));context.stroke();
      context.fillRect(x(t)-w/2,Math.min(y(o),y(c)),w,Math.max(1,Math.abs(y(o)-y(c))));
    }
    for (const [t,p,label,color] of points) {
      context.fillStyle=color;context.beginPath();context.arc(x(t),y(p),5,0,Math.PI*2);context.fill();
      context.fillText(label,Math.min(x(t)+7,1030),Math.max(18,y(p)-8));
    }
    caption.textContent = points.map(([t,p,label]) => label+' '+stamp(t)+' @ '+number(p)).join('　')+' · 净收益 '+pct(trial.net);
  }
  document.addEventListener('click', async event => {
    const button = event.target.closest('button');
    if (!button) return;
    if (button.dataset.wallet !== undefined) return openWallet(+button.dataset.wallet);
    if (button.dataset.pane) {
      fillsPage = 0;
      return openPane(button.dataset.pane);
    }
    if (button.dataset.page) {
      fillsPage += +button.dataset.page;
      return openPane('fills');
    }
    if (!button.dataset.action) return;
    const id = wallet, msg = get('v03-msg'), action = button.dataset.action;
    button.disabled = true;
    try {
      await post(action === 'test' ? '/backtest' : '/pause', {i:id, pause:action === 'stop'});
      if (id === wallet) msg.textContent = action === 'test' ? '已提交回测，现有报告保留至新结果写入。' :
        action === 'stop' ? '已停止生成新模拟订单，已有订单继续结算。' : '已开启实时模拟跟单。';
      if (action === 'test') await refreshHistory();
    } catch (error) {if (id === wallet) msg.textContent = error.message;}
    finally {button.disabled = false;}
  });
  get('v03-close').onclick = () => modal.close();
  get('v03-search').oninput = paintHistory;
  get('v03-delay').onchange = get('v03-hold').onchange = paintHistory;
  refreshHistory();
  refreshCenter();
  setInterval(refreshHistory,15000);
  setInterval(refreshCenter,10000);
})();
