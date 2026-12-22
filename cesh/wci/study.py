from collections import defaultdict
from decimal import Decimal, InvalidOperation
import json
from itertools import groupby

ZERO = Decimal(0)


def kind(before, after):
    direction = "LONG" if after > 0 or (not after and before > 0) else "SHORT"
    if not before:
        action = "OPEN"
    elif not after:
        action = "CLOSE"
    elif before * after < 0:
        action = "FLIP"
    elif abs(after) > abs(before):
        action = "ADD"
    else:
        action = "REDUCE"
    return f"{action}_{direction}"


def endpoints(fill):
    before = Decimal(fill["startPosition"])
    size = Decimal(fill["sz"])
    if not before.is_finite() or not size.is_finite() or size <= 0 or fill["side"] not in ("B", "A"):
        raise ValueError("invalid position movement")
    return before, before + (size if fill["side"] == "B" else -size)


def fill_sequence(fills):
    """Infer same-millisecond order only when the position chain is unique."""
    previous = None
    for _, batch in groupby(sorted(fills, key=lambda fill: fill["time"]), lambda fill: fill["time"]):
        batch = list(batch)
        try:
            edges = [endpoints(fill) for fill in batch]
        except (KeyError, InvalidOperation, TypeError, ValueError):
            yield None, len(batch)
            previous = None
            continue
        if len(batch) == 1:
            yield batch[0], 0
            previous = edges[0][1]
            continue
        successors = defaultdict(list)
        ends = set()
        for i, (before, after) in enumerate(edges):
            successors[before].append(i)
            ends.add(after)
        roots = list(successors.keys() - ends)
        cursor = previous if previous in successors else roots[0] if len(roots) == 1 else None
        ordered = []
        while cursor in successors:
            candidates = successors.pop(cursor)
            if len(candidates) != 1:
                break
            index = candidates[0]
            ordered.append(batch[index])
            cursor = edges[index][1]
        if len(ordered) == len(batch):
            for fill in ordered:
                yield fill, 0
            previous = cursor
        else:
            yield None, len(batch)
            previous = None


def reconstruct(rows, address):
    streams = defaultdict(list)
    for row in rows:
        fill = json.loads(row["payload"])
        streams[fill["coin"]].append(fill)
    blocks, cycles = [], []
    gaps, excluded = 0, 0
    for coin, fills in streams.items():
        previous, cycle, block = None, None, None
        for fill, ambiguous in fill_sequence(fills):
            if fill is None:
                excluded += ambiguous
                previous, cycle, block = None, None, None
                continue
            try:
                before = Decimal(fill["startPosition"])
                size = Decimal(fill["sz"])
                pnl = Decimal(fill["closedPnl"])
                fee = Decimal(fill["fee"])
                price = Decimal(fill["px"])
                valid = (fill["feeToken"] == "USDC" and fill["side"] in ("B", "A")
                         and all(x.is_finite() for x in (before, size, pnl, fee, price))
                         and size > 0 and price > 0 and not coin.startswith("@") and "/" not in coin)
            except (KeyError, InvalidOperation, TypeError):
                valid = False
            if not valid:
                excluded += 1
                previous, cycle, block = None, None, None
                continue
            after = before + (size if fill["side"] == "B" else -size)
            if previous is not None and previous != before:
                gaps += 1
                cycle, block = None, None
            previous = after
            action = kind(before, after)
            liquidation = fill.get("liquidation")
            if isinstance(liquidation, dict) and liquidation.get("liquidatedUser", "").lower() == address:
                action = "LIQUIDATION"
            order = fill.get("oid")
            timestamp = fill["time"]
            if block and order is not None and block["order"] == order and block["after"] == before:
                block["after"] = after
                block["last"] = timestamp
                block["count"] += 1
                block["last_action"] = action
                block["liquidation"] |= action == "LIQUIDATION"
                block["fills"].append(fill["tid"])
            else:
                block = {"coin": coin, "order": order, "first": timestamp, "last": timestamp,
                         "before": before, "after": after, "count": 1, "last_action": action,
                         "liquidation": action == "LIQUIDATION", "fills": [fill["tid"]]}
                blocks.append(block)
            flip = before * after < 0
            close_fee = fee * abs(before) / size if flip else fee
            if not before:
                cycle = {"coin": coin, "direction": "LONG" if after > 0 else "SHORT",
                         "start": timestamp, "pnl": ZERO, "fees": ZERO}
            if cycle is not None:
                cycle["pnl"] += pnl
                cycle["fees"] += close_fee
                if not after or flip:
                    cycle.update(end=timestamp, net_before_funding=cycle["pnl"] - cycle["fees"])
                    cycles.append(cycle)
                    cycle = None
            if flip:
                cycle = {"coin": coin, "direction": "LONG" if after > 0 else "SHORT",
                         "start": timestamp, "pnl": ZERO, "fees": fee - close_fee}
        # An unfinished cycle has no independently observed close.
    for block in blocks:
        before, after = block["before"], block["after"]
        block["action"] = ("LIQUIDATION" if block["liquidation"] else
                           kind(before, after) if before != after else block["last_action"])
        if before * after < 0:
            block["close_quantity"] = abs(before)
            block["open_quantity"] = abs(after)
    cycles.sort(key=lambda item: item["end"], reverse=True)
    blocks.sort(key=lambda item: item["last"], reverse=True)
    return blocks, cycles, gaps, excluded


def wallet_study(connection, address):
    rows = connection.execute(
        """SELECT payload, event_time FROM whale_observations
           WHERE address=? AND endpoint='userFillsByTime'""", (address,)
    ).fetchall()
    blocks, cycles, gaps, excluded = reconstruct(rows, address)
    wins = sum(cycle["net_before_funding"] > 0 for cycle in cycles)
    return {
        "fill_count": len(rows),
        "first_observed": min((row["event_time"] for row in rows), default=None),
        "last_observed": max((row["event_time"] for row in rows), default=None),
        "coverage": "unknown",
        "position_gaps_detected": gaps,
        "excluded_fills": excluded,
        "complete_cycles": len(cycles),
        "winning_cycles_before_funding": wins,
        "cycle_win_rate_before_funding": Decimal(wins) / len(cycles) if cycles else None,
        "observed_cycle_net_before_funding": sum((c["net_before_funding"] for c in cycles), ZERO) if cycles else None,
        "copy_score": None,
        "events": blocks[:100],
        "cycles": cycles[:100],
    }
