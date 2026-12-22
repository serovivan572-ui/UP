"""Small MySQL access layer. Credentials are supplied by the environment."""

import os
from contextlib import contextmanager

import mysql.connector
from flask import g


def open_connection():
    return mysql.connector.connect(
        host=os.getenv("REPAIR_DB_HOST", "127.0.0.1"),
        port=int(os.getenv("REPAIR_DB_PORT", "3306")),
        user=os.getenv("REPAIR_DB_USER", "technoservice_app"),
        password=os.getenv("REPAIR_DB_PASSWORD", ""),
        database=os.getenv("REPAIR_DB_NAME", "technoservice_repair_d1d2"),
        connection_timeout=5,
        autocommit=True,
        charset="utf8mb4",
    )


def connection():
    if "db" not in g:
        g.db = open_connection()
    return g.db


def close_connection(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def rows(sql, params=()):
    with contextmanager_cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def one(sql, params=()):
    with contextmanager_cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchone()


def execute(sql, params=()):
    with contextmanager_cursor() as cur:
        cur.execute(sql, params)
        return cur.lastrowid


def call(name, params=()):
    allowed = {
        "sp_create_request", "sp_assign_specialist", "sp_change_status",
        "sp_extend_deadline",
    }
    if name not in allowed:
        raise ValueError("Unknown stored procedure")
    with contextmanager_cursor() as cur:
        cur.execute(f"CALL {name}({','.join(['%s'] * len(params))})", params)
        result = cur.fetchone() if cur.with_rows else None
        while cur.nextset():
            if cur.with_rows:
                cur.fetchall()
        return result


@contextmanager
def contextmanager_cursor():
    cur = connection().cursor(dictionary=True)
    try:
        yield cur
    finally:
        cur.close()


@contextmanager
def transaction():
    db = connection()
    db.start_transaction()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
