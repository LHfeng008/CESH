CREATE TABLE IF NOT EXISTS derivative_snapshots (
 exchange TEXT NOT NULL, symbol TEXT NOT NULL, kind TEXT NOT NULL, received INTEGER NOT NULL,
 value TEXT NOT NULL, raw TEXT NOT NULL, PRIMARY KEY(exchange,symbol,kind,received)
) WITHOUT ROWID;
PRAGMA user_version=3;