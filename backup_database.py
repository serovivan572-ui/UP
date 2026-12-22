"""Atomic UTF-8 preserving mysqldump backup; suitable for Task Scheduler."""

import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parent
DEFAULTS = ROOT / "private" / "mysql_backup.cnf"
DUMP = Path(r"C:\Program Files\MySQL\MySQL Server 8.0\bin\mysqldump.exe")
BACKUPS = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "backups"


def main():
    if not DEFAULTS.is_file() or not DUMP.is_file():
        raise SystemExit("Не найден mysqldump или файл учетных данных.")
    BACKUPS.mkdir(parents=True, exist_ok=True)
    target = BACKUPS / f"technoservice_{datetime.now():%Y%m%d_%H%M%S}.sql"
    temporary = Path(str(target) + ".partial")
    cmd = [
        str(DUMP), f"--defaults-extra-file={DEFAULTS}", "--host=127.0.0.1",
        "--port=3306", "--single-transaction", "--routines", "--triggers",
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
