import Alpha from './Alpha'
import React,{useState as state,useEffect as effect,useMemo,useRef} from 'react'
import {createRoot} from 'react-dom/client'
import {LayoutDashboard,Crosshair,Globe,Flame,ChartCandlestick,Layers,Medal,Activity,Wallet,ScanSearch,ArrowLeftRight,SlidersHorizontal,History,FlaskConical,ChartNoAxesCombined,Shield,Bell,Database,Server,Terminal,GitBranch,Menu,Search,RefreshCw,Settings,ChevronRight,ArrowUpRight,Star,Download,Copy,X,Plus,Minus,Radio,ChevronDown,PanelLeft,TriangleAlert,Check,Filter} from 'lucide-react'
import './terminal.css'
const names='综合驾驶舱 统一机会中心 市场全景 妖币猎手 BTC/ETH顶底猎手 B01/T01吸收模型 巨鲸排行榜 巨鲸实时交易 巨鲸钱包研究 WCI研究 资金流向 策略管理 历史回测 模拟交易 绩效分析 风险管理 消息中心 数据质量 服务管理 日志中心 版本与备份 行情数据中心 信号诊断中心 采集与恢复'.split(' ')
const icons=[LayoutDashboard,Crosshair,Globe,Flame,ChartCandlestick,Layers,Medal,Activity,Wallet,ScanSearch,ArrowLeftRight,SlidersHorizontal,History,FlaskConical,ChartNoAxesCombined,Shield,Bell,Database,Server,Terminal,GitBranch,Radio,Filter,Activity]
const periods={'1m':60,'5m':300,'15m':900,'30m':1800,'1h':3600,'4h':14400,'1d':86400,'1w':604800}
const groups={0:'市场监控',6:'巨鲸情报',11:'策略与风控',16:'系统运营'}
const origin={3:'8000/',5:'8057/',6:'8057/absorption',7:'8794/',8:'8794/signals',9:'8794/wallet',10:'8057/wci',13:'8000/backtest',14:'8794/lab',19:'8766/health'}
const labels={info:'参考事件',HEALTHY:'正常',WARMING_UP:'预热',IDLE:'待命',DEGRADED:'降级',FAILED:'故障',BLOCKED:'阻断',DISABLED:'停用',ARCHIVED:'归档',green:'正常',yellow:'降级',gray:'未启动',red:'故障',purple:'历史',long:'多头候选',short:'空头候选',invalid:'信号失效',wait:'等待确认',bad:'数据异常'}
const fmt=(n,d=2)=>n==null||!Number.isFinite(+n)?'—':Number(n).toLocaleString('en-US',{minimumFractionDigits:d,maximumFractionDigits:d})
const price=n=>fmt(n,n<1?6:n<100?4:2)
const pct=(n,d=2)=>n==null?'—':fmt(n*100,d)+'%'
const signed=n=>n==null?'—':(n>0?'+':'')+pct(n)
const big=n=>n==null?'—':Math.abs(n)>1e6?fmt(n/1e6)+'M':Math.abs(n)>1e3?fmt(n/1e3,1)+'K':fmt(n)
const stamp=v=>v==null||!Number.isFinite(+new Date(v))?'—':new Date(+new Date(v)+28800000).toISOString().slice(0,19).replace('T',' ')
const clock=v=>stamp(v).slice(-8)
const short=v=>stamp(v).slice(5)||'—'
const age=(v,n=Date.now())=>{if(!v)return '—';let s=Math.floor((n-new Date(v))/1000);return s< -5?'时钟异常':s<60?Math.max(s,0)+'s':s<3600?Math.floor(s/60)+'m':s<86400?Math.floor(s/3600)+'h':Math.floor(s/86400)+'d'}
const tone=x=>x>0?'up':x<0?'dn':'muted'
const mask=s=>s?.length>18?s.slice(0,7)+'…'+s.slice(-5):s||'—'
const badge=k=><span className={'badge '+({HEALTHY:'green',WARMING_UP:'yellow',DEGRADED:'yellow',IDLE:'gray',DISABLED:'gray',ARCHIVED:'purple',BLOCKED:'red',FAILED:'red',info:'gray'}[k]||k)}><i/>{labels[k]||k}</span>
const gain=n=><span className={tone(n)}>{signed(n)}</span>
function saved(k,v){let [x,set]=state(()=>{try{return JSON.parse(localStorage.getItem('cc3.'+k))??v}catch{return v}})
 return [x,y=>{set(y);localStorage.setItem('cc3.'+k,JSON.stringify(y))}]}
function download(filename,data,type='application/json'){
 const url=URL.createObjectURL(new Blob([data],{type}));const a=document.createElement('a');a.href=url;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),2000)
}
function csv(name,rows){
 let fields=[...new Set(rows.flatMap(r=>Object.keys(r)))]
 const escape=x=>{let s=x==null?'':typeof x=='object'?JSON.stringify(x):String(x);if(typeof x==='string'&&/^\s*[+@=\-]/.test(s))s="'"+s;return '"'+s.replaceAll('"','""')+'"'}
 download(name+'.csv','\ufeff'+[fields,...rows.map(r=>fields.map(k=>r[k]))].map(r=>r.map(escape).join(',')).join('\r\n'),'text/csv;charset=utf-8')
}
async function get(path){let r=await fetch(path,{signal:AbortSignal.timeout(14000)});if(!r.ok)throw Error('HTTP '+r.status);return r.json()}
function Panel({title,children,extra,to,sub,cls=''}){return <section className={cls}><div className="ph"><strong>{title}</strong>{sub&&<small>{sub}</small>}<div className="sp"/>{extra}{to&&<a className="more" href={'#'+to} aria-label={'打开'+title}>详情<ChevronRight size={13}/></a>}</div>{children}</section>}
function SearchBox({q,set,placeholder='搜索币种、名称或地址'}){return <label className="search"><Search size={15}/><input value={q} placeholder={placeholder} onChange={e=>set(e.target.value)}/>{q&&<button aria-label="清空" onClick={()=>set('')}><X size={14}/></button>}</label>}
function Select({name,value,set,list}){return <select aria-label={name} value={value} onChange={e=>set(e.target.value)}><option value="">{name}</option>{list.map(v=><option key={v[0]} value={v[0]}>{v[1]}</option>)}</select>}
function Empty({text}){return <div className="empty">{text||'等待数据'}</div>}
let show,go,notify
function Table({id,rows=[],cols,limit=200,empty,action=show,buttons,small=false}){
 const [sort,set]=saved('sort'+id,[]),[n,more]=state(limit)
 const data=useMemo(()=>{let [k,dir]=sort;if(!k)return rows;return [...rows].sort((a,b)=>a[k]==null?(b[k]==null?0:1):b[k]==null?-1:dir*(typeof a[k]=='number'?a[k]-b[k]:String(a[k]).localeCompare(String(b[k]),'zh',{numeric:true})))},[rows,sort[0],sort[1]])
 return <div className={'table '+(small?'small':'')}><table data-id={id}><thead><tr>{cols.map(([k,title])=><th key={k} onClick={()=>set([k,sort[0]==k?-sort[1]:-1])}>{title} <span>{sort[0]==k?(sort[1]>0?'↑':'↓'):'↕'}</span></th>)}{buttons&&<th>操作</th>}</tr></thead><tbody>{data.slice(0,n).map((r,i)=><tr key={i} onClick={()=>action(r)}>{cols.map(([k,t,f])=><td key={k}>{f?f(r[k],r):r[k]??'—'}</td>)}{buttons&&<td onClick={e=>e.stopPropagation()}>{buttons(r)}</td>}</tr>)}</tbody></table>{!data.length&&<Empty text={empty}/>}{data.length>n&&!small&&<button className="load" onClick={()=>more(n+200)}>继续显示 · {n} / {rows.length}</button>}</div>
}
function Spark({bars}){let a=bars.slice(-55).map(v=>v.close),min=Math.min(...a),max=Math.max(...a)
 return <svg className="spark" viewBox="0 0 120 36" preserveAspectRatio="none"><polyline points={a.map((v,i)=>[i*120/(a.length-1||1),32-28*(v-min)/(max-min||1)].join(',')).join(' ')} stroke="currentColor" strokeWidth="1.7" fill="none"/></svg>}
