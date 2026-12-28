"""Restore and verify a PostgreSQL custom-format backup into an explicit target database."""
import os
from pathlib import Path
import subprocess
import sys

import psycopg
from cryptography.fernet import Fernet

from backup_db import _db_params, _pg_env


def main():
    if len(sys.argv) < 2:
        print('Usage: python scripts/restore_db.py <backup_file> [target_dbname]', file=sys.stderr)
        return 2

    archive = Path(sys.argv[1])
    if not archive.is_file():
        print(f'Backup file not found: {archive}', file=sys.stderr)
        return 1

    params = _db_params()
    target_db = sys.argv[2] if len(sys.argv) > 2 else params['dbname']
    env = _pg_env(params)

    raw = archive.read_bytes()
    key = os.getenv('BACKUP_ENCRYPTION_KEY', '').strip()
    if archive.suffix == '.enc' or key:
        if not key:
            print('Set BACKUP_ENCRYPTION_KEY to decrypt this backup.', file=sys.stderr)
            return 1
        raw = Fernet(key).decrypt(raw)

    subprocess.run(
        [
            'pg_restore',
            '--clean',
            '--if-exists',
            '--no-owner',
            '--no-acl',
            '--exit-on-error',
            '-h', params['host'],
            '-p', params['port'],
            '-U', params['user'],
            '-d', target_db,
        ],
        env=env,
        input=raw,
        check=True,
    )

    connect_kw = dict(
        host=params['host'],
        port=params['port'],
        dbname=target_db,
        user=params['user'],
        password=params['password'],
    )
    if params['sslmode']:
        connect_kw['sslmode'] = params['sslmode']

    with psycopg.connect(**connect_kw) as conn:
        migrations = conn.execute('SELECT count(*) FROM django_migrations').fetchone()[0]
        users = conn.execute('SELECT count(*) FROM ledger_user').fetchone()[0]
        expenses = conn.execute('SELECT count(*) FROM ledger_expense').fetchone()[0]
    print(f'Restore verified on {target_db}: migrations={migrations}, users={users}, expenses={expenses}.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
