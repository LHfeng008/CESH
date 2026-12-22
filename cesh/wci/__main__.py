import argparse
import json

from .collect import ACCOUNT_ENDPOINTS, collect
from .imports import import_inputs
from .storage import address_of, db, migrate
from .study import wallet_study


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    migration = commands.add_parser("migrate")
    migration.add_argument("--rollback", action="store_true")
    migration.add_argument("--backup")
    load = commands.add_parser("import")
    load.add_argument("csv", nargs="*")
    load.add_argument("--legacy")
    sync = commands.add_parser("collect")
    sync.add_argument("--priority", action="store_true")
    sync.add_argument("--account", action="store_true")
    sync.add_argument("--address", type=address_of)
    commands.add_parser("report")
    args = parser.parse_args()
    if args.command == "migrate":
        migrate(rollback=args.rollback, backup=args.backup)
        return
    if args.command == "import":
        print(json.dumps(import_inputs(args.csv, args.legacy), ensure_ascii=False))
        return
    query = "SELECT address FROM whale_wallets"
    if args.command == "report":
        with db() as connection:
            for row in connection.execute(query + " ORDER BY address"):
                address = row["address"]
                study = wallet_study(connection, address)
                measure = {k: v for k, v in study.items() if k not in ("events", "cycles")}
                print(json.dumps({"address": address, **measure}, default=str))
        return
    with db() as connection:
        addresses = [row["address"] for row in connection.execute(
            query + " WHERE status='active' ORDER BY priority DESC,address")]
    for address in addresses:
        if args.address and args.address != address:
            continue
        if args.priority:
            from .storage import PRIORITY
            if address not in PRIORITY:
                continue
        endpoints = ("userFillsByTime", *ACCOUNT_ENDPOINTS) if args.account else ("userFillsByTime",)
        for endpoint in endpoints:
            print(json.dumps({"address": address, **collect(address, endpoint)}), flush=True)


if __name__ == "__main__":
    main()
