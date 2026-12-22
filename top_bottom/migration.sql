CREATE TABLE IF NOT EXISTS bars (
 exchange TEXT NOT NULL, market TEXT NOT NULL, symbol TEXT NOT NULL, interval TEXT NOT NULL,
 time INTEGER NOT NULL, end INTEGER NOT NULL, open REAL NOT NULL, high REAL NOT NULL,
 low REAL NOT NULL, close REAL NOT NULL, volume REAL NOT NULL, quote REAL, trades INTEGER,
 buy REAL, confirmed INTEGER NOT NULL CHECK(confirmed IN (0,1)), received INTEGER NOT NULL,
 transport TEXT NOT NULL, raw TEXT NOT NULL,
 PRIMARY KEY(exchange,market,symbol,interval,time)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS reports (
 id TEXT PRIMARY KEY, created INTEGER NOT NULL, params TEXT NOT NULL, result TEXT NOT NULL
);
PRAGMA user_version=1;