function Candles({bars,tf}){
 const [count,set]=state(78),[idx,hover]=state(null),[off,move]=state(0),ref=useRef(null)
 let end=bars.length-off,a=bars.slice(Math.max(end-count,0),end)
 if(!a.length)return <Empty text="无可用 K 线"/>
 let hi=Math.max(...a.map(r=>r.high)),lo=Math.min(...a.map(r=>r.low)),vmax=Math.max(...a.map(r=>r.volume)),span=(hi-lo)||1
 let x=i=>(i+.5)*900/a.length,y=n=>14+202*(hi-n)/span,c=a[idx]||a.at(-1),color=v=>v.close>=v.open?'#20c9a0':'#fa6377'
 let gaps=a.filter((v,i)=>i&&v.time!==a[i-1].end).length
 return <div className="plot"><div className="legend"><span>{short(c.time)}</span>{[['开',c.open],['高',c.high],['低',c.low],['收',c.close],['量',c.volume]].map(([k,v])=><span key={k}>{k} <b style={{color:color(c)}}>{k=='量'?big(v):price(v)}</b></span>)}{gaps>0&&<em>断点 {gaps}</em>}</div>
 <svg data-chart="ohlc" viewBox="0 0 990 300" preserveAspectRatio="none" onPointerMove={e=>{let b=e.currentTarget.getBoundingClientRect();let i=Math.floor((e.clientX-b.left)/b.width*990/900*a.length);hover(Math.max(0,Math.min(i,a.length-1)))}} onPointerLeave={()=>hover(null)} onWheel={e=>{set(Math.max(24,Math.min(160,count+Math.sign(e.deltaY)*8)))}}>
 {[0,1,2,3,4].map(i=><g key={i}><path d={'M0 '+(14+i*50.5)+'h900'} stroke="#233041" strokeDasharray="3 3"/><text x="912" y={18+i*50.5}>{hi<10?(hi-span*i/4).toPrecision(5):fmt(hi-span*i/4,1)}</text></g>)}
 {a.map((v,i)=>{let w=570/a.length;return <g key={i}>{i%Math.ceil(a.length/6)==0&&<><path d={'M'+x(i)+' 0v274'} stroke="#1b2736"/><text x={Math.max(3,x(i)-18)} y="294">{periods[tf]>=3600?short(v.time).slice(0,5):clock(v.time).slice(0,5)}</text></>}{i>0&&a[i-1].end!==v.time&&<line x1={x(i)-w*.8} x2={x(i)-w*.8} y1={0} y2={268} stroke="#ffa646" strokeDasharray="3 5"/>}<path d={'M'+x(i)+' '+y(v.high)+'V'+y(v.low)} stroke={color(v)} strokeWidth="1.3"/><rect x={x(i)-w/2} y={y(Math.max(v.open,v.close))} width={w} height={Math.max(1.4,Math.abs(y(v.open)-y(v.close)))} fill={color(v)}/><rect x={x(i)-w/2} y={274-v.volume/(vmax||1)*43} width={w} height={v.volume/(vmax||1)*43} fill={color(v)} opacity=".5"/></g>})}
 <path d={'M0 '+y(c.close)+'h910'} stroke={color(c)} strokeDasharray="5 4"/><rect x="903" y={y(c.close)-10} width="86" height="21" fill={color(c)} rx="2"/><text x="946" y={y(c.close)+4} textAnchor="middle" style={{fill:'#061510',fontWeight:700}}>{price(c.close)}</text>
 {a[idx]&&<path data-crosshair="yes" d={'M'+x(idx)+' 0V274'} stroke="#aabbcc" strokeDasharray="4 3"/>}</svg>
 <div className="tools"><button title="向前查看" disabled={end<=count} onClick={()=>move(Math.min(bars.length-count,off+16))}>‹</button><button title="放大" disabled={count<=24} onClick={()=>set(Math.max(24,count-12))}><Plus size={13}/></button><button title="缩小" disabled={count>=160} onClick={()=>set(Math.min(160,count+12))}><Minus size={13}/></button><button title="回到最新" onClick={()=>{move(0);set(78)}}>最新</button></div></div>
}
function Coin({symbol}){return <span className={'coin '+symbol}>{symbol=='BTC'?'₿':'♦'}</span>}
function MarketChart({d,symbol,setSymbol,tf,setTf,large}){
 const [result,put]=state({}),key=symbol+tf
 effect(()=>{let live=true;get('/api/v3/bars?symbol='+symbol+'USDT&interval='+tf).then(a=>live&&put({key,a})).catch(()=>live&&put({key,err:true}));return()=>{live=false}},[key,d.at])
 let a=result.key==key?result.a:null,last=a?.at(-1)
 return <section className={'chart '+(large?'large':'')}><div className="ph"><div className="tabs">{['BTC','ETH'].map(x=><button key={x} className={x==symbol?'on':''} onClick={()=>setSymbol(x)}>{x}</button>)}</div><small>OKX 现货</small><div className="sp"/><div className="tabs times">{Object.keys(periods).map(v=><button key={v} className={tf==v?'on':''} onClick={()=>setTf(v)}>{v}</button>)}</div>{!large&&<a href="#5" aria-label="展开顶底图"><ArrowUpRight size={16}/></a>}</div>
 {a?<Candles bars={a} tf={tf} key={key}/>:<Empty text={result.key==key?'行情离线或数据异常':'读取 K 线…'}/>}
 <footer>{symbol}/USDT · {tf} · {last?.confirmed?'已收盘':'最近快照'}<span>接收 {short(last?.received)}　延迟 {age(last?.received)}</span></footer></section>
}
function Matrix({d,choose}){return <Panel title="多周期矩阵" sub="OKX 现货" to={5}><div className="matrix"><div className="mathead"><span>周期</span><span>BTC · RSI</span><span>ETH · RSI</span></div>{Object.entries(periods).map(([tf,t])=><div key={tf}><b>{tf}</b>{['BTC','ETH'].map(s=>{let v=d.matrix?.find(x=>x.interval==tf&&x.symbol==s+'USDT'),lag=!v||Date.now()-v.available_at>(t+180)*1000,rs=v?.rsi
return <button key={s} title={stamp(v?.available_at)+' · RSI 分项，非正式触发'} className={lag||rs==null?'dim':rs>55?'bull':rs<45?'bear':'neutral'} onClick={()=>choose(s,tf)}>{lag||rs==null?'—':fmt(rs,1)} <span>{lag?'延迟':rs==null?'缺失':rs>55?'偏强':rs<45?'偏弱':'中性'}</span></button>})}</div>)}</div><footer>RSI 强弱 55 / 45 · 仅供观察<span>非正式信号</span></footer></Panel>}
const detailNames={signal_id:'信号 ID',symbol:'币种',source:'来源',strategy_id:'策略',strategy_version:'版本',signal_time:'信号时间',received_at:'接收时间',price:'价格',direction:'方向',status:'状态',timeframe:'周期',invalid_reason:'原因',confidence:'置信度',data_quality:'质量',source_event_id:'源事件 ID',evidence:'原始依据',address:'钱包地址',name:'名称',expires:'失效时间',last_success_at:'最近成功',last_error:'最近异常',database_paths:'数据库路径',tasks:'采集心跳',dependencies:'依赖项'}
function Detail({obj}){return <div className="details">{Object.entries(obj).map(([k,v])=><div key={k}><small>{detailNames[k]||k}</small>{typeof v==='object'&&v?<pre>{JSON.stringify(v,null,2)}</pre>:<b>{v==null?'—':typeof v=='number'&&v>1e12&&v<3e12?stamp(v):labels[v]||String(v)}</b>}</div>)}</div>}

