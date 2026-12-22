"""Focused role, filter, and CSRF check against the local practice database."""

import os
from pathlib import Path

import mysql.connector

ROOT = Path(__file__).resolve().parent
for line in (ROOT / "private" / "app.env").read_text(encoding="utf-8").splitlines():
    key, value = line.split("=", 1)
    os.environ[key] = value

from repair_app import db  # noqa: E402
from repair_app.app import create_app  # noqa: E402

lines = (ROOT / "private" / "initial_credentials.txt").read_text(
    encoding="utf-8").splitlines()
passwords = {line.split(": ", 1)[1].split(" / ")[0]: line.rsplit(" / ", 1)[1]
             for line in lines[1:4]}
app = create_app({"TESTING": True})
client = app.test_client()


def csrf():
    with client.session_transaction() as state:
        return state["csrf"]


def login(name):
    client.get("/login")
    assert client.post("/login", data={"csrf": csrf(), "login": name,
                                       "password": passwords[name]}).status_code == 302


def logout():
    assert client.post("/logout", data={"csrf": csrf()}).status_code == 302


connection = db.open_connection()
cur = connection.cursor(dictionary=True)
try:
    cur.execute("SELECT client_id,equipment_id,fault_type_id FROM repair_request "
                "WHERE request_number='ITEST-20261222-001'")
    ids = cur.fetchone()
    number = "ITEST-UNASSIGNED-20261222"
    login("ts_admin")
    result = client.post("/requests/new", data={"csrf": csrf(), "request_number": number,
        "client_id": ids["client_id"], "equipment_id": ids["equipment_id"],
        "fault_type_id": ids["fault_type_id"],
        "problem_description": "Проверка ограничения доступа", "priority": "normal"})
    assert result.status_code == 302
    cur.execute("SELECT request_id FROM repair_request WHERE request_number=%s", (number,))
    request_id = cur.fetchone()["request_id"]
    assert number.encode() in client.get("/?q=UNASSIGNED").data
    assert b"ITEST-20261222-001" in client.get(
        "/?q=ITEST-20261222&status=done&priority=high").data
    assert b"ITEST-20261222-001" not in client.get(
        "/?q=ITEST-20261222&status=pending&priority=high").data
    logout()
    login("demo_specialist_2026")
    assert number.encode() not in client.get("/?q=UNASSIGNED").data
    assert client.get(f"/requests/{request_id}").status_code == 403
    assert client.post(f"/requests/{request_id}/status",
                       data={"csrf": csrf(), "status": "in_progress"}).status_code == 403
    assert client.get("/statistics").status_code == 403
    assert client.post("/logout", data={}).status_code == 400
    try:
        cur.execute("SELECT COUNT(*) FROM technoservice_ops.v_log_dml")
    except mysql.connector.Error as exc:
        assert exc.errno == 1142, exc
    else:
        raise AssertionError("Application database account can read operations logs")
    print("Role, combined filters, CSRF, and log access checks passed; unassigned request", number)
finally:
    cur.close()
    connection.close()
