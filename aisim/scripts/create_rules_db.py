"""Create the rules engine DuckDB database with all tables."""

import duckdb
import os


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS coefficients (
    name TEXT PRIMARY KEY,
    value REAL NOT NULL,
    default_value REAL NOT NULL,
    lower_bound REAL,
    upper_bound REAL,
    description TEXT
);

CREATE TABLE IF NOT EXISTS rules (
    id INTEGER PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    category TEXT NOT NULL,
    source_component TEXT NOT NULL,
    source_field TEXT NOT NULL,
    source_field_2 TEXT,
    source_component_2 TEXT,
    target_component TEXT NOT NULL,
    target_field TEXT NOT NULL,
    effect_type TEXT NOT NULL,
    threshold REAL DEFAULT 0,
    operator TEXT DEFAULT '>',
    coefficient_name TEXT REFERENCES coefficients(name),
    magnitude REAL DEFAULT 0,
    period REAL DEFAULT 365,
    floor_value REAL,
    min_value REAL,
    max_value REAL,
    scope TEXT DEFAULT 'same_entity',
    execution_order INTEGER DEFAULT 100,
    enabled BOOLEAN DEFAULT TRUE,
    description TEXT
);

CREATE TABLE IF NOT EXISTS event_rules (
    id INTEGER PRIMARY KEY,
    event_type TEXT NOT NULL,
    target_component TEXT NOT NULL,
    target_field TEXT NOT NULL,
    effect_type TEXT NOT NULL,
    coefficient_name TEXT REFERENCES coefficients(name),
    magnitude REAL DEFAULT 0,
    scope TEXT DEFAULT 'source_only',
    severity_key TEXT,
    magnitude_map TEXT,
    min_value REAL,
    max_value REAL,
    enabled BOOLEAN DEFAULT TRUE,
    description TEXT
);

CREATE TABLE IF NOT EXISTS threshold_rules (
    id INTEGER PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    source_component TEXT NOT NULL,
    source_field TEXT NOT NULL,
    operator TEXT NOT NULL,
    threshold REAL NOT NULL,
    source_field_2 TEXT,
    source_component_2 TEXT,
    operator_2 TEXT,
    threshold_2 REAL,
    condition_logic TEXT DEFAULT 'AND',
    emit_event TEXT NOT NULL,
    cooldown_days REAL DEFAULT 30,
    enabled BOOLEAN DEFAULT TRUE,
    description TEXT
);

CREATE TABLE IF NOT EXISTS entities (
    id INTEGER PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    entity_type TEXT NOT NULL,
    metadata TEXT
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    tick REAL NOT NULL,
    date TEXT,
    event_type TEXT NOT NULL,
    source TEXT NOT NULL,
    target TEXT,
    payload TEXT,
    priority INTEGER DEFAULT 1
);
"""


def create_database(db_path: str) -> None:
    """Create or reset the rules engine database."""
    os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
    con = duckdb.connect(db_path)
    for statement in SCHEMA_SQL.split(";"):
        statement = statement.strip()
        if statement:
            con.execute(statement)
    con.close()


if __name__ == "__main__":
    import sys
    path = sys.argv[1] if len(sys.argv) > 1 else "data/simulation.duckdb"
    create_database(path)
    print(f"Created rules database at {path}")
