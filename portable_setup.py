"""One-time setup of a local MySQL database for the USB copy on a Windows laptop."""

import getpass
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent
SCHEMA_NAME = "technoservice_repair_d1d2"


def find_mysql_client():
    configured = os.environ.get("UP_MYSQL_EXE", "")
    candidates = [Path(configured)] if configured else []
    found = shutil.which("mysql.exe") or shutil.which("mysql")
    if found:
        candidates.append(Path(found))
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        if base:
            candidates.extend(sorted(Path(base, "MySQL").glob("MySQL Server */bin/mysql.exe"), reverse=True))
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    entered = input("Путь к mysql.exe (из папки MySQL Server\\bin): ").strip().strip('"')
    candidate = Path(entered)
    if not candidate.is_file():
        raise RuntimeError("mysql.exe не найден. Проверьте установку MySQL Server на ноутбуке.")
    return candidate.resolve()


def option_file(user, password, host, port):
    def quoted(value):
        return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'

    return ("[client]\n"
            f"user={quoted(user)}\n"
            f"password={quoted(password)}\n"
            f"host={quoted(host)}\n"
            f"port={port}\n")


def mysql_query(mysql_exe, settings_file, query, timeout=120):
    command = [str(mysql_exe), f"--defaults-file={settings_file}",
               "--default-character-set=utf8mb4", "--batch", "--skip-column-names"]
    completed = subprocess.run(command, input=query, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, timeout=timeout, cwd=ROOT)
    if completed.returncode:
        error = completed.stderr.decode("utf-8", "replace").strip()
        raise RuntimeError(error or f"mysql.exe завершился с кодом {completed.returncode}")
    return completed.stdout.decode("utf-8", "replace").strip()


def read_settings():
    values = {}
    for line in (ROOT / "private" / "app.env").read_text(encoding="utf-8").splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            values[key] = value
    return values


def main():
    if sys.version_info < (3, 10):
        raise RuntimeError("Нужен Python 3.10 или новее.")
    mysql_exe = find_mysql_client()
    print(f"Найден MySQL: {mysql_exe}")
    admin_user = input("Учётная запись администратора MySQL [root]: ").strip() or "root"
    entered_port = input("Порт MySQL на ноутбуке [3306]: ").strip() or "3306"
    try:
        port = int(entered_port)
    except ValueError as exc:
        raise RuntimeError("Порт MySQL должен быть числом.") from exc
    if not 1 <= port <= 65535:
        raise RuntimeError("Порт MySQL должен быть в диапазоне 1–65535.")
    password = getpass.getpass(f"Пароль MySQL для {admin_user} (не отображается): ")

    with tempfile.TemporaryDirectory(prefix="up_mysql_") as temporary:
        settings_file = Path(temporary, "admin.cnf")
        settings_file.write_text(option_file(admin_user, password, "127.0.0.1", port),
                                 encoding="utf-8")
        password = None
        version = mysql_query(mysql_exe, settings_file, b"SELECT VERSION();\n", timeout=15)
        print(f"Подключение к MySQL подтверждено: {version}")
        if "MariaDB" in version or int(version.split(".", 1)[0]) < 8:
            raise RuntimeError("Для схемы нужен MySQL Server 8 или новее.")

        already_exists = bool(mysql_query(mysql_exe, settings_file,
                              f"SHOW DATABASES LIKE '{SCHEMA_NAME}';\n".encode(), timeout=15))
        private_file = ROOT / "private" / "app.env"
        if already_exists and not private_file.exists():
            answer = input("Такая база уже существует. Продолжить без удаления её данных? [д/Н]: ").strip().lower()
            if answer not in ("д", "да", "y", "yes"):
                raise RuntimeError("Подготовка остановлена: существующая база не изменена.")

        print("Создаю или проверяю таблицы, представления и процедуры...")
        mysql_query(mysql_exe, settings_file,
                    (ROOT / "technoservice_repair_d1d2.sql").read_bytes(), timeout=180)

        if not private_file.exists():
            subprocess.run([sys.executable, str(ROOT / "prepare_private_setup.py")],
                           cwd=ROOT, check=True)
        settings = read_settings()
        if settings.get("REPAIR_DB_PORT") != str(port):
            content = private_file.read_text(encoding="utf-8")
            content = content.replace(f"REPAIR_DB_PORT={settings.get('REPAIR_DB_PORT', '3306')}",
                                      f"REPAIR_DB_PORT={port}")
            private_file.write_text(content, encoding="utf-8")
            settings = read_settings()

        print("Настраиваю локальные учётные записи и права...")
        mysql_query(mysql_exe, settings_file,
                    (ROOT / "private" / "setup_accounts.sql").read_bytes(), timeout=60)
        app_settings_file = Path(temporary, "app.cnf")
        app_settings_file.write_text(option_file(settings["REPAIR_DB_USER"],
                             settings["REPAIR_DB_PASSWORD"], "127.0.0.1", port),
                             encoding="utf-8")
        count = mysql_query(mysql_exe, app_settings_file,
                            f"SELECT COUNT(*) FROM {SCHEMA_NAME}.app_user;\n".encode(), timeout=15)
        if int(count.splitlines()[-1]) < 3:
            raise RuntimeError("Пользователи приложения не созданы.")

    print("\nГотово. Для запуска дважды щёлкните run_app.cmd.")
    print("Учебные логины и пароли: private\\initial_credentials.txt")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"\nОшибка подготовки: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
