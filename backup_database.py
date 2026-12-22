"""Atomic UTF-8 preserving mysqldump backup; suitable for Task Scheduler."""

import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parent
DEFAULTS = ROOT / "private" / "mysql_backup.cnf"
BACKUPS = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "backups"


def find_dump():
    configured = os.environ.get("UP_MYSQLDUMP_EXE")
    candidates = [Path(configured)] if configured else []
    found = shutil.which("mysqldump.exe") or shutil.which("mysqldump")
    if found:
        candidates.append(Path(found))
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        if base:
            candidates.extend(sorted(Path(base, "MySQL").glob("MySQL Server */bin/mysqldump.exe"), reverse=True))
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    raise SystemExit("mysqldump.exe не найден. Укажите путь в UP_MYSQLDUMP_EXE.")


def database_port():
    env_file = ROOT / "private" / "app.env"
    for line in env_file.read_text(encoding="utf-8").splitlines():
        if line.startswith("REPAIR_DB_PORT="):
            return line.split("=", 1)[1]
    return "3306"


def main():
    if not DEFAULTS.is_file():
        raise SystemExit("Не найден файл учетных данных резервирования.")
    dump = find_dump()
    BACKUPS.mkdir(parents=True, exist_ok=True)
    target = BACKUPS / f"technoservice_{datetime.now():%Y%m%d_%H%M%S}.sql"
    temporary = Path(str(target) + ".partial")
    cmd = [
        str(dump), f"--defaults-extra-file={DEFAULTS}", "--host=127.0.0.1",
        f"--port={database_port()}", "--single-transaction", "--routines", "--triggers",
        "--events", "--no-tablespaces", "--set-gtid-purged=OFF",
        "--default-character-set=utf8mb4", "--databases",
        "technoservice_repair_d1d2",
    ]
    try:
        with temporary.open("wb") as stream:
            result = subprocess.run(cmd, stdout=stream, stderr=subprocess.PIPE,
                                    timeout=120, check=False)
        if result.returncode:
            raise RuntimeError(result.stderr.decode("utf-8", "replace").strip())
        if temporary.stat().st_size < 1024:
            raise RuntimeError("Резервная копия подозрительно мала")
        os.replace(temporary, target)
        print(f"Создана копия: {target} ({target.stat().st_size} байт)")
    finally:
        if temporary.exists():
            temporary.unlink()


if __name__ == "__main__":
    main()
