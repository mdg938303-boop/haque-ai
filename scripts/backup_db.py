"""Create an operator-run SQLite or PostgreSQL database backup."""
import os
import shutil
import sqlite3
import subprocess
from datetime import datetime, timezone, timedelta
from pathlib import Path
from sqlalchemy.engine import make_url
from app.config import settings

def main():
    url = make_url(settings.database_url)
    backup_dir = Path(settings.backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    if url.get_backend_name() == "sqlite":
        if not url.database or url.database == ":memory:":
            raise SystemExit("A file-backed SQLite database is required.")
        source = Path(url.database)
        if not source.is_absolute():
            source = Path.cwd() / source
        if not source.exists():
            raise SystemExit(f"SQLite database not found: {source}")
        target = backup_dir / f"haque-ai-{stamp}.sqlite3"
        with sqlite3.connect(str(source)) as src, sqlite3.connect(str(target)) as dst:
            src.backup(dst)
    elif url.get_backend_name() == "postgresql":
        pg_dump = shutil.which("pg_dump")
        if not pg_dump:
            raise SystemExit("pg_dump is required for PostgreSQL backups. Install PostgreSQL client tools.")
        target = backup_dir / f"haque-ai-{stamp}.dump"
        env = os.environ.copy()
        env.update({
            "PGHOST": url.host or "",
            "PGPORT": str(url.port or 5432),
            "PGUSER": url.username or "",
            "PGPASSWORD": url.password or "",
            "PGDATABASE": url.database or "",
        })
        if url.query.get("sslmode"):
            env["PGSSLMODE"] = str(url.query["sslmode"])
        subprocess.run([pg_dump, "--format=custom", "--no-owner", f"--file={target}"], env=env, check=True)
    else:
        raise SystemExit(f"Unsupported database backend: {url.get_backend_name()}")
    try:
        target.chmod(0o600)
    except OSError:
        pass
    cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, settings.backup_retention_days))
    for old in backup_dir.glob("haque-ai-*"):
        if old != target and datetime.fromtimestamp(old.stat().st_mtime, timezone.utc) < cutoff:
            old.unlink(missing_ok=True)
    print(f"Backup created: {target}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
