"""Associate scheduled observations with the expected normalized snapshot."""
from alembic import op
revision = "0002_quality_scope"
down_revision = "0001_foundation"
branch_labels = depends_on = None

def upgrade():
    db=op.get_bind()
    db.exec_driver_sql("""ALTER TABLE collection_jobs ADD COLUMN snapshot_table TEXT
        CHECK(snapshot_table IN ('market_snapshots','liquidity_snapshots','token_supply_snapshots','dex_pool_snapshots'))""")
    db.exec_driver_sql("""CREATE TRIGGER canonical_contract BEFORE INSERT ON token_contracts WHEN
        (SELECT family FROM chains WHERE id=NEW.chain_id)='evm' AND
        (length(NEW.address)<>42 OR substr(NEW.address,1,2)<>'0x' OR substr(NEW.address,3) GLOB '*[^0-9a-f]*')
        BEGIN SELECT RAISE(ABORT,'expected canonical EVM address'); END""")
    db.exec_driver_sql("""CREATE TRIGGER mapping_cex BEFORE INSERT ON token_mappings WHEN
        (SELECT e.kind FROM exchanges e JOIN trading_pairs p ON e.id=p.exchange_id WHERE p.id=NEW.pair_id)<>'CEX'
        BEGIN SELECT RAISE(ABORT,'expected CEX instrument'); END""")
    db.exec_driver_sql("""CREATE TRIGGER protect_collection_jobs_DELETE BEFORE DELETE ON collection_jobs
        BEGIN SELECT RAISE(ABORT,'retain schedule'); END""")
    db.exec_driver_sql("""CREATE TRIGGER protect_collection_jobs_UPDATE BEFORE UPDATE ON collection_jobs WHEN
        NOT (OLD.ends_at IS NULL AND NEW.ends_at IS NOT NULL AND OLD.id=NEW.id AND OLD.name=NEW.name
        AND OLD.source=NEW.source AND OLD.endpoint=NEW.endpoint AND OLD.asset=NEW.asset
        AND OLD.cadence_seconds=NEW.cadence_seconds AND OLD.starts_at=NEW.starts_at
        AND OLD.snapshot_table IS NEW.snapshot_table)
        BEGIN SELECT RAISE(ABORT,'close schedule and append new schedule'); END""")

def downgrade():
    raise RuntimeError("Restore an earlier backup into a new file to preserve historical schedules.")
