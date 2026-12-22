"""Join verified recent whale fills with matching historical evidence."""
import collections
import json
import threading
import time

import history
import journal
import lab

LOCK = threading.Lock()
RECENT = {}
BASELINE = history.DEFAULT


def capture(api, pool, changes, since):
    by_wallet = collections.defaultdict(dict)
    for event in changes:
        by_wallet[event['i']][event['c']] = event
    now = time.time()
    confirmed = {}
    for i, by_coin in by_wallet.items():
        opening = {coin for coin, e in by_coin.items() if e['op'].startswith(('新开', '反手'))}
        for coin in by_coin.keys() - opening:
            if by_coin[coin]['op'].startswith('平'):
                confirmed[i, coin] = None
        if not opening or now - since > 300:
            continue
        try:
            fills = api('userFillsByTime', user=pool[i][0], startTime=int(since*1000))
            events, _ = history.transitions(sorted(fills, key=lambda f: (f['time'], int(f['tid']))))
            matching = {e['coin']: e for e in events if e['coin'] in opening and
                        0 <= now - e['t']/1000 < 1800 and e['exit'] is None and
                        by_coin[e['coin']]['b'] * e['side'] > 0}
        except Exception:
            matching = {}
        for coin in opening:
            event = matching.get(coin)
            signal = by_coin[coin]
            confirmed[i, coin] = dict(event or dict(coin=coin, t=None, price=None,
                side=1 if signal['b'] > 0 else -1), detected=signal['t'], ref=signal['px'])
    with LOCK:
        RECENT.update(confirmed)
        for key, e in list(RECENT.items()):
            if e is None or now - e['detected'] > 3600:
                del RECENT[key]


def classify(e, current, funding_rate, stats, now):
    price = e['price']
    when = e['t']
    expires = (when/1000 if when else e['detected']) + 900
    deviation = current / price - 1 if price and current else None
    direction = e['side']
    stop = price * (1 - direction*.01) if price else None
    target = price * (1 + direction*.02) if price else None
    entry_time = history.ceiling(when+5*history.MINUTE)/1000 if when else None
    if now >= expires:
        tag, why = '风险过高', '机会已失效'
    elif price is None or current is None:
        tag, why = '数据不足', '缺已核对的巨鲸成交或新鲜行情'
    elif abs(deviation) > .02 or (current-stop)*direction <= 0 or (target-current)*direction <= 0:
        tag, why = '风险过高', '价格偏离超过 2% 或已触及止损 / 止盈参考位'
    elif funding_rate is not None and abs(funding_rate) >= .0005:
        tag, why = '风险过高', '小时资金费率绝对值达到 0.05%'
    elif not stats or not stats.get('eligible') or stats['payoff'] is None:
        tag, why = '数据不足', '同钱包、币种和方向的 5分/1小时组须有至少20笔、90%结算覆盖及胜负样本'
    elif stats['avg'] <= 0 or stats['payoff'] < 1:
        tag, why = '风险过高', '历史平均净收益非正或盈亏比低于 1'
    elif now < entry_time or abs(deviation) > .005:
        tag, why = '等待入场确认', '等待5分钟延迟完成且价格偏离绝对值回到0.5%以内'
    else:
        tag, why = '已通过跟单验证', '同向历史净收益为正、盈亏比至少1，且满足当前模拟入场条件'
    return dict(e, current=current, deviation=deviation, expires=expires, stop=stop,
                target=target, entry_time=entry_time, tag=tag, why=why, stats=stats)


def center(state):
    now = time.time()
    with LOCK:
        recent = list(RECENT.items())
    with history.db() as conn:
        matches = {}
        for i in {key[0] for key, _ in recent}:
            address = state['pool'][i][0]
            saved = conn.execute('SELECT body FROM reports WHERE a=?', (address,)).fetchone()
            matches[i] = json.loads(saved[0]).get('groups', {}) if saved else {}
    out = []
    for (i, coin), event in recent:
        snap = state['rows'].get(i, {})
        pos = snap.get('p', {}).get(coin)
        if 'p' in snap and (not pos or pos[0] * event['side'] <= 0):
            continue
        market = state['market'].get(coin) if now - state['ts'] < 210 else None
        row = classify(event, market[0] if market else None, market[2] if market else None,
                       matches[i].get(f"{coin}:{event['side']}"), now)
        out.append(dict(row, i=i, name=state['pool'][i][4]))
    return sorted(out, key=lambda e: e['t'] or e['detected']*1000, reverse=True)


def history_response(pool, params):
    if 'i' not in params:
        saved = history.reports()
        with lab.db() as conn:
            own = dict(conn.execute('SELECT a,ws FROM perf WHERE d=?',(lab.day(time.time()),)))
        with history.condition:
            jobs = set(history.pending)
            active = history.active
        return [dict(i=i, name=r[4], address=r[0], ws=own.get(r[0]),
                     status='回测中' if r[0]==active else '排队中' if r[0] in jobs else '空闲',
                     **{k:v for k,v in saved.get(r[0], {}).items() if k not in ('points','groups')})
                for i,r in enumerate(pool)]
    i = int(params['i'][0])
    if not 0 <= i < len(pool):
        raise ValueError()
    address = pool[i][0]
    with history.db() as conn:
        found = conn.execute('SELECT body FROM reports WHERE a=?',(address,)).fetchone()
        report = json.loads(found[0]) if found else {}
        if 'page' in params:
            page = max(0,min(2000,int(params['page'][0])))
            rows = conn.execute('SELECT body FROM fills WHERE a=? AND t>=? ORDER BY t DESC,id DESC LIMIT 100 OFFSET ?',
                                (address,int(time.time()*1000)-90*history.DAY,100*page))
            return [json.loads(r[0]) for r in rows]
        if 'chart' in params:
            n = int(params['chart'][0])
            if not 0 <= n < len(report.get('points',[])):
                raise ValueError()
            trial = report['points'][n]
            return dict(trial=trial, bars=history.chart(trial))
    return report


def analyze(address, body):
    with history.db() as conn:
        found = conn.execute('SELECT body FROM reports WHERE a=?',(address,)).fetchone()
    if not found:
        raise ValueError('所选钱包尚无历史回测')
    report = json.loads(found[0])
    if not report.get('events'):
        raise ValueError('所选钱包暂无可分析开仓或反手')
    sample = {k:v for k,v in report.items() if k not in ('points','groups')}
    sample['points'] = [{k:v for k,v in r.items() if k != 'tid'} for r in report['points'][:20]]
    return journal.ask(body, '请用中文分析历史跟单回测。先说明样本和行情缺口，再比较延迟与持仓组合、成本和回撤。用具体数字解释适用条件、反例与风险，区分策略假设和观察结果。只用输入数据，不推断真实身份或保证未来盈利。收益按单位名义本金，时间戳为毫秒。', sample)
