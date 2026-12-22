"""Hyperliquid historical fill replay. All timestamps are UTC milliseconds."""
import collections
import contextlib
from decimal import Decimal
import json
import math
from pathlib import Path
import sqlite3
import threading
import time

DB = Path(__file__).with_name('history.db')
MINUTE = 60000
HOUR = 60 * MINUTE
DAY = 24 * HOUR
DELAYS = (1, 5, 15, 30)
HOLDS = (15, 60, 240, 1440, 0)
FEE = .0005
SLIP = .0002
DEFAULT = '5/60'
pending = collections.OrderedDict()
condition = threading.Condition()
active = None


@contextlib.contextmanager
def db():
    with contextlib.closing(sqlite3.connect(DB, timeout=15)) as conn, conn:
        yield conn


def init():
    with db() as conn:
        conn.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS fills(a TEXT,t INTEGER,id TEXT,body TEXT,PRIMARY KEY(a,t,id));
        CREATE TABLE IF NOT EXISTS candles(coin TEXT,t INTEGER,body TEXT,PRIMARY KEY(coin,t));
        CREATE TABLE IF NOT EXISTS funding(coin TEXT,t INTEGER,rate REAL,PRIMARY KEY(coin,t));
        CREATE TABLE IF NOT EXISTS reports(a TEXT PRIMARY KEY,body TEXT);
        """)


def paced(api, kind, **params):
    try:
        data = api(kind, **params)
    except Exception:
        time.sleep(1)
        raise
    if not isinstance(data, list):
        raise ValueError('接口未返回列表')
    # Reserve capacity for the scanner and account scoring.
    time.sleep((20 + len(data) / (60 if kind == 'candleSnapshot' else 20)) / 9)
    return data


def fill_id(fill):
    return str(fill['tid'])


def download_fills(api, address, start, end):
    rows = {}
    notes = set()
    windows = [(start, end)]
    while windows:
        lo, hi = windows.pop()
        try:
            batch = paced(api, 'userFillsByTime', user=address, startTime=lo, endTime=hi)
            page = {(fill['time'], fill_id(fill)): fill for fill in batch if lo <= fill['time'] <= hi}
            with db() as conn:
                conn.executemany('INSERT OR IGNORE INTO fills VALUES(?,?,?,?)',
                    ((address, t, tid, json.dumps(fill)) for (t, tid), fill in page.items()))
            rows.update(page)
            # Split saturated windows, independent of response sort order.
            if len(batch) >= 2000:
                if lo == hi:
                    notes.add('同毫秒成交达到分页上限')
                else:
                    mid = (lo + hi) // 2
                    windows.extend(((lo, mid), (mid + 1, hi)))
        except Exception as exc:
            notes.add(f'成交接口失败（{getattr(exc, "code", type(exc).__name__)}）')
            if not rows:
                break
    with db() as conn:
        cached = read_fills(conn, address, start, end)
    if len(rows) >= 10000:
        notes.add('公开接口仅保留最近 10,000 笔，早期可能缺失')
    if not cached:
        notes.add('请求窗口未取得可用成交')
    elif cached[0]['time'] > start + DAY:
        notes.add('首笔可见成交之前无记录，无法区分无交易与历史缺失')
    return cached, sorted(notes)


def read_fills(conn, address, start, end):
    rows = (json.loads(item[0]) for item in conn.execute(
        'SELECT body FROM fills WHERE a=? AND t BETWEEN ? AND ?', (address, start, end)))
    return sorted(rows, key=lambda fill: (fill['time'], int(fill['tid'])))


def transitions(fills):
    opened = []
    pending_by_coin = {}
    excluded = 0
    for fill in fills:
        coin = fill['coin']
        if coin.startswith('@') or '/' in coin or ':' in coin or fill['dir'] == 'Spot Dust Conversion':
            excluded += 1
            continue
        before = Decimal(fill['startPosition'])
        change = Decimal(fill['sz']) * (1 if fill['side'] == 'B' else -1)
        after = before + change
        side = int(after > 0) - int(after < 0)
        t = fill['time']
        previous = pending_by_coin.get(coin)
        if previous and (side != previous['side'] or not before):
            if before and side != previous['side']:
                previous['exit'] = t
            pending_by_coin.pop(coin)
        if after and (not before or before * after < 0):
            event = dict(coin=coin, t=t, side=side, price=float(fill['px']),
                         action='反手' if before else '开仓', exit=None, tid=fill['tid'])
            opened.append(event)
            pending_by_coin[coin] = event
    return opened, excluded


class Market:
    def __init__(self, api, now):
        self.api = api
        self.now = now
        self.loaded = {}

    def load(self, coin):
        if coin in self.loaded:
            return self.loaded[coin]
        end = self.now // MINUTE * MINUTE
        # Do not use unfinished bars. Cached bars extend the native retention.
        start = end - 4999 * MINUTE
        errors = []
        with db() as conn:
            latest, = conn.execute('SELECT MAX(t) FROM candles WHERE coin=?', (coin,)).fetchone()
        request_start = max(start, latest + MINUTE) if latest is not None else start
        if request_start < end:
            try:
                bars = paced(self.api, 'candleSnapshot', req=dict(
                    coin=coin, interval='1m', startTime=request_start, endTime=end - 1))
                with db() as conn:
                    conn.executemany('INSERT OR IGNORE INTO candles VALUES(?,?,?)', (
                        (coin, bar['t'], json.dumps([float(bar[k]) for k in 'ohlc']))
                        for bar in bars if request_start <= bar['t'] < end and bar['T'] < end))
            except Exception as exc:
                errors.append(f'分钟行情接口失败（{getattr(exc, "code", type(exc).__name__)}）')
        # Keep matching funding history for any cached price window.
        with db() as conn:
            earliest, = conn.execute('SELECT MIN(t) FROM candles WHERE coin=? AND t>=?',
                                     (coin, end - 90 * DAY)).fetchone()
            latest_funding, = conn.execute('SELECT MAX(t) FROM funding WHERE coin=?', (coin,)).fetchone()
        cursor = earliest
        if cursor is not None and latest_funding is not None:
            cursor = max(cursor, latest_funding - HOUR)
        if cursor is not None and cursor + HOUR <= end:
            try:
                while cursor <= end:
                    rates = paced(self.api, 'fundingHistory', coin=coin, startTime=cursor, endTime=end)
                    if not rates:
                        break
                    with db() as conn:
                        conn.executemany('INSERT OR REPLACE INTO funding VALUES(?,?,?)', (
                            (coin, row['time'], float(row['fundingRate'])) for row in rates
                            if cursor <= row['time'] <= end))
                    if len(rates) < 500:
                        break
                    next_cursor = max(row['time'] for row in rates) + 1
                    if next_cursor <= cursor:
                        raise ValueError('资金费分页没有推进')
                    cursor = next_cursor
            except Exception as exc:
                errors.append(f'资金费接口失败（{getattr(exc, "code", type(exc).__name__)}）')
        with db() as conn:
            prices = {t: json.loads(body) for t, body in conn.execute(
                'SELECT t,body FROM candles WHERE coin=? AND t BETWEEN ? AND ?',
                (coin, end - 90 * DAY, end - MINUTE))}
            # Hour bucket preserves the reported timestamp for inclusion checks.
            funding = {t // HOUR * HOUR: (t, rate) for t, rate in conn.execute(
                'SELECT t,rate FROM funding WHERE coin=? AND t BETWEEN ? AND ?',
                (coin, end - 90 * DAY, end))}
        self.loaded[coin] = (prices, funding, errors)
        return self.loaded[coin]


def ceiling(t):
    return (t + MINUTE - 1) // MINUTE * MINUTE


def replay(event, delay, hold, now, prices, funding, errors):
    entry = ceiling(event['t'] + delay * MINUTE)
    if hold == 0:
        if event['exit'] is None:
            return '未观察到巨鲸平仓或反手'
        if event['exit'] <= entry:
            return '入场前巨鲸已退出'
        exit_time = ceiling(event['exit'])
    else:
        exit_time = entry + hold * MINUTE
    if exit_time + MINUTE > now:
        return '回测窗口内尚未到可结算时间'
    if entry not in prices or exit_time not in prices:
        return '；'.join(errors) or '缺入场或退出分钟K线（留存上限、停牌或行情缺口）'
    side = event['side']
    raw_in, raw_out = prices[entry][0], prices[exit_time][0]
    if not all(math.isfinite(p) and p > 0 for p in (raw_in, raw_out)):
        return '分钟行情价格无效'
    buy = raw_in * (1 + side * SLIP)
    sell = raw_out * (1 - side * SLIP)
    ratio = sell / buy
    fees = FEE * (1 + ratio)
    slippage = side * (raw_out / raw_in - ratio)
    paid = 0.0
    # Hourly charge priced using the one-minute open at the funding boundary.
    for hour in range((entry // HOUR + 1) * HOUR, exit_time + 1, HOUR):
        rate = funding.get(hour)
        if rate is None or hour not in prices or not math.isfinite(rate[1]):
            return '；'.join(errors) or '缺历史小时资金费或结算价格'
        if entry < rate[0] <= exit_time:
            paid += side * rate[1] * prices[hour][0] / buy
    return dict(entry=entry, out=exit_time, px=buy, exit_px=sell, fee=fees,
                slip=slippage, funding=paid, net=side * (ratio - 1) - fees - paid)


def statistics(trades, missing):
    nets = [r['net'] for r in trades]
    n = len(nets)
    wins = [x for x in nets if x > 0]
    losses = [-x for x in nets if x < 0]
    equity = peak = 0.0
    dd = 0.0
    by_exit = collections.defaultdict(float)
    for trade in trades:
        by_exit[trade['out']] += trade['net']
    for t in sorted(by_exit):
        equity += by_exit[t]
        peak = max(peak, equity)
        dd = max(dd, peak - equity)
    avg = sum(nets) / n if n else None
    win = len(wins) / n if n else None
    ratio = (sum(wins) / len(wins)) / (sum(losses) / len(losses)) if wins and losses else None
    pf = sum(wins) / sum(losses) if losses else None
    eligible = n >= 20 and n >= .9 * (n + sum(missing.values()))
    score = None
    if n:
        factor = min(1, pf / 2) if pf is not None else int(bool(wins))
        score = round(40 * min(1, max(0, .5 + avg * 100)) + 30 * factor + 30 * win)
    return dict(n=n, win=win, avg=avg, payoff=ratio, pf=pf, total=sum(nets) if n else None,
                dd=dd if n else None, score=score, eligible=eligible, missing=missing,
                first=min((r['entry'] for r in trades), default=None),
                last=max((r['out'] for r in trades), default=None),
                **{key: sum(r[key] for r in trades) / n if n else None
                   for key in ('fee', 'slip', 'funding')})


def run(api, address, now, market):
    start = now - 90 * DAY
    fills, notes = download_fills(api, address, start, now)
    events, excluded = transitions(fills)
    results = {}
    groups = collections.defaultdict(list)
    gaps = collections.defaultdict(collections.Counter)
    points = collections.deque(maxlen=100)
    for delay in DELAYS:
        for hold in HOLDS:
            trades = []
            missing = collections.Counter()
            key = f'{delay}/{hold}'
            for event in events:
                prices, funding, errors = market.load(event['coin'])
                trial = replay(event, delay, hold, now, prices, funding, errors)
                group = f"{event['coin']}:{event['side']}"
                if isinstance(trial, str):
                    missing[trial] += 1
                    if key == DEFAULT:
                        gaps[group][trial] += 1
                    continue
                trades.append(trial)
                if key == DEFAULT:
                    groups[group].append(trial)
                    points.append(dict(event, **trial))
            results[key] = statistics(trades, dict(missing))
    k = len(fills)
    first, last = (fills[0]['time'], fills[-1]['time']) if k else (None, None)
    report = dict(at=now, start=start, first=first, last=last, days=(last-first)/DAY if k else 0,
                  trade_days=len({r['time']//DAY for r in fills}), fills=k, excluded=excluded,
                  events=len(events), notes=notes, results=results, points=list(reversed(points)),
                  groups={g: statistics(groups[g], dict(gaps[g])) for g in groups.keys() | gaps.keys()})
    with db() as conn:
        conn.execute('INSERT OR REPLACE INTO reports VALUES(?,?)',
                     (address, json.dumps(report, allow_nan=False)))
    return report


def enqueue(address, priority=False):
    with condition:
        if address != active:
            pending[address] = None
            if priority:
                pending.move_to_end(address, last=False)
        condition.notify()


def worker(pool, api):
    global active
    for row in pool:
        enqueue(row[0])
    next_refresh = time.monotonic() + 86400
    market = None
    while True:
        with condition:
            if not pending and time.monotonic() < next_refresh:
                condition.wait(next_refresh - time.monotonic())
                continue
            if not pending:
                pending.update((row[0], None) for row in pool)
                next_refresh = time.monotonic() + 86400
            active, _ = pending.popitem(last=False)
        try:
            now = int(time.time() * 1000)
            if market is None or now - market.now > 15 * MINUTE:
                market = Market(api, now)
            run(api, active, now, market)
        except Exception as exc:
            with db() as conn:
                old = conn.execute('SELECT body FROM reports WHERE a=?', (active,)).fetchone()
                report = json.loads(old[0]) if old else {}
                report['error'] = f'本次回测失败（{getattr(exc, "code", type(exc).__name__)}）'
                conn.execute('INSERT OR REPLACE INTO reports VALUES(?,?)', (active, json.dumps(report)))
        finally:
            with condition:
                active = None


def reports():
    with db() as conn:
        return {a: json.loads(body) for a, body in conn.execute('SELECT a,body FROM reports')}


def chart(trial):
    with db() as conn:
        rows = conn.execute('SELECT t,body FROM candles WHERE coin=? AND t BETWEEN ? AND ? ORDER BY t',
                            (trial['coin'], trial['t'] - 10 * MINUTE, trial['out'] + 10 * MINUTE))
        return [[t, *json.loads(body)] for t, body in rows]
