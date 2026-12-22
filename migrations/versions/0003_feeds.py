"""Public feed observations, attempts and source-specific availability."""
from alembic import op
revision="0003_feeds"
down_revision="0002_quality_scope"
branch_labels=depends_on=None

def upgrade():
    db=op.get_bind()
    db.exec_driver_sql("""CREATE TABLE feed_attempts(id INTEGER PRIMARY KEY,job_id INTEGER NOT NULL REFERENCES collection_jobs(id),
      raw_id INTEGER REFERENCES raw_data_records(id), started_at INTEGER NOT NULL,received_at INTEGER NOT NULL,
      request TEXT NOT NULL,outcome TEXT NOT NULL, detail TEXT, items INTEGER NOT NULL, duplicates INTEGER NOT NULL)""")
    db.exec_driver_sql("""CREATE TABLE feed_observations(id INTEGER PRIMARY KEY,job_id INTEGER NOT NULL REFERENCES collection_jobs(id),
      raw_id INTEGER NOT NULL REFERENCES raw_data_records(id),asset_id TEXT,market_id TEXT NOT NULL,kind TEXT NOT NULL,
      event_time INTEGER,source_time INTEGER,received_at INTEGER NOT NULL,recorded_at INTEGER NOT NULL,
      data_status TEXT NOT NULL CHECK(data_status IN ('LIVE','HISTORICAL','TEST')),values_json TEXT NOT NULL,
      fact_key TEXT NOT NULL, pool_id INTEGER REFERENCES dex_pools(id),pair_id INTEGER REFERENCES trading_pairs(id),
      UNIQUE(job_id,fact_key))""")
    db.exec_driver_sql("""CREATE TABLE asset_relations(id INTEGER PRIMARY KEY,from_contract INTEGER NOT NULL REFERENCES token_contracts(id),
      to_contract INTEGER NOT NULL REFERENCES token_contracts(id),kind TEXT NOT NULL CHECK(kind IN ('wrapped','bridged','representation')),
      evidence TEXT NOT NULL CHECK(length(trim(evidence))>0), recorded_at INTEGER NOT NULL,CHECK(from_contract<>to_contract))""")
    for table in ("feed_observations","feed_attempts","asset_relations"):
        for action in ("UPDATE","DELETE"):
            db.exec_driver_sql(f"CREATE TRIGGER keep_{table}_{action} BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'append only'); END")
    db.exec_driver_sql("CREATE INDEX feed_time ON feed_observations(market_id,kind,event_time)")
    db.exec_driver_sql("CREATE INDEX attempt_time ON feed_attempts(job_id,received_at)")

def downgrade():
    raise RuntimeError("Restore a versioned backup to a new file.")
