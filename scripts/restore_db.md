# HAQUE AI database restore notes

**Restore only during a maintenance window.** Stop the web service first and keep an untouched copy of the current database.

## SQLite

1. Download the backup file to a trusted machine.
2. Stop the application.
3. Copy the backup over the configured SQLite database file.
4. Restore the original file if the application fails to start.

## PostgreSQL

The backup created by `python -m scripts.backup_db` uses PostgreSQL custom format.

```bash
pg_restore --clean --if-exists --no-owner --dbname="$DATABASE_URL" haque-ai-YYYYMMDDTHHMMSSZ.dump
```

Check that the target database is correct before running the command. It replaces objects in the target database. Keep an independent backup before restoring.

## Security

Backups contain customer data, Page identifiers, orders and encrypted credentials. Store them encrypted, restrict access, and never commit backups to GitHub. The application encryption key must remain available to decrypt existing credentials after restore.
