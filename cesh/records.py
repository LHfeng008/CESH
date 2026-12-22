import hashlib
import re
from decimal import Decimal
from sqlalchemy import text
from .storage import insert, now, rows

SNAPSHOTS = {
    "market_snapshots": ("pair_id", ("price", "volume")),
    "token_supply_snapshots": ("token_id", ("circulating_supply", "total_supply", "market_cap")),
    "liquidity_snapshots": ("pair_id", ("bid_depth", "ask_depth")),
    "dex_pool_snapshots": ("pool_id", ("reserve0", "reserve1", "liquidity_usd")),
}
ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"

def normalize(family, address):
    if family == "evm" and re.fullmatch(r"0[xX][0-9a-fA-F]{40}", address):
        return address.lower()
    if family == "solana" and 32 <= len(address) <= 44 and all(c in ALPHABET for c in address):
        n = 0
        for c in address:
            n = n * 58 + ALPHABET.index(c)
        if len(address)-len(address.lstrip("1")) + (n.bit_length()+7)//8 == 32:
            return address
    raise ValueError("Invalid contract or mint address")

def register(db, chain, address, symbol, name=None):
    chain_row = rows(db, "SELECT id,family FROM chains WHERE chain_id=:chain", chain=chain)[0]
    address = normalize(chain_row["family"], address)
    args = dict(chain_id=chain_row["id"], address=address)
    found = rows(db, "SELECT token_id FROM token_contracts WHERE chain_id=:chain_id AND address=:address", **args)
    if found:
        return found[0]["token_id"]
    if not symbol.strip():
        raise ValueError("Missing symbol")
    token = insert(db, "tokens", symbol=symbol, name=name, created_at=now())
    insert(db, "token_contracts", token_id=token, **args)
    return token

def mapping(db, pair, leg, token, status, source, effective_at, verified_at=None):
    return insert(db,"token_mappings",pair_id=pair,leg=leg,token_id=token,status=status,
                  source=source,effective_at=effective_at,verified_at=verified_at,recorded_at=now())

def resolve(db, pair, leg, effective, known):
    records = rows(db, """SELECT token_id,status,verified_at FROM token_mappings
        WHERE pair_id=:pair AND leg=:leg AND effective_at<=:effective AND recorded_at<=:known
        ORDER BY effective_at DESC,recorded_at DESC,id DESC LIMIT 1""",
        pair=pair,leg=leg,effective=effective,known=known)
    if records and records[0]["status"]=="verified" and records[0]["verified_at"]<=known:
        return records[0]["token_id"]
    return None

def raw(db, payload, *, source=None, endpoint=None, asset=None, event_time=None,
        source_time=None, received_at=None, status="observed", version="1", job_id=None):
    received = now() if received_at is None else received_at
    digest = hashlib.sha256(payload).hexdigest() if payload is not None else None
    return insert(db,"raw_data_records",payload=payload,content_hash=digest,source=source,
                  endpoint=endpoint,asset=asset,event_time=event_time,source_time=source_time,
                  received_at=received,recorded_at=now(),status=status,version=version,job_id=job_id)

def snapshot(db, table, identity, raw_id, unit, values, version="1"):
    field, metrics = SNAPSHOTS[table]
    if set(values)-set(metrics) or not unit.strip():
        raise ValueError("Unknown metric or missing unit")
    origin = db.execute(text("SELECT event_time FROM raw_data_records WHERE id=:id"),dict(id=raw_id)).one()
    data = {}
    for k,v in values.items():
        if v is not None:
            d = Decimal(str(v))
            if not d.is_finite():
                raise ValueError("Non-finite value")
            data[k] = str(d)
    return insert(db, table, **{field:identity},raw_id=raw_id,event_time=origin[0],
                  unit=unit,version=version,recorded_at=now(),**data)