function App(){
 const [d,data]=state({}),[q,quality]=state({}),[page,pageSet]=state(Math.min(24,Math.max(1,+location.hash.slice(1)||1))),[now,tick]=state(Date.now()),[compact,fold]=saved('fold',false),[mobile,menu]=state(false)
 const [symbol,setSymbol]=saved('symbol','BTC'),[tf,setTf]=saved('tf','15m'),[filters,change]=saved('filters',{}),[stars,star]=saved('stars',[]),[freq,rate]=saved('rate',30),[busy,spin]=state(false),[err,error]=state(''),[dlg,dialog]=state(null),[msg,say]=state(''),[find,query]=state(''),[logs,setLogs]=state([])
 const lock=useRef(false),body=useRef(),timeout=useRef()
 go=i=>{location.hash=i;menu(false);dialog(null)}
 show=(obj,title)=>dialog({obj,title:typeof title==='string'?title:'数据详情'})
 notify=v=>{say(v);clearTimeout(timeout.current);timeout.current=setTimeout(()=>say(''),2500)}
 const refresh=async(manual=false)=>{if(lock.current)return;lock.current=true;spin(true)
 try{let v=await get(manual?'/api/v3/refresh':'/api/v3/snapshot');data({...v,displayed:Date.now()});error('');if(manual)notify('已刷新 · '+clock(v.at))}
 catch{error('聚合服务离线，暂停候选显示。保留上次快照。')}
 finally{lock.current=false;spin(false)}
 }
 effect(()=>{refresh();let id=setInterval(()=>tick(Date.now()),1000);let hash=()=>{pageSet(Math.min(24,Math.max(1,+location.hash.slice(1)||1)));menu(false);dialog(null)}
 addEventListener('hashchange',hash);let keys=e=>{if(e.key=='Escape'){dialog(null);menu(false)}if(e.key=='/'&&e.target.tagName!='INPUT'){e.preventDefault();dialog('search')}}
 addEventListener('keydown',keys);return()=>{clearInterval(id);removeEventListener('hashchange',hash);removeEventListener('keydown',keys)}},[])
 effect(()=>{if(!freq)return;let h=setInterval(()=>refresh(),freq*1000);return()=>clearInterval(h)},[freq])
 effect(()=>{if(page==18||page==24)get('/api/v3/quality').then(quality).catch(()=>quality({error:'检查超时',rows:[]}));if(page==20||page==17)get('/api/logs').then(setLogs).catch(()=>setLogs([]))},[page,d.at])
 effect(()=>{if(body.current&&d.at)body.current.scrollTop=+(sessionStorage.getItem('pos'+page)||0)},[page,!!d.at])
 const f=filters[page]||{},set=(k,v)=>change({...filters,[page]:{...f,[k]:v}})
 let mods=d.modules||[],online=mods.filter(r=>r.processes?.length&&r.http!==false).length,issues=mods.filter(r=>['red','yellow'].includes(r.status)),offline=mods.filter(r=>r.enabled&&r.status=='gray'),delayed=err||now-d.at>90000
 let whales=d.whale||{},wallets=(d.lab?.rows||[]).map(r=>({...r,positions:whales.positions?.[r.i],hold:whales.positions?.[r.i]?.length})),events=(whales.events||[]).map(r=>({...r,at:r.t*1000,wallet:wallets.find(w=>w.i===r.i)?.name})).sort((a,b)=>b.at-a.at)
 let positions=Object.values(whales.positions||{}).flat(),long=positions.filter(x=>x.quantity>0).length,shorts=positions.length-long
 let signals=(d.signals||[]).map(r=>r.expires&&now>r.expires?{...r,status:'invalid',invalid_reason:r.invalid_reason||'信号已过期'}:delayed?{...r,status:'bad',invalid_reason:'快照已过期'}:r)
 let norm=s=>s.replace(/[-/]?USDT(-SWAP)?$/,'')
 let conflict=r=>signals.filter(x=>x.signal_id!=r.signal_id&&norm(x.symbol)==norm(r.symbol)&&['多','空'].includes(x.direction)&&['多','空'].includes(r.direction)&&x.direction!=r.direction&&Math.abs(x.signal_time-r.signal_time)<=900000&&!['bad','invalid'].includes(x.status)&&!['bad','invalid'].includes(r.status))
 let active=signals.filter(r=>['long','short'].includes(r.status)),recent=signals.filter(r=>r.status=='wait'),model=signals.filter(r=>r.strategy_id.startsWith('CESH-'))
 let bars=d[symbol+'USDT'],latest=bars?.at(-1),liveTime=Math.max(...['BTCUSDT','ETHUSDT'].map(s=>d[s]?.at(-1)?.received||0))||null
 let errors=Object.entries(d.errors||{}).map(([a,b])=>({module:a,event:b,at:d.at})),notes=[...errors,...[...issues,...offline].map(r=>({module:r.module_id,event:r.last_error||'未启动',at:d.at,status:r.status})),...(d.ops||[]).filter(r=>r.event)]
 let cols=[['symbol','币种'],['direction','方向',v=><b className={v=='多'?'up':v=='空'?'dn':''}>{v}</b>],['strategy_id','策略'],['status','状态',badge],['price','价格',price],['signal_time','信号时间',short]]
 let wc=[['name','钱包'],['address','地址',mask],['group','分组'],['ws','钱包分'],['hold','持仓数'],['pnl','历史盈亏',big],['dd','回撤',pct1],['tier','模拟等级']]
 function pct1(x){return pct(x)}
 let ec=[['c','币种'],['op','动作',v=><b className={v.includes('多')?'up':v.includes('空')?'dn':''}>{v}</b>],['usd','变动 USD',big],['px','价格',price],['at','时间',clock],['tag','判定'],['wallet','钱包']]
 let mc=[['symbol','合约'],['price','价格',price],['change','1h 价差',gain],['oi_change','OI 变化',gain],['vol_1h','成交额',big],['funding','资金费',v=>pct(v,4)],['ex','来源'],['at','快照',short]]
 let sc=[['source','来源'],['ok','成功'],['attempts','请求'],['last','最新成功',short],['failed','最近错误',short],['error','错误类型']]
 const match=(r,s=f.q)=>!s||JSON.stringify(r).toLowerCase().includes(s.toLowerCase())
 const search=<SearchBox q={f.q||''} set={v=>set('q',v)}/>
 const list=(title,rows,columns,id,subtitle='',empty='等待数据',extra=null,action=show)=><Panel key={id} title={title} sub={subtitle} extra={extra}><Table id={id} rows={(rows||[]).filter(r=>match(r))} cols={columns} empty={f.q?'没有匹配结果':empty} action={action}/></Panel>
 const mini=(title,rows,columns,id,to,sub,empty,limit=5)=><Panel title={title} sub={sub} to={to}><Table id={id} rows={rows} cols={columns} limit={limit} small empty={empty}/></Panel>
 const choose=(s,t)=>{setSymbol(s);setTf(t);go(5)}
 const chart=<MarketChart {...{d,symbol,setSymbol,tf,setTf}} large={page==5}/>,matrix=<Matrix d={d} choose={choose}/>
 const metric=(title,value,sub,to,content=null)=><a className="metric" href={'#'+to}><div><small>{title}</small><strong>{value}</strong><small>{sub}</small></div>{content}</a>
 const coins=['BTC','ETH'].map(s=>{let data=d[s+'USDT']||[],last=data.at(-1),first=data.find(x=>x.time===last.time-3600000),diff=first?last.close/first.close-1:null
 return <button key={s} className={'metric '+(s==symbol?'chosen':'')} onClick={()=>{if(symbol===s)go(5);else setSymbol(s)}}><div><small><Coin symbol={s}/> <b>{s}</b> / USDT　·　OKX 现货</small><strong>{price(last?.close)}</strong><small>{gain(diff)}　1h　{age(last?.received,now)} {last&&now-last.time>240000&&<em>滞后</em>}</small></div><div className={tone(diff)}><Spark bars={data}/></div></button>})
 const distribution=metric('巨鲸持仓方向',positions.length?<><b className="up">{long} 多</b>　<b className="dn">{shorts} 空</b></>:'—','Hyperliquid · '+age(whales.at,now),9,positions.length?<div className="ring" style={{'--p':long/positions.length*100+'%'}}><b>{positions.length}</b></div>:null)
 const strip=<div className="strip">{coins}{distribution}{metric('模拟账户净值','—','回撤 —　·　账户账本未接入',14)}{metric('信号候选',d.signals?<><b className="up">{active.filter(x=>x.status=='long').length} 多</b>　<b className="dn">{active.filter(x=>x.status=='short').length} 空</b></>:'—',recent.length+' 条等待确认 · 查看全部',2)}</div>
 const serviceList=<div className="serviceList">{mods.filter(r=>r.enabled&&r.owner==r.module_id).map(r=><button key={r.module_id} onClick={()=>show(r)}>{badge(r.business||r.status)}<span>{r.name}</span><small>{r.port||'后台'}</small></button>)}</div>
 let moves=d.movers||[],models=d.models||[],paper=d.lab||{},sources=d.sources||[],orders=(paper.tests||[]).map(r=>({...r,at:r.t*1000}))
 const stats=[['delay','延迟 s'],['n','已结样本'],['w','历史胜率',pct1],['avg','均值',gain],['missing','缺报价']]
 const noteCols=[['module','模块'],['event','事件'],['at','检查时间',clock]]
 function content(){
 switch(page){
 case 1:return <>{strip}<div className="grid mainchart">{chart}{matrix}</div>
 <div className="grid split">{mini('统一机会中心',[...active,...recent,...signals.filter(r=>r.status=='bad')],cols,'homeSignals',2,'候选优先 · 查看依据','暂无有效候选')}{mini('巨鲸动态',events,ec.slice(0,5),'homeEvents',8,'Hyperliquid · '+age(whales.at),'暂无近期变动')}</div>
 <div className="grid split">{mini('妖币异动',moves,mc.slice(0,5),'homeMoves',4,'永续 · '+short(moves[0]?.at),'等待公开快照')}{mini('吸收模型 · 历史',model,[cols[0],cols[2],cols[4],cols[5]],'homeModel',6,'Binance · 回放','研究服务离线')}</div>
 <div className="grid split">{mini('数据源健康',sources,sc.slice(0,4),'homeSource',18,'24h','等待采集',10)}<Panel title="服务健康" to={19}>{serviceList}</Panel></div>{mini('重要异常与最近事件',notes,noteCols,'homeNotes',17,'本机','暂无记录')}</>
 case 2:{
 let x=signals.filter(r=>(!f.q||r.symbol.toLowerCase().includes(f.q.trim().toLowerCase()))&&(!f.dir||r.direction==f.dir)&&(!f.status||r.status==f.status)&&(!f.source||r.source==f.source)&&(!f.strategy||r.strategy_id==f.strategy)&&(!f.hour||now-r.signal_time<=+f.hour*3600000)&&(!f.star||stars.includes(r.signal_id))&&(!f.cross||conflict(r).length))
 let choices=k=>[...new Set(signals.map(r=>r[k]))].map(v=>[v,v])
 return <><div className="bar">{search}{[['dir','全部方向',choices('direction')],['hour','全部时间',[['1','近 1 小时'],['24','近 24 小时'],['168','近 7 天']]],['strategy','全部策略',choices('strategy_id')],['source','全部来源',choices('source')],['status','全部状态',['long','short','wait','invalid','bad','info'].map(k=>[k,labels[k]])]].map(([k,n,a])=><Select key={k} name={n} value={f[k]||''} set={v=>set(k,v)} list={a}/>)}
 <button className={f.star?'on':''} onClick={()=>set('star',!f.star)}><Star size={14}/>已收藏</button><button className={f.cross?'on':''} onClick={()=>set('cross',!f.cross)}>方向冲突</button><button onClick={()=>change({...filters,2:{}})}>重置</button><button disabled={!x.length} onClick={()=>csv('CESH-signals',x)}><Download size={14}/>导出 CSV</button></div>
 <Panel title="信号流" sub={x.length+' 条 · 同币种 15 分钟反向提示，来源与市场独立'}><Table id="signals" rows={x} cols={[...cols,['waiting_duration','等待时长',(_,r)=>r.status=='wait'?age(r.created_at,now):'—'],['waiting_reason','等待条件'],['missing_data','缺失输入'],['next_check_time','预计复核',clock],['expires','失效时间',short],['source','数据源'],['timeframe','周期'],['data_quality','质量']]} empty="无匹配信号" action={r=>show({...r,相互冲突:conflict(r)},'信号依据')} buttons={r=><button title="收藏信号" onClick={()=>star(stars.includes(r.signal_id)?stars.filter(v=>v!=r.signal_id):[...stars,r.signal_id])}><Star size={15} fill={stars.includes(r.signal_id)?'#e7b757':'none'}/></button>}/></Panel></>}
 case 3:return <>{strip}{matrix}{list('核心历史行情',d.pro,[['source','来源'],['market_id','独立市场'],['records','观察数'],['first_utc_us','开始',v=>stamp(v/1000)],['last_utc_us','结束',v=>stamp(v/1000)]],'pro','8000 · 行情覆盖','量化终端离线')}</>
 case 4:return <><Alpha ui={{Panel,Table,SearchBox,Select,Candles,csv,get,stamp,saved,show}}/><Panel title="市场采集" sub="小时快照与正式扫描分开统计"><Table id="hunters" rows={d.hunters||[]} cols={[['market','市场'],['samples','小时快照 / 池'],['valid','基础有效'],['scanned','策略扫描'],['coverage','策略覆盖'],['reason','原因'],['last','末次策略',stamp],['next','下次策略',stamp]]}/></Panel>{list('永续合约异动',moves,mc,'movers','market.db · 连续小时快照变化，非策略触发 · '+age(moves[0]?.at),'等待行情',search)}</>
 case 5:return <>{strip}<div className="grid mainchart">{chart}{matrix}</div>{list('形态识别记录',signals.filter(r=>r.strategy_id.startsWith('顶底')&&r.symbol==symbol+'USDT'),cols,'tb','OKX 现货 · 独立 15m 观察窗口')}</>
 case 6:return <><Panel title="实时预热 · Binance USD-M" sub="只使用同步已收线分钟柱 · 点击查看输入与条件"><Table id="warmup" rows={d.warmup?.runtime||[]} cols={[['strategy','策略'],['symbol','标的'],['synchronized_bars','同步进度',(n,r)=><><progress style={{accentColor:'#34dfb4',width:82}} max={r.required_bars} value={n}/> {n??'—'}/{r.required_bars}</>],['continuous_bars','连续'],['available_bars','有效'],['missing_bars','还缺'],['last_closed_bar','末次收线',short],['last_evaluation_time','本轮计算',short],['next_evaluation_time','预计检查',clock],['state','状态'],['reason','结果 / 原因']]}/></Panel>{list('样本外研究结果',models.map(r=>({...r,...r.horizons?.['60']})),[['model','模型'],['symbol','币种'],['holdout','样本外'],['positive_rate','60m 正收益率',pct1],['mean_return','均值',gain],['max_drawdown','历史回撤',pct1]],'model','Binance 永续 · 历史数据')}{list('历史信号时间线',model,cols,'modelEvents','回放入场价，非当前候选')}</>
 case 7:return list('钱包研究排名',[...wallets].sort((a,b)=>(b.ws??-1)-(a.ws??-1)),wc,'rank','Lab · WS 钱包分，非盈利概率','研究服务离线',search)
 case 8:return list('巨鲸仓位变化',events,ec,'whale','持仓快照差异，非逐笔成交 · '+short(whales.at),'等待仓位变化',search)
 case 9:return <><div className="grid wallet">{distribution}{metric('扫描钱包',whales.positions?Object.keys(whales.positions).length:'—','有效快照 · '+short(whales.at),8)}{metric('当前模拟持仓',paper.counts?.['持有']??'—','延迟 300 秒 · 进入实验室',14)}</div>
 <Panel title="钱包研究台" sub="Hyperliquid · 点击行展开完整持仓" extra={search}><Table id="wallets" rows={wallets.filter(r=>match(r))} cols={wc} empty="没有匹配钱包" action={r=>show({...r,历史表现:d.history?.find(h=>h.i==r.i)},'钱包持仓与研究')}/></Panel></>
 case 10:return list('WCI 研究库',d.wci,[['name','标签'],['address','钱包',mask],['study_group','分组'],['priority','优先'],['fills','已记录成交'],['last_fill','最新成交',stamp],['received','最后接收',stamp]],'wci','独立历史库 · 按需更新','未接入',search)
 case 11:return <>{list('永续资金与持仓观察',['BTCUSDT','ETHUSDT'].map(s=>({symbol:s,...d[s+'oi']?.at(-1),rate:d[s+'funding']?.at(-1)?.rate,settlement:d[s+'funding']?.at(-1)?.settlement})),[['symbol','标的'],['contracts','张数',big],['usd_notional','名义值 USD',big],['rate','资金费率',v=>pct(v,5)],['source_time','持仓时间',stamp],['settlement','结算时间',stamp]],'flow','OKX 永续 · 非资金净流入')}{list('巨鲸增减仓',events,ec,'flowWhale','Hyperliquid · 跨币种不合并')}</>
 case 12:return list('策略目录',[...new Set(signals.map(v=>v.strategy_id))].map(k=>{let a=signals.filter(x=>x.strategy_id==k);return {...a[0],events:a.length}}),[['strategy_id','策略'],['strategy_version','版本'],['source','数据源'],['events','本次载入'],['signal_time','最近信号',stamp],['status','最近状态',badge]],'strategy','只读研究 · 不启停实盘')
 case 13:return list('巨鲸历史回测',d.history,[['name','钱包'],['address','地址',mask],['days','天数',v=>fmt(v,1)],['n','交易数'],['win','历史胜率',pct1],['avg','平均净收益',gain],['dd','最大回撤',pct1],['at','计算时间',stamp]],'history','延迟 5 分钟 / 持有 60 分钟','未生成报告',search)
 case 14:return <>{list('纸面成交概况',paper.stats,stats,'summary','Lab 模拟 · 账户净值未接入')}{list('模拟订单',orders,[['id','事件'],['sym','标的'],['op','动作'],['delay','延迟 s'],['status','状态'],['px','入场价',price],['exit','出场价',price],['ret','模拟收益',gain],['at','信号时间',stamp]],'orders','最近 300 条','暂未产生模拟订单',search)}</>
 case 15:return <>{list('纸面策略分组绩效',paper.stats,stats,'perf','仅已结记录 · 无统一账户曲线')}{list('钱包模拟评分',wallets,[...wc.slice(0,3),['n','模拟样本'],['w','模拟胜率',pct1],['avg','平均收益',gain],['score','模拟分'],['why','依据']],'grades','模拟研究 · 非收益承诺','未接入',search)}</>
 case 16:return <>{list('持仓风险观察',wallets.filter(x=>x.hold).sort((a,b)=>(b.dd??0)-(a.dd??0)),wc,'risk','钱包历史回撤占平均资本比例 · 组合净值与风险限额未接入','无持仓快照',search)}{list('被阻断的信号',signals.filter(x=>x.status=='bad'),[...cols,['invalid_reason','阻断原因']],'bad')}</>
 case 17:return list('异常与通知',notes,noteCols,'messages','含最近检查时间与进程事件','暂无异常',search)
 case 18:return <>{d.alpha&&<Panel title="Alpha · 最新批次" sub={stamp(d.alpha.cut)+" · "+d.alpha.status+" · 已计算标的 "+d.alpha.calculated+"/"+d.alpha.total} to={4}/>}{list('上游采集 · 24h',sources,sc,'sources','独立来源 · 失败不回填')}{list('数据库质量',q.rows,[['name','数据库'],['role','角色'],['table','核心表'],['status','健康',badge],['records','记录数',x=>fmt(x,0)],['missing','缺口候选'],['duplicates','重复候选'],['last','最新',short],['delay','延迟',(_,r)=>age(r.last)],['plan','预期'],['actual','实际间隔 s'],['bytes','MB',v=>v==null?'—':fmt(v/1048576)],['first','最早',short],['success','末成功',short],['error','末异常'],['source','来源'],['path','路径']],'quality','13 库 · '+short(q.at)+' · 实际为最近 100 个不同时间戳间隔中位数',q.error||'只读检查中…',search)}
 {list('逐序列缺口',q.gaps,[['series','交易所 / 标的'],['step','粒度秒'],['start','开始',stamp],['stop','结束',stamp],['missing','缺失槽'],['reason','判定']],'gaps','候选不等同应补数量','等待核验',<button disabled={!q.gaps?.length} onClick={()=>csv('CESH-gaps',q.gaps)}>导出缺口</button>)}</>
 case 19:return <><Panel title="资源 · PID 去重" sub={'逻辑处理器 '+d.resources?.logical+'　整机 CPU '+d.resources?.system+'%　受管 '+d.resources?.unique+' 个进程 · 归一化 '+d.resources?.normalized+'%　RSS '+d.resources?.rss+' MB'}><Table id="pids" rows={[...new Map(mods.flatMap(r=>r.processes||[]).map(p=>[p.pid,p])).values()]} cols={[['pid','PID'],['cpu_pct','原始 CPU %'],['normalized','归一化 CPU %'],['rss_mb','RSS MB'],['shared','关联模块数']]}/></Panel>
 <Panel title="服务清单" sub="16 项资产 · 点击行查看数据库、依赖与异常" extra={<><button onClick={()=>refresh(true)}>刷新状态</button><button onClick={()=>download('CESH-diagnostics.json',JSON.stringify({at:d.at,modules:mods,sources,errors},null,2))}><Download size={14}/>导出诊断</button></>}><Table id="services" rows={mods.map(r=>({...r,dbstate:Object.keys(r.databases||{}).length?(Object.values(r.databases).every(v=>v.readable)?'可读':'异常'):'—',taskstate:typeof r.tasks=='object'&&r.tasks?Object.values(r.tasks).filter(Boolean).length+' 线程':r.tasks,pid:r.processes?.[0]?.pid,cpu:r.processes?.[0]?.cpu_pct,ram:r.processes?.[0]?.rss_mb,since:r.processes?.[0]?.since}))} cols={[['name','名称'],['business','业务',badge],['status','原检查',badge],['port','端口'],['pid','PID'],['since','运行时间',v=>age(v)],['shared','关联数',(_,r)=>r.processes?.[0]?.shared??'—'],['last_success_at','最近成功',short],['version','版本'],['dbstate','数据库'],['taskstate','心跳 / 任务'],['last_error','最近异常']]} buttons={r=>{let addr=r.port?'http://127.0.0.1:'+r.port+({wci:'/wci',B01:'/absorption',T01:'/absorption',paper:'/lab',history:'/wallet'}[r.module_id]||'/'):null
 return <div className="actions"><button onClick={()=>show({模块:r.name,状态:r.business,判断:r.reason,建议:r.action,原始检查:r.last_error,依赖:r.dependencies,数据:r.databases},'业务诊断')}>{['DEGRADED','BLOCKED','FAILED'].includes(r.business)?'降级原因':'状态说明'}</button>{addr&&<><a href={addr} target="_blank" rel="noreferrer" title="打开服务"><ArrowUpRight size={15}/></a><button title="复制访问地址" onClick={()=>navigator.clipboard.writeText(addr).then(()=>notify('地址已复制')).catch(()=>show({addr}))}><Copy size={14}/></button></>}<button title="查看日志" onClick={()=>{change({...filters,20:{q:r.module_id}});go(20)}}><Terminal size={14}/></button></div>}}/></Panel>
 <div data-snapshot={d.at} data-display={d.displayed}/><Panel title="时延拆分 · 毫秒" sub="核心行情 · 页面时间为快照解析完成时刻"><Table id="latency" rows={d.latency||[]} cols={[['name','来源'],['event','交易所事件',stamp],['received','本地收到',stamp],['written','记录时间',stamp],['network','事件至接收',(_,x)=>x.received-x.event],['write','接收至记录',(_,x)=>x.written-x.received],['build','记录至快照',(_,x)=>d.at-x.written],['display','快照至页面',()=>d.displayed-d.at],['e2e','事件至页面',(_,x)=>d.displayed-x.event]]}/></Panel></>
 case 20:return list('本机日志',[...notes,...logs.map(r=>({...r,module:['runtime','collector'].includes(r.module)?'core':r.module,event:r.message,at:r.at?Date.parse(r.at):null})),...(d.ops||[]).filter(r=>r.index!=null).map(r=>({...r,module:'soak',event:'稳定性心跳 #'+r.index}))].sort((a,b)=>b.at-a.at),[['at','北京时间',stamp],['module','模块'],['level','级别'],['event','内容']],'logs','只读 · 点击查看详情','该模块暂无日志',search)
 case 22:case 23:case 24:return <Hub key={page} {...{page,d,q,signals}}/>
 case 21:return <>{list('本地版本',d.versions,[['name','仓库'],['branch','分支'],['commit','当前提交']],'git','不自动推送')}{list('备份清单',d.backups,[['name','快照'],['files','文件数'],['size','总量',big],['check','清单校验']],'backups','清单校验不代表重新恢复成功','未发现受管清单')}{list('稳定性观察',(d.ops||[]).filter(r=>r.index!=null),[['index','序号'],['at','采样',stamp],['attempts','请求'],['success','成功率',pct1],['missing','任务延迟率',pct1],['duplicates','重复实例'],['cpu','CPU %'],['ram','内存 %']],'soak','每分钟 · 72 小时待验收')}</>
 default:return <Empty text="请选择菜单"/>}}

 const globalRows=[...names.map((name,i)=>({name,route:i+1})),...wallets,...mods,...moves,...signals].filter(r=>match(r,find)).slice(0,50)
 return <div className={'app '+(compact?'fold ':'')+(mobile?'mobile':'')}>
 <header><div className="brand"><svg width="30" height="30" viewBox="0 0 32 32"><path fill="#34dfb4" d="M2 10 16 2l13 7-6 4-7-4-8 5v6l8 5 7-4 6 3-13 8-14-8z"/><path fill="#9ddcff" d="m13 17 5-3 5 3-5 3z"/></svg><b>CESH</b><span>V3.0</span></div>
 <button className="menu" aria-label="折叠菜单" onClick={()=>innerWidth<=900?menu(!mobile):fold(!compact)}><PanelLeft size={17}/></button>
 <div className="topstats"><span>北京 <b>{clock(now)}</b></span><span>快照 <b>{clock(d.at)}</b></span><span>接收距今 <b className={now-liveTime>180000?'warn':'up'}>{age(liveTime,now)}</b></span><button onClick={()=>go(19)}><i className="up"/> 正常 {d.healthy??'—'}/{d.formal??'—'}　<em>需处理 {mods.filter(r=>['DEGRADED','FAILED','BLOCKED'].includes(r.business)).length}</em></button></div>
 <div className="sp"/><button className="global" aria-label="全局搜索" onClick={()=>{query('');dialog('search')}}><Search size={15}/><span>全局搜索</span><kbd>/</kbd></button>
 <button className="alarm" aria-label="通知" onClick={()=>go(17)}><Bell size={17}/>{notes.length>0&&<i/>}</button><button aria-label="手动刷新" disabled={busy} onClick={()=>refresh(true)}><RefreshCw size={17} className={busy?'spin':''}/></button><button aria-label="设置" onClick={()=>dialog('settings')}><Settings size={17}/></button></header>
 <nav>{names.map((name,i)=>{let Icon=icons[i];return <React.Fragment key={name}>{groups[i]&&<small>{groups[i]}</small>}<a href={'#'+(i+1)} title={name} aria-label={name} className={page==i+1?'active':''} onClick={()=>menu(false)}><Icon size={16}/><span>{name}</span>{i==16&&issues.length>0&&<em>{issues.length}</em>}</a></React.Fragment>})}<div className="safety"><Shield size={15}/><span>只读模式 · 本机</span></div></nav>
 {mobile&&<div className="screen" onClick={()=>menu(false)}/>}
 <main ref={body} onScroll={e=>sessionStorage.setItem('pos'+page,e.target.scrollTop)}>
 <div className="heading"><h1>{names[page-1]}</h1><small>{page==1?'多空交易情报与风险决策系统':'CESH / '+String(page).padStart(2,'0')}</small><div className="sp"/>{origin[page]&&<a href={'http://127.0.0.1:'+origin[page]} target="_blank" rel="noreferrer">原系统入口 <ArrowUpRight size={14}/></a>}<span className="mode"><Radio size={14}/> {freq?freq+'s 自动刷新':'手动模式'}</span></div>
 {(err||errors.length>0||offline.length>0||delayed)&&<div className="warning"><TriangleAlert size={15}/>{err||[...errors.map(r=>r.module+' · '+r.event),...offline.map(r=>r.module_id+' 离线')].join('　')||'快照过期'}</div>}
 {d.at?<Boundary key={page}>{content()}</Boundary>:<Empty text={err||'正在读取本机服务和行情…'}/>}
 <div className="end">CESH V3.0　/　Crypto Early Signal Hunter　 ·　北京时间 UTC+8　 ·　仅供研究与模拟　<a href="?legacy=1">旧版监控</a></div></main>
 {dlg&&<div className="shade" onMouseDown={e=>{if(e.target===e.currentTarget)dialog(null)}}><aside role="dialog"><div className="ph"><strong>{dlg=='search'?'全局搜索':dlg=='settings'?'终端设置':dlg.title}</strong><div className="sp"/><button aria-label="关闭" onClick={()=>dialog(null)}><X size={17}/></button></div>
 {dlg=='search'?<><SearchBox q={find} set={query} placeholder="菜单、钱包、币种、策略、服务"/>{globalRows.map((r,i)=><button className="hit" key={i} onClick={()=>r.route?go(r.route):show(r)}>{r.name||r.symbol} <small>{r.route?'前往页面':r.address?mask(r.address):r.source||r.strategy_id||r.ex}</small></button>)}{!globalRows.length&&<Empty text="无匹配结果"/>}</>:dlg=='settings'?<div className="settings"><label>自动刷新间隔 <select value={freq} onChange={e=>rate(+e.target.value)}>{[0,15,30,60].map(n=><option key={n} value={n}>{n?n+' 秒':'关闭'}</option>)}</select></label><p>显示时间 · 北京时间 UTC+8</p><p>收藏与页面筛选保存在本机浏览器。</p><p>本终端无账户连接和下单权限。</p></div>:<Detail obj={dlg.obj}/>}</aside></div>}
 {msg&&<div className="toast">{msg}</div>}</div>
}
class Boundary extends React.Component{
 state={failed:false}
 static getDerivedStateFromError(){return {failed:true}}
 render(){return this.state.failed?<Empty text="模块数据异常，切换菜单后重试"/>:this.props.children}
}
createRoot(document.getElementById('root')).render(<App/>)

