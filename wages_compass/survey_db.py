import sqlite3
import uuid
from pathlib import Path

_HERE = Path(__file__).parent
SURVEY_DB = _HERE / "data_processed" / "survey_demo.db"


def get_con():
    con = sqlite3.connect(SURVEY_DB)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    con = sqlite3.connect(SURVEY_DB)
    con.executescript("""
        CREATE TABLE IF NOT EXISTS campaigns (
            id          TEXT PRIMARY KEY,
            name        TEXT,
            template    TEXT,
            status      TEXT,
            created_at  TEXT
        );
        CREATE TABLE IF NOT EXISTS respondents (
            id          TEXT PRIMARY KEY,
            campaign_id TEXT,
            name        TEXT,
            email       TEXT,
            location    TEXT,
            role_type   TEXT
        );
        CREATE TABLE IF NOT EXISTS invitations (
            id            TEXT PRIMARY KEY,
            campaign_id   TEXT,
            respondent_id TEXT,
            token         TEXT UNIQUE,
            sent_at       TEXT,
            responded_at  TEXT
        );
        CREATE TABLE IF NOT EXISTS responses (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            invitation_id  TEXT,
            submitted_at   TEXT,
            answers        TEXT
        );
    """)
    con.commit()
    con.close()
