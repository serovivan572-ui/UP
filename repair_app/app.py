"""Local Windows web application for the Technoservice repair workflow."""

import hmac
import io
import os
import re
import secrets
from datetime import datetime
from functools import wraps

import mysql.connector
import qrcode
from flask import (
    Flask, abort, flash, g, make_response, redirect, render_template,
    request, session, url_for,
)
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash

from . import db


def create_app(test_config=None):
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.config.update(
        SECRET_KEY=os.getenv("REPAIR_SECRET_KEY") or secrets.token_hex(32),
        MAX_CONTENT_LENGTH=1024 * 1024,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    if test_config:
        app.config.update(test_config)
    app.teardown_appcontext(db.close_connection)
    signer = URLSafeTimedSerializer(app.config["SECRET_KEY"], salt="feedback")

    def feedback_link(request_id):
        external = os.getenv("REPAIR_GOOGLE_FORM_URL")
        if external:
            return external
        path = url_for("public_feedback", token=signer.dumps(request_id))
        public_base = os.getenv("REPAIR_PUBLIC_URL", "").rstrip("/")
        return public_base + path if public_base else url_for(
            "public_feedback", token=signer.dumps(request_id), _external=True)

    def csrf_token():
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        return session["csrf"]

    app.jinja_env.globals["csrf_token"] = csrf_token
    app.jinja_env.globals["status_name"] = lambda x: {
        "pending": "В ожидании", "in_progress": "В работе", "done": "Выполнено",
    }.get(x, x)
    app.jinja_env.globals["priority_name"] = lambda x: {
        "low": "Низкий", "normal": "Обычный", "high": "Высокий", "critical": "Критический",
    }.get(x, x)

    @app.before_request
    def load_user_and_check_csrf():
        g.user = None
        if session.get("user_id"):
            try:
                g.user = db.one(
                    "SELECT user_id, full_name, login, role_code FROM app_user "
                    "WHERE user_id=%s AND is_active=1", (session["user_id"],)
                )
            except mysql.connector.Error:
                # The connection error handler provides a concise response.
                raise
            if not g.user:
                session.clear()
        if request.method == "POST":
            sent = request.form.get("csrf", "")
            if not hmac.compare_digest(sent, session.get("csrf", "")) or not sent:
                abort(400, "Форма устарела. Обновите страницу и повторите действие.")

    @app.context_processor
    def common_context():
        unread = 0
        if g.get("user"):
            try:
                unread = db.one(
                    "SELECT COUNT(*) AS n FROM notification "
                    "WHERE recipient_user_id=%s AND read_at IS NULL", (g.user["user_id"],)
                )["n"]
            except mysql.connector.Error:
                pass
        return {"current_user": g.get("user"), "unread_count": unread}

    def login_required(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if not g.user:
                return redirect(url_for("login", next=request.path))
            return view(*args, **kwargs)
        return wrapper

    def roles(*allowed):
        def decorator(view):
            @wraps(view)
            @login_required
            def wrapper(*args, **kwargs):
                if g.user["role_code"] not in allowed:
                    abort(403)
                return view(*args, **kwargs)
            return wrapper
        return decorator

    def require_assigned(request_id):
        if g.user["role_code"] in ("admin", "manager"):
            return
        if not db.one(
            "SELECT 1 FROM request_assignment WHERE request_id=%s AND specialist_id=%s",
            (request_id, g.user["user_id"]),
        ):
            abort(403)

    def integer(name, minimum=1):
        try:
            value = int(request.form.get(name, ""))
        except ValueError:
            raise ValueError(f"Поле «{name}» должно быть числом") from None
        if value < minimum:
            raise ValueError(f"Поле «{name}» должно быть не меньше {minimum}")
        return value

    def text(name, limit, required=True):
        value = request.form.get(name, "").strip()
        if required and not value:
            raise ValueError(f"Заполните поле «{name}»")
        if len(value) > limit:
            raise ValueError(f"Поле «{name}» слишком длинное")
        return value

    def date_value(name, required=False):
        value = request.form.get(name, "").strip()
        if not value:
            if required:
                raise ValueError(f"Заполните поле «{name}»")
            return None
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            raise ValueError(f"Некорректная дата в поле «{name}»") from None

    @app.errorhandler(mysql.connector.Error)
    def database_error(exc):
        app.logger.exception("MySQL error")
        if exc.errno in (1062, 1451, 1452, 3819, 1644):
            flash("Данные не сохранены: проверьте уникальность, связи и ограничения формы.", "error")
            return redirect(request.referrer or url_for("index"))
        return render_template("error.html", title="База данных недоступна",
                               message="Проверьте службу MySQL и настройки подключения."), 503

    @app.errorhandler(ValueError)
    def validation_error(exc):
        flash(str(exc), "error")
        return redirect(request.referrer or url_for("index"))

    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(400)
    def http_error(exc):
        return render_template("error.html", title=str(exc.code), message=exc.description), exc.code

    @app.errorhandler(500)
    def server_error(exc):
        app.logger.exception("Unexpected application error")
        return render_template("error.html", title="Ошибка приложения",
                               message="Операция не выполнена. Обратитесь к администратору."), 500

    @app.get("/login")
    def login():
        return render_template("login.html", next=request.args.get("next", ""))

    @app.post("/login")
    def login_post():
        username = text("login", 80)
        password = request.form.get("password", "")
        user = db.one("SELECT * FROM app_user WHERE login=%s AND is_active=1", (username,))
        valid = False
        if user:
            try:
                valid = check_password_hash(user["password_hash"], password)
            except (ValueError, TypeError):
                pass
        if not valid:
            flash("Неверный логин или пароль.", "error")
            return redirect(url_for("login"))
        session.clear()
        session["user_id"] = user["user_id"]
        session["csrf"] = secrets.token_urlsafe(32)
        dest = request.form.get("next", "")
        return redirect(dest if dest.startswith("/") and not dest.startswith("//") else url_for("index"))

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.get("/")
    @login_required
    def index():
        q = request.args.get("q", "").strip()[:100]
        status = request.args.get("status", "")
        priority = request.args.get("priority", "")
        clauses = []
        params = []
        if g.user["role_code"] == "specialist":
            clauses.append("EXISTS (SELECT 1 FROM request_assignment a2 "
                           "WHERE a2.request_id=v_request_register.request_id "
                           "AND a2.specialist_id=%s)")
            params.append(g.user["user_id"])
        if q:
            clauses.append("(request_number LIKE %s OR client_name LIKE %s OR model LIKE %s "
                           "OR serial_number LIKE %s OR primary_specialist LIKE %s)")
            params.extend([f"%{q}%"] * 5)
        if status in ("pending", "in_progress", "done"):
            clauses.append("status_code=%s")
            params.append(status)
        if priority in ("low", "normal", "high", "critical"):
            clauses.append("priority=%s")
            params.append(priority)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        try:
            page = max(1, int(request.args.get("page", "1")))
        except ValueError:
            page = 1
        count = db.one("SELECT COUNT(*) AS n FROM v_request_register" + where, tuple(params))["n"]
        items = db.rows(
            "SELECT * FROM v_request_register" + where +
            " ORDER BY created_at DESC, request_id DESC LIMIT 25 OFFSET %s",
            tuple(params + [(page - 1) * 25]),
        )
        return render_template("index.html", items=items, count=count, page=page,
                               pages=max(1, (count + 24) // 25), q=q, status=status,
                               priority=priority)

    @app.get("/requests/new")
    @roles("admin", "manager")
    def new_request():
        return render_template("new_request.html",
            clients=db.rows("SELECT client_id, full_name FROM client ORDER BY full_name"),
            equipment=db.rows("SELECT equipment_id, client_id, equipment_type, model, serial_number "
                              "FROM equipment ORDER BY model"),
            faults=db.rows("SELECT * FROM fault_type ORDER BY name"))

    @app.post("/requests/new")
    @roles("admin", "manager")
    def create_request():
        number = text("request_number", 30)
        priority = text("priority", 12)
        if priority not in ("low", "normal", "high", "critical"):
            raise ValueError("Неизвестный приоритет")
        result = db.call("sp_create_request", (
            number, integer("client_id"), integer("equipment_id"),
            integer("fault_type_id"), text("problem_description", 10000),
            priority, date_value("due_at"),
        ))
        flash("Заявка создана.", "success")
        return redirect(url_for("request_detail", request_id=result["request_id"]))

    @app.get("/requests/<int:request_id>")
    @login_required
    def request_detail(request_id):
        item = db.one("SELECT * FROM v_request_register WHERE request_id=%s", (request_id,))
        if not item:
            abort(404)
        require_assigned(request_id)
        return render_template("request_detail.html", item=item,
            assignments=db.rows("SELECT a.*, u.full_name FROM request_assignment a "
                                "JOIN app_user u ON u.user_id=a.specialist_id "
                                "WHERE request_id=%s ORDER BY assignment_kind", (request_id,)),
            specialists=db.rows("SELECT user_id, full_name FROM app_user "
                                "WHERE role_code='specialist' AND is_active=1 ORDER BY full_name"),
            comments=db.rows("SELECT c.*, u.full_name FROM request_comment c "
                             "JOIN app_user u ON u.user_id=c.author_id "
                             "WHERE c.request_id=%s ORDER BY c.created_at", (request_id,)),
            works=db.rows("SELECT w.*, u.full_name FROM repair_work w "
                          "JOIN app_user u ON u.user_id=w.specialist_id "
                          "WHERE w.request_id=%s ORDER BY w.performed_at", (request_id,)),
            parts=db.rows("SELECT p.*, w.request_id FROM part_usage p "
                          "JOIN repair_work w ON w.work_id=p.work_id WHERE w.request_id=%s", (request_id,)),
            history=db.rows("SELECT * FROM status_history WHERE request_id=%s "
                            "ORDER BY changed_at DESC", (request_id,)),
            extensions=db.rows("SELECT * FROM deadline_extension WHERE request_id=%s "
                               "ORDER BY recorded_at DESC", (request_id,)),
            feedback=db.one("SELECT * FROM service_feedback WHERE request_id=%s", (request_id,)),
            can_work=(g.user["role_code"] in ("admin", "manager") or bool(db.one(
                "SELECT 1 FROM request_assignment WHERE request_id=%s AND specialist_id=%s",
                (request_id, g.user["user_id"])))),
            feedback_url=feedback_link(request_id))

    @app.post("/requests/<int:request_id>/edit")
    @roles("admin", "manager")
    def edit_request(request_id):
        priority = text("priority", 12)
        if priority not in ("low", "normal", "high", "critical"):
            raise ValueError("Неизвестный приоритет")
        db.execute("UPDATE repair_request SET problem_description=%s, priority=%s "
                   "WHERE request_id=%s", (text("problem_description", 10000),
                   priority, request_id))
        flash("Заявка обновлена.", "success")
        return redirect(url_for("request_detail", request_id=request_id))

    @app.post("/requests/<int:request_id>/assign")
    @roles("admin", "manager")
    def assign(request_id):
        specialist_id = integer("specialist_id")
        kind = text("assignment_kind", 10)
        if kind not in ("primary", "helper"):
            raise ValueError("Выберите вид назначения")
        if kind == "primary":
            with db.transaction() as conn:
                cur = conn.cursor()
                try:
                    cur.execute("DELETE FROM request_assignment WHERE request_id=%s "
                                "AND assignment_kind='primary'", (request_id,))
                    cur.execute("DELETE FROM request_assignment WHERE request_id=%s "
                                "AND specialist_id=%s AND assignment_kind='helper'",
                                (request_id, specialist_id))
                    cur.execute("CALL sp_assign_specialist(%s,%s,%s,%s)",
                                (request_id, specialist_id, g.user["user_id"], kind))
                    while cur.nextset():
                        if cur.with_rows:
                            cur.fetchall()
                finally:
                    cur.close()
        else:
            db.call("sp_assign_specialist", (request_id, specialist_id, g.user["user_id"], kind))
        flash("Специалист назначен.", "success")
        return redirect(url_for("request_detail", request_id=request_id))

    @app.post("/requests/<int:request_id>/status")
    @login_required
    def change_status(request_id):
        require_assigned(request_id)
        status = text("status", 20)
        if status not in ("pending", "in_progress", "done"):
            raise ValueError("Неизвестный статус")
        db.call("sp_change_status", (request_id, status))
        flash("Статус изменен.", "success")
        return redirect(url_for("request_detail", request_id=request_id))

    @app.post("/requests/<int:request_id>/comments")
    @login_required
    def add_comment(request_id):
        require_assigned(request_id)
        db.execute("INSERT INTO request_comment(request_id,author_id,comment_text) "
                   "VALUES(%s,%s,%s)", (request_id, g.user["user_id"], text("comment", 10000)))
        return redirect(url_for("request_detail", request_id=request_id))

    @app.post("/requests/<int:request_id>/works")
    @login_required
    def add_work(request_id):
        require_assigned(request_id)
        if g.user["role_code"] != "specialist":
            raise ValueError("Запись о работе добавляет специалист")
        db.execute("INSERT INTO repair_work(request_id,specialist_id,work_description,"
                   "failure_cause,minutes_spent,labor_cost) VALUES(%s,%s,%s,%s,%s,%s)",
                   (request_id, g.user["user_id"], text("work_description", 10000),
                    text("failure_cause", 500, required=False), integer("minutes_spent"),
                    request.form.get("labor_cost", "0")))
        flash("Работа сохранена.", "success")
        return redirect(url_for("request_detail", request_id=request_id))

    @app.post("/requests/<int:request_id>/parts")
    @login_required
    def add_part(request_id):
        require_assigned(request_id)
        work_id = integer("work_id")
        work = db.one("SELECT specialist_id FROM repair_work WHERE work_id=%s AND request_id=%s",
                      (work_id, request_id))
        if not work or (g.user["role_code"] == "specialist" and
                        work["specialist_id"] != g.user["user_id"]):
            abort(403)
        db.execute("INSERT INTO part_usage(work_id,part_name,quantity,unit_cost) "
                   "VALUES(%s,%s,%s,%s)", (work_id, text("part_name", 150),
                   request.form.get("quantity", ""), request.form.get("unit_cost", "")))
        flash("Деталь учтена.", "success")
        return redirect(url_for("request_detail", request_id=request_id))

    @app.post("/requests/<int:request_id>/extend")
    @roles("manager")
    def extend_deadline(request_id):
        db.call("sp_extend_deadline", (request_id, g.user["user_id"],
                date_value("new_due_at", required=True), text("reason", 500),
                date_value("client_approved_at", required=True),
                text("agreement_reference", 255)))
        flash("Новый срок согласован и сохранен.", "success")
        return redirect(url_for("request_detail", request_id=request_id))

    @app.get("/requests/<int:request_id>/qr.png")
    @login_required
    def feedback_qr(request_id):
        item = db.one("SELECT status_code FROM repair_request WHERE request_id=%s", (request_id,))
        if not item or item["status_code"] != "done":
            abort(404)
        url = feedback_link(request_id)
        image = qrcode.make(url)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        response = make_response(buffer.getvalue())
        response.headers["Content-Type"] = "image/png"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.route("/feedback/<token>", methods=["GET", "POST"])
    def public_feedback(token):
        try:
            request_id = signer.loads(token, max_age=60 * 60 * 24 * 30)
        except (BadSignature, SignatureExpired):
            abort(404)
        item = db.one("SELECT request_id, request_number, client_id, status_code "
                      "FROM repair_request WHERE request_id=%s", (request_id,))
        if not item or item["status_code"] != "done":
            abort(404)
        if request.method == "POST":
            rating = integer("rating")
            if rating > 5:
                raise ValueError("Оценка должна быть от 1 до 5")
            db.execute("INSERT INTO service_feedback(request_id,client_id,rating,comment_text) "
                       "VALUES(%s,%s,%s,%s)", (request_id, item["client_id"], rating,
                       text("comment", 1000, required=False)))
            return render_template("feedback.html", item=item, saved=True)
        saved = db.one("SELECT 1 FROM service_feedback WHERE request_id=%s", (request_id,))
        return render_template("feedback.html", item=item, saved=bool(saved))

    @app.get("/statistics")
    @login_required
    def statistics():
        if g.user["role_code"] == "specialist":
            abort(403)
        return render_template("statistics.html",
            summary=db.one("SELECT * FROM v_service_statistics"),
            faults=db.rows("SELECT * FROM v_fault_statistics ORDER BY request_count DESC"))

    @app.get("/notifications")
    @login_required
    def notifications():
        return render_template("notifications.html", items=db.rows(
            "SELECT n.*,r.request_number FROM notification n "
            "JOIN repair_request r ON r.request_id=n.request_id "
            "WHERE n.recipient_user_id=%s ORDER BY n.created_at DESC LIMIT 100",
            (g.user["user_id"],)))

    @app.post("/notifications/<int:notification_id>/read")
    @login_required
    def read_notification(notification_id):
        db.execute("UPDATE notification SET read_at=NOW() WHERE notification_id=%s "
                   "AND recipient_user_id=%s", (notification_id, g.user["user_id"]))
        return redirect(url_for("notifications"))

    @app.get("/clients/new")
    @roles("admin", "manager")
    def new_client():
        return render_template("simple_form.html", title="Новый клиент", action="create_client",
                               fields=[("full_name", "ФИО", "text"), ("email", "Эл. почта", "email"),
                                       ("phone", "Телефон", "text")])

    @app.post("/clients/new")
    @roles("admin", "manager")
    def create_client():
        email = text("email", 254, required=False) or None
        phone = text("phone", 32, required=False) or None
        if not (email or phone):
            raise ValueError("Укажите почту или телефон")
        if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise ValueError("Некорректный адрес почты")
        db.execute("INSERT INTO client(full_name,email,phone) VALUES(%s,%s,%s)",
                   (text("full_name", 150), email, phone))
        flash("Клиент добавлен.", "success")
        return redirect(url_for("new_equipment"))

    @app.get("/equipment/new")
    @roles("admin", "manager")
    def new_equipment():
        return render_template("new_equipment.html", clients=db.rows(
            "SELECT client_id, full_name FROM client ORDER BY full_name"))

    @app.post("/equipment/new")
    @roles("admin", "manager")
    def create_equipment():
        db.execute("INSERT INTO equipment(client_id,equipment_type,model,serial_number) "
                   "VALUES(%s,%s,%s,%s)", (integer("client_id"),
                   text("equipment_type", 100), text("model", 120), text("serial_number", 120)))
        flash("Оборудование добавлено.", "success")
        return redirect(url_for("new_request"))

    @app.get("/faults/new")
    @roles("admin", "manager")
    def new_fault():
        return render_template("simple_form.html", title="Тип неисправности", action="create_fault",
                               fields=[("name", "Название", "text")])

    @app.post("/faults/new")
    @roles("admin", "manager")
    def create_fault():
        db.execute("INSERT INTO fault_type(name) VALUES(%s)", (text("name", 120),))
        return redirect(url_for("new_request"))

    @app.get("/admin")
    @roles("admin")
    def admin_panel():
        return render_template("admin.html", users=db.rows(
            "SELECT user_id,full_name,login,role_code,is_active FROM app_user ORDER BY user_id"),
            settings=db.rows("SHOW GLOBAL VARIABLES WHERE Variable_name IN "
                             "('general_log','slow_query_log','log_output','log_error','log_bin')"))

    @app.post("/admin/users")
    @roles("admin")
    def create_user():
        role = text("role_code", 20)
        password = request.form.get("password", "")
        if role not in ("admin", "manager", "specialist"):
            raise ValueError("Неизвестная роль")
        if len(password) < 12:
            raise ValueError("Пароль должен содержать не меньше 12 символов")
        db.execute("INSERT INTO app_user(full_name,login,password_hash,role_code) "
                   "VALUES(%s,%s,%s,%s)", (text("full_name", 150), text("login", 80),
                   generate_password_hash(password), role))
        flash("Пользователь создан.", "success")
        return redirect(url_for("admin_panel"))

    @app.post("/admin/users/<int:user_id>/toggle")
    @roles("admin")
    def toggle_user(user_id):
        if user_id == g.user["user_id"]:
            raise ValueError("Свою учетную запись отключить нельзя")
        db.execute("UPDATE app_user SET is_active=NOT is_active WHERE user_id=%s", (user_id,))
        return redirect(url_for("admin_panel"))

    @app.post("/admin/users/<int:user_id>/password")
    @roles("admin")
    def reset_password(user_id):
        password = request.form.get("password", "")
        if len(password) < 12:
            raise ValueError("Пароль должен содержать не меньше 12 символов")
        db.execute("UPDATE app_user SET password_hash=%s WHERE user_id=%s",
                   (generate_password_hash(password), user_id))
        flash("Пароль обновлен.", "success")
        return redirect(url_for("admin_panel"))

    @app.get("/help")
    @login_required
    def help_page():
        return render_template("help.html")

    @app.route("/track", methods=["GET", "POST"])
    def track():
        item = None
        events = []
        if request.method == "POST":
            number = text("request_number", 30)
            contact = text("contact", 254)
            item = db.one("SELECT r.request_id,r.request_number,r.status_code,r.due_at "
                          "FROM repair_request r JOIN client c ON c.client_id=r.client_id "
                          "WHERE r.request_number=%s AND (c.email=%s OR c.phone=%s)",
                          (number, contact, contact))
            if item:
                events = db.rows("SELECT event_code,message_text,created_at FROM notification "
                                 "WHERE request_id=%s AND recipient_client_id IS NOT NULL "
                                 "ORDER BY created_at DESC", (item["request_id"],))
            else:
                flash("Заявка с такими данными не найдена.", "error")
        return render_template("track.html", item=item, events=events)

    return app


if __name__ == "__main__":
    create_app().run(host=os.getenv("REPAIR_BIND_HOST", "127.0.0.1"),
                     port=int(os.getenv("REPAIR_PORT", "5000")), debug=False)
