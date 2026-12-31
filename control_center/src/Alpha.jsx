import React,{useState as state,useEffect} from 'react'
import './alpha.css'
const path='/api/v3/alpha'
const labels={WATCH:'观察',CONTROL:'对照',FIRST_WAVE:'首波',PULLBACK:'回落',CONSOLIDATION:'横盘',BUILDING:'蓄力',EARLY:'早期异动',BREAKOUT:'突破待确认',CONFIRMED:'条件满足',DATA_BLOCKED:'数据不足',ERROR:'错误',OVERHEATED:'过热',RISK:'高风险',FAILED:'失败',EXPIRED:'失效'}
const stage=v=><span className={'ah '+v}>{labels[v]||v}</span>
export default function Alpha({ui}){
 const {Panel,Table,SearchBox,Select,Candles,csv,get,stamp,saved,show}=ui
 const [cut,C]=state(''),[q,Q]=state(''),[key,K]=state(''),[step,S]=state(''),[ex,E]=state(''),[fav,F]=saved('alphaFav',[]),[only,O]=state(false),[star,T]=state(false)
 const [history,H]=state(false)
 const [a,A]=state(null),[err,R]=state(''),[detail,D]=state(null),[tick,U]=state(0),[now,N]=state(Date.now())
 useEffect(()=>{let alive=true
 const refresh=()=>get(path+'?cut='+(cut||0)+'&history='+history).then(x=>{if(alive){A(x);R('')}}).catch(e=>alive&&R(e.message))
 refresh();let timer=setInterval(refresh,20000),clock=setInterval(()=>N(Date.now()),1000)
 return ()=>{alive=false;clearInterval(timer);clearInterval(clock)}},[cut,tick,history])
 async function toggle(s){
 try{let r=await fetch(path+'/switch',{method:'POST',headers:{'Content-Type':'application/json','X-CESH-Research':'1'},body:JSON.stringify({id:s.id,enabled:!s.next_enabled})})
 if(!r.ok)throw Error('开关失败 '+r.status)
 U(x=>x+1)}catch(e){R(e.message)}}
 async function inspect(r){
 try{D(await get(path+'/detail?'+new URLSearchParams({cut:r.cut,symbol:r.symbol,strategy:r.strategy})))
 setTimeout(()=>document.querySelector('#ah-detail')?.scrollIntoView({block:'center'}),80)}catch(e){R(e.message)}}
 if(!a?.run)return <Panel title="Alpha Hunter">{err||'等候扫描记录'}</Panel>
 const {run:r,counts:n,strategies:ss}=a
 const rows=a.rows.filter(x=>(!ex||ex==='OKX')&&(!only||x.candidate)&&(!star||fav.includes(x.symbol))&&(!key||x.strategy===key)&&(!step||x.stage===step)&&x.symbol.includes(q.trim().toUpperCase()))
 const left=Math.ceil((a.next-now)/1000)
 return <div className="alpha">
 <Panel title="Alpha Hunter  /  研究模式" sub={(a.crypto_only?'OKX · 加密 USDT 永续':'校准批 · 含非加密合约')+'  /  15m  ·  '+stamp(r.cut)+' 北京时间'} extra={<Select name="最新批次" value={cut} set={v=>{D(null);C(v)}} list={a.runs.map(x=>[x.cut,stamp(x.cut)+' '+x.status])}/>}>
 {err&&<p role="alert">刷新失败，保留上次快照 · {err}</p>}
 <div className="ahmetrics">{[['覆盖 · '+r.status,n.processed+' / '+r.total+'  ('+(100*n.processed/(r.total||1)).toFixed(1)+'%)'],['连续 ≥21 根',n.valid],['有计算的标的',n.calculated],['候选记录',ss.reduce((v,x)=>v+(x.candidates||0),0)],['耗时 / 秒',Math.floor(((r.ended||now)-r.started)/1000)],['下一批 · 分秒',left>0?Math.floor(left/60)+':'+String(left%60).padStart(2,'0'):'待核验']].map(([k,v])=><div key={k}>{k}<b>{v}</b></div>)}</div>
 <Table id="ah-strategies" rows={ss} action={s=>show(s,s.name)} cols={[['id','策略'],['name','模型'],['version','版本'],['enabled','本批',v=>v?r.status:'关闭'],['checked','已检查'],['calculated','计算'],['blocked','不足'],['failed','错误'],['candidates','候选'],['last_run','末次执行',stamp]]} buttons={s=><button role="switch" aria-checked={s.next_enabled} onClick={()=>toggle(s)}>下批 {s.next_enabled?'开启':'关闭'}</button>}/>
 <details><summary>筛选漏斗与淘汰原因 · 开始 {stamp(r.started)}　结束 {stamp(r.ended)}　采集异常 {n.failed} {r.error}</summary>
 <Table id="ah-stages" rows={a.stages} cols={[['strategy','策略'],['stage','阶段',stage],['n','检查'],['calculated','已计算'],['candidates','候选']]}/>
 <Table id="ah-reasons" rows={a.reasons} cols={[['strategy','策略'],['reason','依据 / 缺口'],['n','数量']]}/></details>
 </Panel>
 <Panel title={(history?'加密历史候选 · 截至所选批次，近 96 批最多 5000 条 · ':'研究记录 · ')+rows.length} sub="点击记录核查 K 线和证据 · 未验证收益" extra={<button onClick={()=>csv('Alpha-'+r.cut,rows)} disabled={!rows.length}>导出 CSV</button>}>
 <div className="ahfilters"><SearchBox q={q} set={Q} placeholder="搜索合约"/><Select name="交易所" value={ex} set={E} list={[['OKX','OKX']]}/><Select name="策略" value={key} set={K} list={ss.map(x=>[x.id,x.id])}/><Select name="阶段" value={step} set={S} list={Object.entries(labels)}/>
 <label><input type="checkbox" checked={history} onChange={()=>H(!history)}/> 历史候选</label><label><input type="checkbox" checked={only} onChange={()=>O(!only)}/> 仅候选</label><label><input type="checkbox" checked={star} onChange={()=>T(!star)}/> 仅收藏</label></div>
 {detail&&<div id="ah-detail"><button onClick={()=>D(null)}>关闭详情</button>　{detail.row.symbol} · {detail.row.strategy}　{stamp(detail.row.cut)}　{detail.row.reason}
 {detail.bars.length>0&&<section className="chart large"><Candles bars={detail.bars.map(x=>({...x,end:x.time+900000}))} tf="15m"/></section>}
 {Object.entries({'指标与数据缺口（null 为未知）':detail.row.evidence,'原始已收线样本':detail.raw,'状态历史（含后续）':detail.timeline,'跟踪窗口':detail.horizons}).map(([k,v])=><details key={k}><summary>{k}</summary><pre>{JSON.stringify(v,null,2)}</pre></details>)}</div>}
 <Table id="ah-results" rows={rows} limit={50} action={inspect} empty="当前批次没有符合筛选的记录" cols={[['symbol','OKX 合约'],['asset','资产'],['strategy','策略'],['stage','阶段',stage],['price','收线价格'],['reason','依据'],['quality','数据质量'],['created','判断时间',stamp]]} buttons={x=><button onClick={()=>F(fav.includes(x.symbol)?fav.filter(v=>v!==x.symbol):[...fav,x.symbol])}>{fav.includes(x.symbol)?'★':'☆'} 收藏</button>}/>
 </Panel></div>
}
