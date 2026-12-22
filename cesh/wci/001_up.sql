CREATE TABLE whale_wallets (
    address TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    study_group TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','paused','blacklisted')),
    priority INTEGER NOT NULL DEFAULT 0,
    updated_at INTEGER NOT NULL
);
CREATE TABLE whale_wallet_sources (
    address TEXT NOT NULL REFERENCES whale_wallets(address),
    source TEXT NOT NULL,
    source_name TEXT,
    source_group TEXT,
    PRIMARY KEY (address,source)
);
CREATE TABLE whale_observations (
    address TEXT NOT NULL REFERENCES whale_wallets(address),
    endpoint TEXT NOT NULL,
    event_key TEXT NOT NULL,
    event_time INTEGER NOT NULL,
    received_at INTEGER,
    source TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    quality TEXT NOT NULL,
    payload TEXT NOT NULL,
    PRIMARY KEY (address,endpoint,event_key)
);
CREATE INDEX whale_observations_time ON whale_observations(address,endpoint,event_time);
CREATE TABLE whale_data_quality (
    id INTEGER PRIMARY KEY,
    address TEXT NOT NULL REFERENCES whale_wallets(address),
    endpoint TEXT NOT NULL,
    received_at INTEGER NOT NULL,
    status TEXT NOT NULL,
    item_count INTEGER,
    oldest_event INTEGER,
    newest_event INTEGER,
    note TEXT
);
