"""Initial point-in-time research schema. UTC Unix microseconds."""
from alembic import op

revision = "0001_foundation"
down_revision = None
branch_labels = depends_on = None

def upgrade():
    db = op.get_bind()
    def table(name, fields):
        db.exec_driver_sql(f"CREATE TABLE {name} (id INTEGER PRIMARY KEY, {fields})")

    table("chains", "chain_id TEXT NOT NULL UNIQUE, family TEXT NOT NULL CHECK(family IN ('evm','solana')), name TEXT NOT NULL")
    db.exec_driver_sql("""INSERT INTO chains(chain_id,family,name) VALUES
        ('eip155:1','evm','Ethereum'),('eip155:8453','evm','Base'),
        ('eip155:56','evm','BNB Smart Chain'),('solana:mainnet','solana','Solana')""")
    table("tokens", "symbol TEXT NOT NULL, name TEXT, created_at INTEGER NOT NULL")
    table("token_contracts", """chain_id INTEGER NOT NULL REFERENCES chains(id),
          address TEXT NOT NULL COLLATE BINARY, token_id INTEGER NOT NULL REFERENCES tokens(id),
          UNIQUE(chain_id,address)""")
    table("exchanges", "name TEXT NOT NULL UNIQUE, kind TEXT NOT NULL CHECK(kind IN ('CEX','DEX'))")
    table("trading_pairs", """exchange_id INTEGER NOT NULL REFERENCES exchanges(id), instrument TEXT NOT NULL,
          product TEXT NOT NULL, base_symbol TEXT NOT NULL, quote_symbol TEXT NOT NULL,
          UNIQUE(exchange_id,product,instrument)""")
    table("token_mappings", """pair_id INTEGER NOT NULL REFERENCES trading_pairs(id),
          leg TEXT NOT NULL CHECK(leg IN ('base','quote')), token_id INTEGER NOT NULL REFERENCES tokens(id),
          status TEXT NOT NULL CHECK(status IN ('pending','verified','rejected')),
          source TEXT NOT NULL CHECK(length(trim(source))>0), effective_at INTEGER NOT NULL,
          verified_at INTEGER, recorded_at INTEGER NOT NULL,
          CHECK((status='verified' AND verified_at IS NOT NULL AND verified_at<=recorded_at)
          OR (status!='verified' AND verified_at IS NULL))""")
    table("dex_pools", """chain_id INTEGER NOT NULL REFERENCES chains(id), address TEXT NOT NULL,
          exchange_id INTEGER NOT NULL REFERENCES exchanges(id), contract0 INTEGER NOT NULL REFERENCES token_contracts(id),
          contract1 INTEGER NOT NULL REFERENCES token_contracts(id), CHECK(contract0<>contract1), UNIQUE(chain_id,address)""")
    db.exec_driver_sql("""CREATE TRIGGER pool_identity BEFORE INSERT ON dex_pools WHEN
        (SELECT kind FROM exchanges WHERE id=NEW.exchange_id)<>'DEX' OR EXISTS
        (SELECT 1 FROM token_contracts WHERE id IN (NEW.contract0,NEW.contract1) AND chain_id<>NEW.chain_id)
        BEGIN SELECT RAISE(ABORT,'pool identity mismatch'); END""")
    table("collection_jobs", """name TEXT NOT NULL UNIQUE, source TEXT NOT NULL, endpoint TEXT NOT NULL,
          asset TEXT NOT NULL, cadence_seconds INTEGER NOT NULL CHECK(cadence_seconds>0),
          starts_at INTEGER NOT NULL, ends_at INTEGER CHECK(ends_at>=starts_at)""")
    table("raw_data_records", """job_id INTEGER REFERENCES collection_jobs(id), source TEXT, endpoint TEXT,
          asset TEXT, payload BLOB, event_time INTEGER, source_time INTEGER, received_at INTEGER NOT NULL,
          recorded_at INTEGER NOT NULL, status TEXT NOT NULL CHECK(status IN ('observed','partial','error','TEST')),
          version TEXT NOT NULL, content_hash TEXT, CHECK((payload IS NULL)=(content_hash IS NULL))""")
    for name, identity, values in [
        ("market_snapshots","pair_id INTEGER NOT NULL REFERENCES trading_pairs(id)", "price,volume"),
        ("token_supply_snapshots","token_id INTEGER NOT NULL REFERENCES tokens(id)", "circulating_supply,total_supply,market_cap"),
        ("liquidity_snapshots","pair_id INTEGER NOT NULL REFERENCES trading_pairs(id)", "bid_depth,ask_depth"),
        ("dex_pool_snapshots","pool_id INTEGER NOT NULL REFERENCES dex_pools(id)", "reserve0,reserve1,liquidity_usd")]:
        table(name, identity+", raw_id INTEGER NOT NULL REFERENCES raw_data_records(id), event_time INTEGER, recorded_at INTEGER NOT NULL, unit TEXT NOT NULL, version TEXT NOT NULL, "+", ".join(v+" TEXT" for v in values.split(",")))
        db.exec_driver_sql(f"CREATE INDEX ix_{name}_time ON {name}({identity.split()[0]},event_time)")
    table("collection_logs", """job_id INTEGER NOT NULL REFERENCES collection_jobs(id), recorded_at INTEGER NOT NULL,
          status TEXT NOT NULL CHECK(status IN ('success','failed','recovered')), detail TEXT""")
    table("data_quality_checks", """run_id TEXT NOT NULL, recorded_at INTEGER NOT NULL, rule TEXT NOT NULL,
          entity TEXT NOT NULL, entity_id INTEGER, detail TEXT NOT NULL""")
    table("system_events", "recorded_at INTEGER NOT NULL, kind TEXT NOT NULL, detail TEXT")
    for name,cols in [("raw_data_records","source,endpoint,asset,event_time,content_hash"),
                      ("raw_data_records","job_id,received_at"),("collection_logs","job_id,recorded_at"),
                      ("token_mappings","pair_id,leg,effective_at,recorded_at"),("data_quality_checks","run_id")]:
        db.exec_driver_sql(f"CREATE INDEX ix_{name}_{cols.split(',')[0]} ON {name}({cols})")
    for name in ("chains tokens token_contracts exchanges trading_pairs token_mappings dex_pools raw_data_records market_snapshots token_supply_snapshots liquidity_snapshots dex_pool_snapshots collection_logs data_quality_checks system_events").split():
        for action in ("UPDATE","DELETE"):
            db.exec_driver_sql(f"CREATE TRIGGER protect_{name}_{action} BEFORE {action} ON {name} BEGIN SELECT RAISE(ABORT,'append only'); END")

def downgrade():
    raise RuntimeError("Historical baseline cannot be dropped. Restore a versioned backup to a new file.")
