"""Persist verified golden replay, compare independent transports, and record diagnostics."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from .absorption import MINUTE, Settings
from .absorption_api import replay
from .absorption_archive import EVENT, ROOT, SYMBOLS, load


def verify(output):
    parsed=replay(EVENT)
    alternate=replay(EVENT,Settings(pivot_policy="extreme"))
    audit={"generated_at":datetime.now(timezone.utc).isoformat(),"event":EVENT,"sources":{}}
    columns=("open","high","low","close","volume","buy","trades")
    for symbol in SYMBOLS:
        rest_path=ROOT/f"{symbol}-golden-rest.csv"
        metadata=json.loads(rest_path.with_suffix(".json").read_text())
        assert hashlib.sha256(rest_path.read_bytes()).hexdigest()==metadata["sha256"]
        rest=pd.read_csv(rest_path).set_index("time")
        archive=load(symbol,exact_day="2026-12-16").set_index("time")
        matched=archive.index.intersection(rest.index)
        a=archive.loc[matched,list(columns)]
        b=rest.loc[matched,list(columns)]
        differences=int((a!=b).any(axis=1).sum())
        band=parsed["symbols"][symbol]
        observed=band["bars"]
        audit["sources"][symbol]={
            "verified":band["verified"],"rest":metadata,"archive_rows":len(archive),"overlap":len(matched),
            "mismatches":differences,"event_archived":EVENT in archive.index,"last_available":observed[-1]["end"],
            "default":band["bottom"],"generic_extreme":alternate["symbols"][symbol]["bottom"],
            "named_anchor":band["reference_anchor_audit"],
            "reference_neckline_breakout_available":next((x["end"] for x in observed if x["time"]>EVENT and
                                                       x["close"]>band["reference"]["neckline"]),None),
            "oi_spot_sources":{k:v["url"] for k,v in json.loads((ROOT/"golden-context.json").read_text()).items()
                               if k.startswith(symbol+"/")}}
        print(symbol,"archive/REST",len(matched),"row matches; differing",differences)
        model=alternate["symbols"][symbol]["bottom"]
        print(symbol,"extreme policy pivot",model["features"]["pivot_price"],
              model["qualified"],[(v["stage"],datetime.fromtimestamp(v["available_at"]/1000,
                ZoneInfo("Asia/Shanghai")).strftime("%H:%M")) for v in model["events"]])
        assert differences==0 and band["verified"] and EVENT in archive.index
    output.mkdir(parents=True,exist_ok=True)
    for name,data in (("golden-20261217.json",parsed),("golden-source-verification.json",audit)):
        (output/name).write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf8")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    verify(args.output)
