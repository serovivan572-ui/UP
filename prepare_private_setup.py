"""Prepare local credentials and a one-time SQL file for Workbench.

Run once. The private directory is excluded from Git. Passwords are random and
never printed to the console. Keep the directory accessible to this Windows user.
"""

from pathlib import Path
from secrets import token_urlsafe
from werkzeug.security import generate_password_hash


ROOT = Path(__file__).resolve().parent
PRIVATE = ROOT / "private"
PRIVATE.mkdir(exist_ok=True)
if (PRIVATE / "app.env").exists():
    raise SystemExit("Настройки уже существуют; повторная генерация запрещена.")

app_password = token_urlsafe(30)
admin_password = token_urlsafe(30)
backup_password = token_urlsafe(30)
secret = token_urlsafe(48)
ui_admin_password = token_urlsafe(18)
ui_manager_password = token_urlsafe(18)
ui_specialist_password = token_urlsafe(18)
ui_admin_hash = generate_password_hash(ui_admin_password)
ui_manager_hash = generate_password_hash(ui_manager_password)
ui_specialist_hash = generate_password_hash(ui_specialist_password)


def sql_quote(value):
    return "'" + value.replace("'", "''") + "'"


(PRIVATE / "app.env").write_text(
    "REPAIR_DB_HOST=127.0.0.1\nREPAIR_DB_PORT=3306\n"
    "REPAIR_DB_NAME=technoservice_repair_d1d2\n"
    "REPAIR_DB_USER=technoservice_app\n"
    f"REPAIR_DB_PASSWORD={app_password}\nREPAIR_SECRET_KEY={secret}\n",
    encoding="utf-8",
)
(PRIVATE / "mysql_backup.cnf").write_text(
    "[client]\nuser=technoservice_backup\n"
    f"password={backup_password}\n", encoding="utf-8"
)
(PRIVATE / "mysql_admin.cnf").write_text(
    "[client]\nuser=technoservice_admin\n"
    f"password={admin_password}\n", encoding="utf-8"
)
(PRIVATE / "initial_credentials.txt").write_text(
    "Учетные записи приложения (сохраните в безопасном месте):\n"
    f"Администратор: ts_admin / {ui_admin_password}\n"
    f"Менеджер: demo_manager_2026 / {ui_manager_password}\n"
    f"Специалист: demo_specialist_2026 / {ui_specialist_password}\n"
    "\nУчетные записи MySQL:\n"
    f"Администратор схемы: technoservice_admin / {admin_password}\n"
    f"Резервирование: technoservice_backup / {backup_password}\n",
    encoding="utf-8",
)

sql = f"""-- Однократная локальная настройка. Содержит секреты; не публиковать.
CREATE USER IF NOT EXISTS 'technoservice_admin'@'localhost' IDENTIFIED BY {sql_quote(admin_password)};
ALTER USER 'technoservice_admin'@'localhost' IDENTIFIED BY {sql_quote(admin_password)};
GRANT ALL PRIVILEGES ON technoservice_repair_d1d2.* TO 'technoservice_admin'@'localhost';
CREATE USER IF NOT EXISTS 'technoservice_app'@'localhost' IDENTIFIED BY {sql_quote(app_password)};
ALTER USER 'technoservice_app'@'localhost' IDENTIFIED BY {sql_quote(app_password)};
GRANT SELECT, INSERT, UPDATE, DELETE, EXECUTE ON technoservice_repair_d1d2.* TO 'technoservice_app'@'localhost';
CREATE USER IF NOT EXISTS 'technoservice_backup'@'localhost' IDENTIFIED BY {sql_quote(backup_password)};
ALTER USER 'technoservice_backup'@'localhost' IDENTIFIED BY {sql_quote(backup_password)};
GRANT SELECT, SHOW VIEW, TRIGGER, EVENT ON technoservice_repair_d1d2.* TO 'technoservice_backup'@'localhost';
GRANT SHOW_ROUTINE ON *.* TO 'technoservice_backup'@'localhost';
USE technoservice_repair_d1d2;
INSERT INTO app_user(full_name,login,password_hash,role_code)
VALUES('Администратор системы','ts_admin',{sql_quote(ui_admin_hash)},'admin')
ON DUPLICATE KEY UPDATE password_hash={sql_quote(ui_admin_hash)},role_code='admin',is_active=1;
INSERT INTO app_user(full_name,login,password_hash,role_code)
VALUES('Менеджер','demo_manager_2026',{sql_quote(ui_manager_hash)},'manager')
ON DUPLICATE KEY UPDATE password_hash={sql_quote(ui_manager_hash)},role_code='manager',is_active=1;
INSERT INTO app_user(full_name,login,password_hash,role_code)
VALUES('Специалист','demo_specialist_2026',{sql_quote(ui_specialist_hash)},'specialist')
ON DUPLICATE KEY UPDATE password_hash={sql_quote(ui_specialist_hash)},role_code='specialist',is_active=1;
"""
(PRIVATE / "setup_accounts.sql").write_text(sql, encoding="utf-8")
print("Подготовлены локальные настройки и SQL для MySQL Workbench в private/.")
