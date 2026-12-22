CREATE TABLE IF NOT EXISTS alert_rules (
 id INTEGER PRIMARY KEY, exchange TEXT NOT NULL, market TEXT NOT NULL, symbol TEXT NOT NULL,
 direction TEXT NOT NULL, price REAL NOT NULL, created INTEGER NOT NULL, triggered INTEGER, observed REAL
);
PRAGMA user_version=2;