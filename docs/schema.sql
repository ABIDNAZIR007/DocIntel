CREATE TABLE IF NOT EXISTS documents(id TEXT PRIMARY KEY, filename TEXT NOT NULL, ext TEXT NOT NULL, path TEXT NOT NULL, sha256 TEXT NOT NULL, size INTEGER NOT NULL, status TEXT NOT NULL, progress INTEGER NOT NULL DEFAULT 0, error TEXT, created REAL NOT NULL, updated REAL NOT NULL, attempts INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS documents_status ON documents(status,created);
CREATE INDEX IF NOT EXISTS documents_hash ON documents(sha256);
CREATE TABLE IF NOT EXISTS records(id INTEGER PRIMARY KEY AUTOINCREMENT, document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE, source TEXT NOT NULL, text TEXT NOT NULL, invoice TEXT NOT NULL, evidence TEXT NOT NULL, method TEXT NOT NULL, notes TEXT NOT NULL, issues TEXT NOT NULL, invoice_key TEXT, version INTEGER NOT NULL DEFAULT 1);
CREATE INDEX IF NOT EXISTS records_invoice_key ON records(invoice_key);
CREATE INDEX IF NOT EXISTS records_document ON records(document_id);
CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY,document_id TEXT NOT NULL REFERENCES documents(id),created REAL NOT NULL,event TEXT NOT NULL,detail TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS corrections(id INTEGER PRIMARY KEY,record_id INTEGER NOT NULL REFERENCES records(id) ON DELETE CASCADE,created REAL NOT NULL,reason TEXT NOT NULL,previous TEXT NOT NULL,current TEXT NOT NULL);
CREATE VIRTUAL TABLE IF NOT EXISTS search_index USING fts5(record_id UNINDEXED, content, tokenize='unicode61');