function Hub({page,d,q,signals}){
 const [h,put]=state({}),[key,set]=state(''),[group,choose]=state(''),[detail,focus]=state(null),[loading,spin]=state(false)
 const reload=()=>{spin(true);get('/api/v3/hub').then(put).catch(()=>put({errors:{hub:'服务离线'}})).finally(()=>spin(false))}
 effect(()=>{reload()},[d.at])
 const ws=Object.entries(h.ws||{}).map(([name,w])=>({name,...w,status:!w.connected?'断开':Date.now()-w.last>35000?'延迟':w.subscribed<w.expected?'部分订阅':'在线'}))
 const matches=r=>JSON.stringify(r).toLowerCase().includes(key.toLowerCase())
 const panels=[],out=[]
 function add(title,id,rows,cols,sub=''){
  if(group&&group!=id)return
  const filtered=(rows||[]).filter(matches)
  out.push(...filtered.map(r=>({表:title,...r})))
  panels.push(<Panel key={id} title={title} sub={sub||filtered.length+' 条 · 点击查看详情'}><Table id={id} rows={filtered} cols={cols}/></Panel>)
 }
 const choices=page==22?[['streams','实时推送'],['matrix2','行情源'],['indicators','收线验证'],['health2','近24小时']]:page==23?[['stages','实时条件'],['reject','信号明细']]:[['progress','稳定性'],['queue','补采队列'],['faults','故障时间线'],['rank','完整率'],['holes','缺口']]
 if(page==22){
 add('实时推送 · WebSocket','streams',ws,[['name','通道'],['status','连接',v=><b className={v=='在线'?'up':'dn'}>{v}</b>],['subscribed','收到订阅'],['expected','目标'],['valid','有效消息'],['last','最近接收',stamp],['reconnects','重连'],['error','异常']])
 add('行情源状态矩阵','matrix2',h.events,[['exchange','交易所'],['market_type','市场'],['instrument_id','标的'],['kind','数据类型'],['timeframe','周期'],['source','来源'],['data_quality','质量',v=><span className={v=='HEALTHY'?'up':'dn'}>{v}</span>],['event_time','事件时间',stamp],['received_time','收到',stamp]])
 add('OKX 现货 · 闭合柱校验','indicators',h.analysis?.metrics,[['symbol','标的'],['interval','周期'],['end','收线',stamp],['continuous','连续柱'],...['rsi14','ema20','ema50','volume','volume_ratio'].map(k=>[k,k,v=>fmt(v,4)]),['valid','复算',v=>v?'通过':'待核']])
 add('源请求记录','health2',d.sources,[['source','来源'],['attempts','请求'],['ok','成功'],['last','成功时间',stamp],['failed','失败时间',stamp],['error','最近异常']])
 }
 if(page==23){
 const live=h.analysis?.runtime||[]
 add('策略运行 · Binance USD-M 已收线','stages',live,[['strategy','模型'],['symbol','币种'],['end','收线',stamp],['ran','计算',v=>v?'已运行':'暂停'],['available','有效高周期'],['reason','阻断或结果']])
 const cols=['观察标的','采集到达','连续完整','实际计算','量能','影线','扫回','多头','空头','等待','异常','失效']
 const groups=[...new Set([...live.map(r=>r.strategy),...signals.map(r=>r.strategy_id)])]
 const data=groups.map(name=>{
 let a=signals.filter(x=>x.strategy_id==name),b=live.filter(x=>x.strategy==name)
 let layers=[b.length?b:a.filter((x,i)=>i==a.findIndex(y=>y.symbol==x.symbol)),...[x=>x.end,x=>x.ran,x=>x.ran,x=>x.flags?.volume,x=>x.flags?.volume&&x.flags?.wick,x=>x.flags?.volume&&x.flags?.wick&&x.flags?.sweep_reclaim].map(f=>b.length?b.filter(f):null),...['long','short','wait','bad','invalid'].map(k=>a.filter(x=>x.status==k))]
 return {name,layers}
 }).filter(matches)
 if(!group){
 panels.unshift(<Panel key="flow" title="筛选漏斗" sub="点击数字下钻 · 前七列为实时观测，末五列为聚合事件（含历史） · — 无证据"><div className="table"><table data-id="flow"><thead><tr><th>策略</th>{cols.map(c=><th key={c}>{c}</th>)}</tr></thead><tbody>{data.map(({name,layers})=><tr key={name}><td>{name}</td>{layers.map((a,i)=><td key={i}>{a?<button onClick={()=>focus({name,title:cols[i],a})}>{a.length}</button>:'—'}</td>)}</tr>)}</tbody></table></div></Panel>)
 out.push(...data.map(({name,layers})=>Object.fromEntries([['策略',name],...cols.map((c,i)=>[c,layers[i]?.length])])))
 if(detail)panels.splice(1,0,<Panel key="drill" title={detail.name+' / '+detail.title} extra={<button onClick={()=>focus(null)}>收起明细</button>}><Table id="drill" rows={detail.a} cols={[['symbol','币种'],['status','状态'],['reason','原因',(_,x)=>x.reason||x.invalid_reason||x.data_quality]]} empty="此层没有记录"/></Panel>)
 }
 add('信号逐项诊断','reject',signals.map(({symbol,source,strategy_id,status,invalid_reason,data_quality,signal_time,signal_id})=>({symbol,source,strategy_id,status,reason:invalid_reason||data_quality,signal_time,signal_id})),[['strategy_id','策略'],['source','来源'],['symbol','标的'],['signal_time','时间',stamp],['status','状态',badge],['reason','依据']])
 }
 if(page==24){
 add('72 小时独立观察','progress',h.progress,[['start','开始',stamp],['last','心跳',stamp],['samples','样本'],['progress','进度 %'],['pid','PID'],['status','状态']])
 add('历史补采 · 隔离区','queue',h.queue,[['symbol','OKX 现货 1m'],['start','起点',stamp],['stop','终点',stamp],['verified','已验证'],['expected','计划'],['tries','尝试'],['state','状态'],['paused','暂停',v=>v?'是':'否'],['error','异常']],'仅本机 repair_queue.py 可计划、暂停或恢复')
 add('故障与恢复时间线','faults',[...(h.faults||[]),...(d.ops||[]).filter(x=>x.event),...(d.sources||[]).filter(x=>x.failed).map(x=>({source:x.source,at:x.failed,error:x.error}))].sort((a,b)=>b.at-a.at),[['at','时间',stamp],['source','模块',(_,x)=>x.source||x.module],['error','事件',(_,x)=>x.error||x.event]])
 add('历史完整率 · 观测窗口','rank',(q.jobs||[]).map(x=>({...x,ratio:1-x.missing/x.expected})).sort((a,b)=>a.ratio-b.ratio),[['series','序列'],['expected','理论'],['missing','空格'],['ratio','完整率',v=>pct(v)],['reason','口径']])
 add('历史缺口','holes',q.gaps,[['series','序列'],['start','开始',stamp],['stop','结束',stamp],['missing','空格'],['reason','性质']])
 }
 return <><Panel title={page==23?'信号诊断':'数据审计'} sub={h.at?stamp(h.at):'正在读取'} extra={<><SearchBox q={key} set={set} placeholder="搜索当前板块"/><Select name="全部分组" list={choices} value={group} set={choose}/><button disabled={loading} onClick={reload}>更新数据</button><button onClick={()=>csv('CESH-'+page,out)}>导出筛选</button></>}><div style={{padding:'10px 14px',color:'#eeb55a'}}>{Object.keys(h.errors||{}).join(' ')} {ws.some(x=>x.status!='在线')?'实时推送降级 · ':''}Binance USD-M K线 REST 受限 · WS 独立检查 · 缺失输入暂停相关计算</div></Panel>{panels}</>
}
