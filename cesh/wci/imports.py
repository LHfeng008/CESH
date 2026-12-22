import csv
import json
from contextlib import closing
from pathlib import Path
import sqlite3

from .storage import GROUPS, PRIORITY, address_of, db, now


def register(connection, address, source, name="", group=""):
    address = address_of(address)
    name, group = name.strip(), group.replace(" ", "").strip()
    canonical = group if group in GROUPS else "待核实"
    connection.execute(
        """INSERT INTO whale_wallets(address,name,study_group,priority,updated_at) VALUES(?,?,?,?,?)
           ON CONFLICT(address) DO UPDATE SET
           name=CASE WHEN name=excluded.address THEN excluded.name ELSE name END,
           study_group=CASE WHEN study_group='待核实' AND NOT EXISTS (
               SELECT 1 FROM whale_wallet_sources s WHERE s.address=excluded.address AND s.source='WCI 设置'
           ) THEN excluded.study_group ELSE study_group END""",
        (address, name or address, canonical, int(address in PRIORITY), now()),
    )
    connection.execute(
        """INSERT INTO whale_wallet_sources VALUES(?,?,?,?)
           ON CONFLICT(address,source) DO UPDATE SET
           source_name=excluded.source_name, source_group=excluded.source_group""",
        (address, source, name or None, group or None),
    )
    return address


def put_event(connection, address, endpoint, key, timestamp, payload, received, source, quality):
    connection.execute(
        """INSERT INTO whale_observations
           (address,endpoint,event_key,event_time,received_at,source,quality,payload)
           VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(address,endpoint,event_key) DO NOTHING""",
        (address, endpoint, str(key), timestamp, received, source, quality,
         json.dumps(payload, ensure_ascii=False, separators=(",", ":"))),
    )


def import_inputs(csv_paths, legacy=None):
    seen = set()
    rejected = []
    with db() as connection:
        if legacy:
            uri = Path(legacy).resolve().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True)) as old:
                for raw, in old.execute("SELECT DISTINCT a FROM events ORDER BY a"):
                    seen.add(register(connection, raw, Path(legacy).name))
                for raw, endpoint, key, payload in old.execute("SELECT a,k,id,v FROM events ORDER BY a,k,id"):
                    event = json.loads(payload)
                    if endpoint == "userFillsByTime":
                        key = f"{event['coin']}:{event['tid']}"
                    put_event(connection, address_of(raw), endpoint, key, event["time"], event,
                              None, Path(legacy).name, "legacy_coverage_unknown")
        for path in map(Path, csv_paths):
            with path.open(encoding="utf-8-sig", newline="") as stream:
                for line, row in enumerate(csv.DictReader(stream), 2):
                    raw = row.get("完整地址") or row.get("address") or ""
                    try:
                        address_of(raw)
                    except ValueError:
                        rejected.append({"file": path.name, "line": line})
                        continue
                    seen.add(register(connection, raw, path.name,
                                      row.get("钱包名称") or row.get("公开别名或原备注") or "",
                                      row.get("策略分组") or ""))
        for address in sorted(PRIORITY):
            seen.add(register(connection, address, "WCI 优先验证"))
    return {"distinct_wallets": len(seen), "rejected_rows": rejected}
