import csv
import io
import json
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from typing import Literal

from .imports import register
from .storage import GROUPS, address_of, db, migrate, now
from .study import wallet_study

router = APIRouter()


class WalletEdit(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    group: str = "待核实"
    status: Literal["active", "paused", "blacklisted"] = "active"


@router.get("/wci", include_in_schema=False)
def page():
    return FileResponse(Path(__file__).with_name("index.html"))


@router.get("/api/wci/wallets")
def wallets():
    migrate()
    with db() as connection:
        rows = connection.execute(
            """SELECT w.*, count(o.event_key) AS fills, max(o.event_time) AS last_fill
               FROM whale_wallets w LEFT JOIN whale_observations o
               ON o.address=w.address AND o.endpoint='userFillsByTime'
               GROUP BY w.address ORDER BY w.priority DESC,w.name,w.address"""
        ).fetchall()
        return {"wallets": [dict(row) for row in rows], "groups": GROUPS}


@router.get("/api/wci/export")
def export():
    data = wallets()["wallets"]
    output = io.StringIO(newline="")
    columns = ("address", "name", "study_group", "status", "priority", "fills", "last_fill")
    writer = csv.DictWriter(output, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    for wallet in data:
        safe = dict(wallet)
        if safe["name"].startswith(("=", "+", "-", "@", "\t", "\r", "\n")):
            safe["name"] = "'" + safe["name"]
        writer.writerow(safe)
    return Response("\ufeff" + output.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=wci-wallets.csv"})


def checked_address(value):
    try:
        return address_of(value)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/api/wci/wallets/{address}")
def detail(address: str):
    address = checked_address(address)
    migrate()
    with db() as connection:
        wallet = connection.execute("SELECT * FROM whale_wallets WHERE address=?", (address,)).fetchone()
        if wallet is None:
            raise HTTPException(404, "地址未登记")
        sources = connection.execute(
            "SELECT source,source_name,source_group FROM whale_wallet_sources WHERE address=? ORDER BY source",
            (address,),
        ).fetchall()
        quality = connection.execute(
            """SELECT endpoint,received_at,status,item_count,oldest_event,newest_event,note
               FROM whale_data_quality WHERE address=? ORDER BY id DESC LIMIT 30""", (address,)
        ).fetchall()
        state = connection.execute(
            """SELECT payload,received_at FROM whale_observations
               WHERE address=? AND endpoint='clearinghouseState'
               ORDER BY event_time DESC LIMIT 1""", (address,)
        ).fetchone()
        account = None
        if state:
            payload = json.loads(state["payload"])
            account = {"observed_at": state["received_at"], "withdrawable": payload.get("withdrawable"),
                       "margin": payload.get("marginSummary"),
                       "positions": [item["position"] for item in payload.get("assetPositions", [])]}
        return {"wallet": dict(wallet), "account": account, "sources": [dict(row) for row in sources],
                "quality": [dict(row) for row in quality], **wallet_study(connection, address)}


@router.put("/api/wci/wallets/{address}")
def update(address: str, edit: WalletEdit):
    address = checked_address(address)
    if edit.group not in GROUPS or not edit.name.strip():
        raise HTTPException(422, "请检查名称和分组")
    migrate()
    with db() as connection:
        register(connection, address, "WCI 设置", edit.name, edit.group)
        connection.execute(
            "UPDATE whale_wallets SET name=?,study_group=?,status=?,updated_at=? WHERE address=?",
            (edit.name.strip(), edit.group, edit.status, now(), address),
        )
    return {"address": address}
