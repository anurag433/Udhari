"""Create and verify a PostgreSQL custom-format backup (optionally Fernet-encrypted)."""
from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import parse_qs, unquote, urlparse

from cryptography.fernet import Fernet
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent


def _db_params():
    load_dotenv(ROOT / '.env')
    url = os.getenv('DATABASE_URL', '').strip()
    if url:
        parsed = urlparse(url)
        query = parse_qs(parsed.query)
        return {
            'dbname': unquote(parsed.path.lstrip('/')),
            'user': unquote(parsed.username or ''),
            'password': unquote(parsed.password or ''),
            'host': parsed.hostname or '127.0.0.1',
            'port': str(parsed.port or 5432),
            'sslmode': (query.get('sslmode') or [os.getenv('DATABASE_SSLMODE', '')])[0],
        }
    return {
        'dbname': os.getenv('DATABASE_NAME', 'udhari'),
        'user': os.getenv('DATABASE_USER', 'udhari'),
        'password': os.environ['DATABASE_PASSWORD'],
        'host': os.getenv('DATABASE_HOST', '127.0.0.1'),
        'port': os.getenv('DATABASE_PORT', '5432'),
        'sslmode': os.getenv('DATABASE_SSLMODE', ''),
    }


def _pg_env(params):
    env = dict(os.environ, PGPASSWORD=params['password'])
    if params['sslmode']:
        env['PGSSLMODE'] = params['sslmode']
    return env


def main():
    params = _db_params()
    env = _pg_env(params)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    default_dir = ROOT / '.local' / 'backups'
    out_arg = Path(sys.argv[1]) if len(sys.argv) > 1 else default_dir / f"udhari-{stamp}.dump"
    out_arg.parent.mkdir(parents=True, exist_ok=True)

    dump = subprocess.run(
        [
            'pg_dump',
            '-Fc',
            '--no-owner',
            '--no-acl',
            '-h', params['host'],
            '-p', params['port'],
            '-U', params['user'],
            params['dbname'],
        ],
        env=env,
        capture_output=True,
        check=True,
    )
    payload = dump.stdout
    if not payload:
        raise RuntimeError('pg_dump produced empty output.')

    key = os.getenv('BACKUP_ENCRYPTION_KEY', '').strip()
    if key:
        payload = Fernet(key).encrypt(payload)
        if not str(out_arg).endswith('.enc'):
            out_arg = Path(str(out_arg) + '.enc')

    out_arg.write_bytes(payload)
    try:
        os.chmod(out_arg, 0o600)
    except OSError:
        pass

    # Verify archive table of contents before reporting success.
    raw = Fernet(key).decrypt(out_arg.read_bytes()) if key else out_arg.read_bytes()
    verify = subprocess.run(['pg_restore', '-l'], input=raw, capture_output=True, check=True)
    toc_lines = [line for line in verify.stdout.decode(errors='replace').splitlines() if line and not line.startswith(';')]
    if not toc_lines:
        raise RuntimeError('Backup archive verification failed: empty table of contents.')

    print(f'Verified backup written to {out_arg} ({len(payload)} bytes, {len(toc_lines)} archive entries).')


if __name__ == '__main__':
    main()
