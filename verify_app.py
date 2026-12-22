"""One-time end-to-end check using fabricated data and the real MySQL server."""

import json
import os
from datetime import datetime, timedelta
from pathlib import Path

from itsdangerous import URLSafeTimedSerializer

ROOT = Path(__file__).resolve().parent
for line in (ROOT / "private" / "app.env").read_text(encoding="utf-8").splitlines():
    key, value = line.split("=", 1)
    os.environ[key] = value

from repair_app import db  # noqa: E402
from repair_app.app import create_app  # noqa: E402

app = create_app({"TESTING": True})
credentials = (ROOT / "private" / "initial_credentials.txt").read_text(
    encoding="utf-8").splitlines()
passwords = {line.split(": ", 1)[1].split(" / ")[0]: line.rsplit(" / ", 1)[1]
             for line in credentials[1:4]}
http = app.test_client()


def csrf():
    with http.session_transaction() as state:
        return state["csrf"]


def login(name):
    http.get("/login")
    result = http.post("/login", data={"csrf": csrf(), "login": name,
                                       "password": passwords[name]})
    assert result.status_code == 302, (name, result.status_code)


def logout():
    result = http.post("/logout", data={"csrf": csrf()})
    assert result.status_code == 302


def post(path, values):
    result = http.post(path, data={"csrf": csrf(), **values}, follow_redirects=True)
    assert result.status_code == 200, (path, result.status_code)
    return result


with app.app_context():
    connection = db.open_connection()
    cur = connection.cursor(dictionary=True)
    try:
        login("ts_admin")
        assert http.get("/").status_code == 200
        assert http.get("/admin").status_code == 200
        assert http.get("/help").status_code == 200
        post("/clients/new", {"full_name": "Тест Клиент 2026",
                              "email": "integration.2026@example.invalid", "phone": ""})
        cur.execute("SELECT client_id FROM client WHERE email=%s",
                    ("integration.2026@example.invalid",))
        client_id = cur.fetchone()["client_id"]
        serial = "INT-SN-20261222"
        post("/equipment/new", {"client_id": client_id, "equipment_type": "Ноутбук",
                                "model": "Учебная модель", "serial_number": serial})
        cur.execute("SELECT equipment_id FROM equipment WHERE serial_number=%s", (serial,))
        equipment_id = cur.fetchone()["equipment_id"]
        cur.execute("SELECT fault_type_id FROM fault_type ORDER BY fault_type_id LIMIT 1")
        fault_id = cur.fetchone()["fault_type_id"]
        request_number = "ITEST-20261222-001"
        due = datetime.now() + timedelta(days=1)
        post("/requests/new", {"request_number": request_number, "client_id": client_id,
                               "equipment_id": equipment_id, "fault_type_id": fault_id,
                               "problem_description": "Учебная проверка приложения",
                               "priority": "high", "due_at": due.strftime("%Y-%m-%dT%H:%M")})
        cur.execute("SELECT request_id FROM repair_request WHERE request_number=%s",
                    (request_number,))
        request_id = cur.fetchone()["request_id"]
        logout()

        login("demo_manager_2026")
        cur.execute("SELECT user_id FROM app_user WHERE login='demo_specialist_2026'")
        specialist_id = cur.fetchone()["user_id"]
        post(f"/requests/{request_id}/assign",
             {"specialist_id": specialist_id, "assignment_kind": "primary"})
        post(f"/requests/{request_id}/extend", {
            "new_due_at": (due + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"),
            "reason": "Ожидание согласованной детали",
            "client_approved_at": datetime.now().strftime("%Y-%m-%dT%H:%M"),
            "agreement_reference": "Учебный акт согласования ITEST-001",
        })
        assert http.get("/statistics").status_code == 200
        logout()

        login("demo_specialist_2026")
        assert http.get("/admin").status_code == 403
        assert request_number.encode() in http.get("/?q=ITEST-20261222").data
        post(f"/requests/{request_id}/status", {"status": "in_progress"})
        post(f"/requests/{request_id}/comments", {"comment": "Проведена диагностика"})
        post(f"/requests/{request_id}/works", {
            "work_description": "Заменен разъем питания", "failure_cause": "Износ разъема",
            "minutes_spent": 60, "labor_cost": "1000.00",
        })
        cur.execute("SELECT work_id FROM repair_work WHERE request_id=%s", (request_id,))
        work_id = cur.fetchone()["work_id"]
        post(f"/requests/{request_id}/parts", {
            "work_id": work_id, "part_name": "Разъем питания", "quantity": "1",
            "unit_cost": "400.00",
        })
        post(f"/requests/{request_id}/status", {"status": "done"})
        qr = http.get(f"/requests/{request_id}/qr.png")
        assert qr.status_code == 200 and qr.data.startswith(b"\x89PNG")
        assert http.get("/notifications").status_code == 200
        logout()

        http.get("/track")
        tracking = post("/track", {"request_number": request_number,
                                   "contact": "integration.2026@example.invalid"})
        assert "Выполнено".encode() in tracking.data
        token = URLSafeTimedSerializer(app.config["SECRET_KEY"],
                                       salt="feedback").dumps(request_id)
        assert http.get(f"/feedback/{token}").status_code == 200
        post(f"/feedback/{token}", {"rating": "5", "comment": "Проверка формы"})
        cur.execute("SELECT status_code FROM repair_request WHERE request_id=%s", (request_id,))
        assert cur.fetchone()["status_code"] == "done"
        checks = {}
        for table in ("request_assignment", "request_comment", "repair_work",
                      "part_usage", "status_history", "notification",
                      "deadline_extension", "service_feedback"):
            if table == "part_usage":
                cur.execute("SELECT COUNT(*) AS n FROM part_usage WHERE work_id=%s", (work_id,))
            else:
                cur.execute(f"SELECT COUNT(*) AS n FROM {table} WHERE request_id=%s",
                            (request_id,))
            checks[table] = cur.fetchone()["n"]
        evidence = {"request_number": request_number, "request_id": request_id,
                    "status": "done", "qr_png_bytes": len(qr.data),
                    "workflow_rows": checks, "checked_at": datetime.now().isoformat()}
        (ROOT / "evidence_app.json").write_text(json.dumps(evidence, ensure_ascii=False,
                                              indent=2), encoding="utf-8")
        print(json.dumps(evidence, ensure_ascii=False, indent=2))
    finally:
        cur.close()
        connection.close()
