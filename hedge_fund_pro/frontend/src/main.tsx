import React,{useEffect,useState,useRef} from 'react';
import {createRoot} from 'react-dom/client';
import {Activity,BarChart3,Brain,CandlestickChart,ChartNoAxesCombined,Database,FlaskConical,Globe,LayoutDashboard,ListChecks,Menu,Settings,Shield,Wallet,Bell,Maximize,Search,RefreshCw,Star,Download} from 'lucide-react';
import './style.css';
const routes=[
 ['dashboard','综合驾驶舱',LayoutDashboard],['markets','实时行情',CandlestickChart],['scanner','妖币侦探',Activity],
 ['research','AI研究中心',Brain],['strategies','策略实验室',FlaskConical],['backtest','历史回测',ChartNoAxesCombined],
 ['paper','模拟交易',BarChart3],['portfolio','账户持仓',Wallet],['risk','风控中心',Shield],
 ['onchain','链上情报',Globe],['data','数据中心',Database],['jobs','自动任务',ListChecks],
 ['notifications','消息中心',Bell],['settings','系统设置',Settings]
] as const;
const time=(v:number)=>v?new Date(v/1000).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false}):'未取得';
const num=(x:number)=>Number(x).toLocaleString('en-US',{maximumFractionDigits:6});
async function api(path:string,init?:RequestInit){const r=await fetch('/api/'+path,init);const j=await r.json();if(!r.ok)throw Error(typeof j.detail==='string'?j.detail:'请求参数无效');return j;}
function exportFile(name:string,text:string){const url=URL.createObjectURL(new Blob([text],{type:'text/csv;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
function App(){
 const [page,setPage]=useState(location.pathname.slice(1)||'dashboard'),[drawer,setDrawer]=useState(false),[collapse,setCollapse]=useState(false);
 const [markets,setMarkets]=useState<any[]>([]),[selected,select]=useState<any>(null),[filter,setFilter]=useState(''),[exchange,setExchange]=useState('');
 const [bars,setBars]=useState<any[]>([]),[period,setPeriod]=useState(1),[load,setLoad]=useState(0),[loading,busy]=useState(false),[err,setErr]=useState('');
 const [health,setHealth]=useState<any>(null),[quality,setQuality]=useState<any>(null),[healthError,setHealthError]=useState('');
 const [watch,setWatch]=useState<string[]>(()=>JSON.parse(localStorage.getItem('cesh-watch')||'[]'));
 const [right,setRight]=useState('自选币种'),[bottom,setBottom]=useState('当前持仓'),[indicator,setIndicator]=useState(false);
 const [capital,setCapital]=useState(500),[cost,setCost]=useState(10),[strategy,setStrategy]=useState('sma');
 const [result,setResult]=useState<any>(null),[runState,setRunState]=useState(''),[running,setRunning]=useState(false);
 const [clock,setClock]=useState(Date.now());
 const [coverage,setCoverage]=useState<any[]>([]);
 const [dataBusy,setDataBusy]=useState(false),[dataError,setDataError]=useState(''),[downloadNote,setDownloadNote]=useState('');
 const [exportLimit,setExportLimit]=useState(1000),[downloading,setDownloading]=useState(false);
 const meta=routes.find(x=>x[0]===page)||routes[0];
 function navigate(p:string){history.pushState(null,'','/'+p);setPage(p);setDrawer(false);}
 useEffect(()=>{const pop=()=>setPage(location.pathname.slice(1)||'dashboard');window.addEventListener('popstate',pop);const t=setInterval(()=>setClock(Date.now()),1000);return()=>{window.removeEventListener('popstate',pop);clearInterval(t);};},[]);
 function refreshData(){setHealthError('');api('health').then(setHealth).catch(e=>{setHealth(null);setHealthError(e.message);});api('data-quality').then(setQuality).catch(e=>setHealthError(e.message));}
 useEffect(()=>{refreshData();api('markets').then(data=>{setMarkets(data);select(data.find(x=>x.market_id==='BinanceSpot/BTCUSDT')||data[0]);}).catch(e=>setErr(e.message));},[]);
 async function inspectData(){
  setDataBusy(true);setDataError('');
  try{const [report,groups]=await Promise.all([api('data-quality'),api('data-coverage')]);setQuality(report);setCoverage(groups);}
  catch(e){setDataError(e instanceof Error?e.message:String(e));}
  finally{setDataBusy(false);}
 }
 useEffect(()=>{if(page==='data')void inspectData();},[page]);
 const params=()=>new URLSearchParams({source:selected?.source||'',market:selected?.market_id||''});
 async function downloadData(kind:'coverage'|'candles'){
  setDownloading(true);setDownloadNote('');
  const q=params();q.set('limit',String(exportLimit));
  try{
   const response=await fetch('/api/data-download/'+kind+(kind==='candles'?'?'+q:''));
   if(!response.ok){const body=await response.json();throw Error(typeof body.detail==='string'?body.detail:'下载参数无效');}
   exportFile('cesh-'+kind+'.csv',await response.text().then(text=>'\ufeff'+text));
   setDownloadNote('CSV 已交给浏览器下载。');
  }catch(e){setDownloadNote(e instanceof Error?e.message:String(e));}
  finally{setDownloading(false);}
 }
 useEffect(()=>{if(!selected)return;const abort=new AbortController();const q=params();q.set('minutes',String(period));busy(true);setErr('');setBars([]);
 api('candles?'+q,{signal:abort.signal}).then(data=>{if(!abort.signal.aborted)setBars(data);}).catch(e=>{if(!abort.signal.aborted)setErr(e.message);}).finally(()=>{if(!abort.signal.aborted)busy(false);});return()=>abort.abort();},[selected,period,load]);
 function star(){const key=selected?.market_id;if(!key)return;const next=watch.includes(key)?watch.filter(x=>x!==key):[...watch,key];setWatch(next);localStorage.setItem('cesh-watch',JSON.stringify(next));}
 async function run(e:React.FormEvent){e.preventDefault();setResult(null);setRunning(true);setRunState('服务器正在读取并校验历史数据、执行回测');const q=params();q.set('initial',String(capital));q.set('cost_bps',String(cost));q.set('strategy',strategy);
 try{const data=await api('backtests?'+q,{method:'POST'});setResult(data);setRunState('报告已生成');}catch(ex){setRunState(String(ex));}finally{setRunning(false);}}
 const last=bars.at(-1);
 const shown=markets.filter(x=>(!exchange||x.source===exchange)&&x.market_id.toUpperCase().includes(filter.toUpperCase()));
 const choose=(x:any)=>{select(x);setResult(null);};
 const tabs=(items:string[],active:string,change:(s:string)=>void)=><div className="tabs">{items.map(x=><button key={x} className={active===x?'active':''} onClick={()=>change(x)}>{x}</button>)}</div>;
 const chooseMarket=<div className="marketpick"><div className="search"><Search size={14}/><input aria-label="搜索币种" placeholder="搜索 BTCUSDT / ZECUSDT" value={filter} onChange={e=>setFilter(e.target.value)}/></div><select aria-label="交易所" value={exchange} onChange={e=>setExchange(e.target.value)}><option value="">全部来源</option>{[...new Set(markets.map(x=>x.source))].map(x=><option key={x}>{x}</option>)}</select><select aria-label="交易标的" value={selected?.market_id||''} onChange={e=>choose(shown.find(x=>x.market_id===e.target.value))}>{shown.length?shown.map(x=><option key={x.market_id}>{x.market_id}</option>):<option value="">无匹配标的</option>}</select></div>;
 const chart=<section className="panel chart" id="price-chart"><div className="panelTitle"><div><small>CESH 历史库 · 已确认收线</small><h2>{selected?.market_id||'行情工作区'}</h2></div><div className="price">{last?num(last.close):'—'}</div></div>{chooseMarket}
 <div className="tools">{[1,3,5,15,30,60,120,240].map(p=><button key={p} className={period===p?'active':''} onClick={()=>setPeriod(p)}>{p<60?p+'m':p/60+'H'}</button>)}<button aria-pressed={indicator} onClick={()=>setIndicator(!indicator)}>EMA 20</button><button title="重新读取历史库" onClick={()=>setLoad(load+1)}><RefreshCw size={15}/></button><button title="切换自选" aria-pressed={watch.includes(selected?.market_id)} onClick={star}><Star size={15}/></button><button title="全屏图表" onClick={()=>{if(document.fullscreenElement)document.exitFullscreen();else document.getElementById('price-chart')?.requestFullscreen().catch(e=>setErr(e.message));}}><Maximize size={15}/></button></div>
 {loading?<div className="empty">读取并校验历史 K 线…</div>:err?<div className="empty" role="alert">{err} <button onClick={()=>setLoad(load+1)}>重试</button></div>:bars.length?<Chart bars={bars} ema={indicator}/>:<div className="empty">该标的暂无完整、已确认的 {period} 分钟 K 线</div>}</section>;
 const needs:Record<string,string>={scanner:'扫描需要同期成交量、OI、资金费率与流动性证据。当前系统未运行实时扫描。',research:'尚未配置本地或兼容模型，也未连接研究工作流。',paper:'模拟引擎和持仓持久化尚未接入。',portfolio:'当前没有已连接的只读账户或模拟账户。',risk:'当前没有运行的撮合引擎，风控网关尚未接入。',onchain:'当前终端未查询实时 RPC。链上历史采集与本应用独立。',jobs:'本网关未启动调度器。',notifications:'消息服务未连接，当前无法评估通知记录。'};
 return <div className={'layout '+(collapse?'collapsed':'')}><aside className={drawer?'open':''}><div className="brand"><span className="logo"><Activity size={22}/></span><div><b>CESH</b><small>AI QUANT TERMINAL</small></div><em>V3.1</em></div><nav aria-label="模块导航">{routes.map(([key,label,Icon])=><a key={key} className={page===key?'selected':''} aria-current={page===key?'page':undefined} title={label} href={'/'+key} onClick={e=>{if(!e.ctrlKey&&!e.metaKey){e.preventDefault();navigate(key);}}}><Icon size={17}/><span>{label}</span></a>)}</nav><div className="asidefoot">LOCAL RESEARCH / USDT</div></aside>{drawer&&<button className="scrim" aria-label="关闭菜单" onClick={()=>setDrawer(false)}/>}
 <div className="content"><header><button className="menu" aria-label="展开菜单" onClick={()=>{if(innerWidth<1024)setDrawer(!drawer);else setCollapse(!collapse);}}><Menu size={19}/></button><strong>{meta[1]}</strong><div className="headerRight"><button onClick={()=>navigate('markets')}><Search size={14}/> 搜索市场</button><span className="clock">{new Date(clock).toLocaleTimeString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})} UTC+8</span><span className="pill">PAPER_ONLY</span></div></header>
 <main><div className="pageTitle"><div><h1>{meta[1]}</h1><p>{page==='dashboard'?'市场工作区与系统状态':page==='markets'?'历史市场浏览 · 实时行情未接入':'CESH 量化研究工作区'}</p></div><span className="pill">历史数据库</span></div>
 {healthError&&<p className="error" role="alert">{healthError}</p>}
 {page==='dashboard'&&<><div className="ticker">{['BTCUSDT','ETHUSDT','SOLUSDT','ZECUSDT','MONUSDT'].map(s=>{const x=markets.find(x=>x.market_id.endsWith('/'+s));return <button key={s} disabled={!x} onClick={()=>choose(x)}><b>{s}</b><small>{x?'浏览历史':'未取得'}</small></button>;})}</div><div className="metrics">{['账户权益','今日盈亏','累计盈亏','最大回撤','当前持仓','可用余额','风险额度','有效杠杆'].map(s=><div key={s}><small>{s}</small><strong>—</strong><small>未连接账户</small></div>)}</div><div className="workspace">{chart}<section className="panel"><h2>市场监控</h2>{tabs(['自选币种','妖币雷达','异动排行','风险提醒'],right,setRight)}{right==='自选币种'&&watch.length?watch.map(w=><button className="listButton" key={w} onClick={()=>choose(markets.find(x=>x.market_id===w))}>{w}</button>):<p className="muted">{right==='自选币种'?'点击图表工具栏的星标添加自选。':right+'尚无可验证的实时数据。'}</p>}</section></div><section className="panel lower">{tabs(['当前持仓','当前委托','历史成交','策略信号','AI研究','运行日志'],bottom,setBottom)}<p className="muted">{bottom==='运行日志'?health?'历史库可读 · '+health.revision:'后端状态待核验':bottom+'尚无已连接的数据源。'}</p></section></>}
 {page==='markets'&&<div className="workspace">{chart}<section className="panel"><h2>历史市场列表</h2><p className="muted">{shown.length} 个标的</p><div className="marketlist">{shown.map(x=><button key={x.market_id} className="listButton" onClick={()=>choose(x)}>{x.market_id}</button>)}</div></section></div>}
 {page==='backtest'&&<div className="workspace backtest"><form className="panel" onSubmit={run}><h2>回测参数</h2>{chooseMarket}<label>内置策略<select value={strategy} onChange={e=>setStrategy(e.target.value)}><option value="sma">单均线策略</option><option value="dual">双均线趋势</option></select></label><label>初始资金 / USDT<input type="number" min="1" required value={capital} onChange={e=>setCapital(+e.target.value)}/></label><label>单边成本 / bp<input type="number" min="0" max="1000" step=".1" required value={cost} onChange={e=>setCost(+e.target.value)}/></label><p className="muted">分钟线 · 120 根 · 只做多 · 下一根开盘成交</p><button className="primary" disabled={running||!selected}>{running?'运行中…':'开始回测'}</button></form><section className="panel"><div className="panelTitle"><h2>回测结果</h2>{result&&<button onClick={()=>exportFile('trades.csv','utc_us,side,price\n'+result.trades.map(t=>[t.time,t.side,t.price].join(',')).join('\n'))}><Download size={14}/> 导出成交</button>}</div><p role="status">{runState||'选择市场与策略后开始回测。'}</p>{result&&<><div className="price">{num(result.equity.at(-1).value)} USDT</div><Chart bars={result.equity.map(x=>({event_time:x.time,open:x.value,high:x.value,low:x.value,close:x.value,volume:0}))} line/><div className="table"><table><thead><tr><th>北京时间</th><th>方向</th><th>执行价格</th></tr></thead><tbody>{result.trades.map(t=><tr key={t.time}><td>{time(t.time)}</td><td>{t.side}</td><td>{num(t.price)}</td></tr>)}</tbody></table></div></>}</section></div>}
 {page==='data'&&<div className="dataPanels">
 <section className="panel"><div className="panelTitle"><h2>历史库检查</h2><button disabled={dataBusy} onClick={()=>{refreshData();void inspectData();}}><RefreshCw size={15}/> {dataBusy?'检查中…':'重新检查'}</button></div>
 {dataError&&<p className="error" role="alert">{dataError}</p>}
 {quality&&<dl>{Object.entries({'数据库路径':quality.path,'文件大小':num(quality.bytes)+' 字节','K 线记录数（含来源重复）':num(quality.count),'最早事件':time(quality.first),'最新事件':time(quality.latest),'最近接收':time(quality.received),'可浏览市场':coverage.length}).map(([k,v])=><React.Fragment key={k}><dt>{k}</dt><dd>{String(v)}</dd></React.Fragment>)}</dl>}
 </section>
 <section className="panel"><div className="panelTitle"><h2>下载库内数据</h2></div>{chooseMarket}
 <label>最多导出记录数 <input type="number" min="1" max="10000" aria-label="最多导出记录数" value={exportLimit} onChange={e=>setExportLimit(+e.target.value)}/></label>
 <div className="tools"><button className="primary" disabled={downloading||!selected||!shown.includes(selected)||!Number.isInteger(exportLimit)||exportLimit<1||exportLimit>10000} onClick={()=>void downloadData('candles')}><Download size={15}/> 下载 K 线 CSV</button><button disabled={downloading||!coverage.length} onClick={()=>void downloadData('coverage')}><Download size={15}/> 下载覆盖清单 CSV</button></div>
 <p className="muted">K 线 CSV 导出所选来源和标的的最近记录，保留原始记录 ID、确认字段、UTC 微秒时间和重复观测。数据来自本地库，外部更新和补数尚未接通。</p><p role="status">{downloadNote}</p></section>
 <section className="panel"><div className="panelTitle"><h2>数据覆盖</h2><span>{coverage.length} 个来源与标的组合</span></div>
 {coverage.length?<div className="table"><table><thead><tr><th>来源</th><th>标的</th><th>记录数</th><th>最早事件</th><th>最新事件</th><th>最近接收</th></tr></thead><tbody>{coverage.map(x=><tr key={x.source+'/'+x.market_id}><td>{x.source}</td><td>{x.market_id}</td><td>{num(x.records)}</td><td>{time(x.first_utc_us)}</td><td>{time(x.last_utc_us)}</td><td>{time(x.last_received_utc_us)}</td></tr>)}</tbody></table></div>:<p className="muted">{dataBusy?'读取覆盖记录…':'未取得覆盖记录'}</p>}</section></div>}
 {page==='settings'&&<section className="panel"><h2>本机服务</h2><dl><dt>版本</dt><dd>{health?.version||'连接中'}</dd><dt>运行模式</dt><dd>PAPER_ONLY</dd><dt>时区</dt><dd>Asia/Shanghai</dd><dt>Binance 与 OKX</dt><dd>历史文件可读性与实时连通性分别核验，实时连接未配置</dd></dl><button onClick={refreshData}>测试本机连接</button></section>}
 {page==='strategies'&&<section className="panel"><h2>已接入回测的策略</h2><p>单均线策略 · 收盘与历史 20 根均线比较</p><p>双均线趋势 · 最近 5 根均线与此前 20 根基准比较</p><button className="primary" onClick={()=>navigate('backtest')}>打开回测中心</button></section>}
 {needs[page]&&<section className="panel statusPanel"><h2>{meta[1]}状态</h2><p>{needs[page]}</p><button onClick={()=>navigate('data')}>查看数据中心</button></section>}
 </main><footer><span className={health?'good':''}>{health?'后端已连接':'后端未确认'}</span><span>数据库 {health?.revision||'未取得'}</span><span>最近 K 线 {time(quality?.latest)}</span><span>PAPER_ONLY · V3.1</span></footer></div></div>;
}
function Chart({bars,ema=false,line=false}:{bars:any[],ema?:boolean,line?:boolean}){
 const [cursor,setCursor]=useState<number|null>(null);
 const data=bars.slice(-100);const low=Math.min(...data.map(d=>d.low)),high=Math.max(...data.map(d=>d.high)),vmax=Math.max(...data.map(d=>d.volume),1);
 const x=(i:number)=>22+i*680/Math.max(1,data.length-1),y=(v:number)=>22+(high-v)*188/(high-low||1);
 let avg=data[0].close;
 const em=data.map((d,i)=>{avg+=2/21*(d.close-avg);return [x(i),y(avg)].join(',');}).join(' ');
 const row=data[cursor??data.length-1]||data.at(-1);
 return <div className="plot"><small>{time(row.event_time)} · O {num(row.open)} · H {num(row.high)} · L {num(row.low)} · C {num(row.close)}</small><svg viewBox="0 0 790 290" role="img" aria-label={line?'权益曲线':'真实历史K线'} onPointerLeave={()=>setCursor(null)} onPointerMove={e=>{const rect=e.currentTarget.getBoundingClientRect();setCursor(Math.min(data.length-1,Math.max(0,Math.round(((e.clientX-rect.left)/rect.width*790-22)*(data.length-1)/680))));}}>
 {[0,1,2,3,4].map(i=><g key={i}><line x1="12" x2="710" y1={22+i*47} y2={22+i*47} stroke="#263244"/><text x="718" y={26+i*47}>{num(high-(high-low)*i/4)}</text></g>)}
 {line?<polyline fill="none" stroke="#3984FF" points={data.map((d,i)=>[x(i),y(d.close)].join(',')).join(' ')}/>:data.map((d,i)=>{const c=d.close>=d.open?'#00C896':'#F05269', w=Math.min(12,580/data.length);return <g key={i} fill={c} stroke={c}><line x1={x(i)} x2={x(i)} y1={y(d.high)} y2={y(d.low)}/><rect x={x(i)-w/2} y={Math.min(y(d.open),y(d.close))} width={w} height={Math.max(1,Math.abs(y(d.close)-y(d.open)))}/><rect opacity=".45" x={x(i)-w/2} y={253-d.volume/vmax*33} width={w} height={d.volume/vmax*33}/></g>;})}
 {ema&&<polyline points={em} fill="none" stroke="#F5B942"/>}
 {cursor!==null&&cursor<data.length&&<line x1={x(cursor)} x2={x(cursor)} y1="10" y2="258" stroke="#8B9BB1" strokeDasharray="3 4"/>}
 <text x="15" y="277">{time(data[0].event_time)}</text><text x="580" y="277">{time(data.at(-1).event_time)}</text>
 </svg></div>;
}
createRoot(document.getElementById('root')!).render(<App/>);
