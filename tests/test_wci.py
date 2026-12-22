import json
from decimal import Decimal

from cesh.wci.storage import db, migrate
from cesh.wci.study import reconstruct


def fill(tid, position, quantity, side, pnl="0", order=None):
    return {"payload": json.dumps({
        "coin": "BTC", "startPosition": position, "sz": quantity, "side": side,
        "time": tid, "tid": tid, "oid": order or tid, "px": "10",
        "closedPnl": pnl, "fee": "0.30", "feeToken": "USDC",
    })}


def test_flip_splits_quantity_and_fee_and_partial_fills_merge():
    rows = [fill(1, "0", "1", "B", order=101), fill(2, "1", "1", "B", order=101),
            fill(3, "2", "3", "A", pnl="5"), fill(4, "-1", "1", "B", pnl="2")]
    events, cycles, gaps, excluded = reconstruct(rows, "owner")
    assert (gaps, excluded) == (0, 0)
    assert events[-1]["count"] == 2
    assert events[-1]["action"] == "OPEN_LONG"
    assert events[1]["action"] == "FLIP_SHORT"
    assert (events[1]["close_quantity"], events[1]["open_quantity"]) == (2, 1)
    assert [cycle["fees"] for cycle in cycles] == [Decimal("0.40"), Decimal("0.80")]


def test_position_gap_excludes_open_cycle():
    _, cycles, gaps, _ = reconstruct(
        [fill(1, "0", "1", "B"), fill(2, "2", "2", "A")], "owner"
    )
    assert cycles == []
    assert gaps == 1


def test_rollback_retains_backup(tmp_path):
    original = tmp_path / "wci.sqlite"
    backup = tmp_path / "retained.sqlite"
    migrate(original)
    migrate(original, rollback=True, backup=backup)
    with db(original) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 0
    with db(backup) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 1
        assert connection.execute("SELECT count(*) FROM whale_wallets").fetchone()[0] == 0

def test_same_millisecond_order_uses_position_chain_instead_of_trade_id():
    first = fill(3, "0", "1", "B", order=10)
    second = fill(2, "1", "1", "B", order=10)
    for row in (first, second):
        payload = json.loads(row["payload"])
        payload["time"] = 1
        row["payload"] = json.dumps(payload)
    events, cycles, gaps, excluded = reconstruct([second, first, fill(4, "2", "2", "A")], "owner")
    assert (gaps, excluded) == (0, 0)
    assert events[-1]["fills"] == [3, 2]
    assert len(cycles) == 1
