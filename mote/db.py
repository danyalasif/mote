import sqlite3
from pathlib import Path


COLUMN_TYPES = (
    ('ts', 'INTEGER PRIMARY KEY'),
    ('pm25', 'INTEGER'),
    ('humidity', 'INTEGER'),
    ('temperature', 'REAL'),
    ('filter_life', 'INTEGER'),
    ('filter_days_left', 'INTEGER'),
    ('filter_used_days', 'INTEGER'),
    ('power', 'INTEGER'),
    ('mode', 'INTEGER'),
    ('fault', 'INTEGER'),
    ('favorite_level', 'INTEGER'),
    ('brightness', 'INTEGER'),
    ('motor_rpm', 'INTEGER'),
)

READING_COLUMNS = tuple(name for name, _kind in COLUMN_TYPES)


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._rpm_live = False

    def migrate(self) -> None:
        definitions = ', '.join(f'{name} {kind}' for name, kind in COLUMN_TYPES)
        with self._session() as conn:
            conn.execute(f'CREATE TABLE IF NOT EXISTS readings ({definitions})')

    def insert_reading(self, reading: dict) -> None:
        if reading.get('ts') is None:
            raise ValueError('reading is missing ts')
        names = ', '.join(READING_COLUMNS)
        placeholders = ', '.join('?' for _column in READING_COLUMNS)
        values = [reading.get(column) for column in READING_COLUMNS]
        with self._session() as conn:
            conn.execute(f'INSERT OR REPLACE INTO readings ({names}) VALUES ({placeholders})', values)

    def latest(self) -> dict | None:
        with self._session() as conn:
            row = conn.execute('SELECT * FROM readings ORDER BY ts DESC LIMIT 1').fetchone()
        if row is None:
            return None
        return {key: row[key] for key in row.keys()}

    def pm25_since(self, start: int) -> list[tuple[int, float]]:
        return self.series_since('pm25', start)

    def series_since(self, column: str, start: int) -> list[tuple[int, float]]:
        if column not in ('pm25', 'humidity', 'temperature', 'motor_rpm'):
            raise ValueError(f'unknown series {column}')
        with self._session() as conn:
            rows = conn.execute(
                f'SELECT ts, {column} AS value FROM readings WHERE ts >= ? AND {column} IS NOT NULL ORDER BY ts',
                (int(start),),
            ).fetchall()
        return [(int(row['ts']), float(row['value'])) for row in rows]

    def motor_rpm_varies(self) -> bool:
        if self._rpm_live:
            return True
        with self._session() as conn:
            row = conn.execute(
                'SELECT MIN(motor_rpm) AS lo, MAX(motor_rpm) AS hi FROM readings WHERE motor_rpm IS NOT NULL'
            ).fetchone()
        live = row['lo'] is not None and row['lo'] != row['hi']
        if live:
            self._rpm_live = True
        return live

    def connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA journal_mode=WAL')
        conn.execute('PRAGMA busy_timeout=5000')
        return conn

    def _session(self):
        return _Session(self.connect())


class _Session:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def __enter__(self) -> sqlite3.Connection:
        return self.conn

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            if exc_type is None:
                self.conn.commit()
            else:
                self.conn.rollback()
        finally:
            self.conn.close()
