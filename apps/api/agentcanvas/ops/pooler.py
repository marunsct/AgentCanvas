"""`python -m agentcanvas.ops.pooler <folder>`: the settings of a PgBouncer in front of the control database, made from
`DATABASE_URL` (the chart's `pooler.enabled` runs it before PgBouncer starts; docs/user-guide/sizing.md, "A connection
pooler"). Writes pgbouncer.ini and userlist.txt, which holds the role's password: the folder belongs in memory.

What must be so for the API to work through it, and is written here rather than left to whoever installs it:

- transaction mode, the only one that saves connections, with `max_prepared_statements`: the driver prepares statements;
- `ignore_startup_parameters = options`, because the API asks for `agentcanvas.all_tenants=on` that way and PgBouncer
  refuses startup options it does not know; and the same setting in `connect_query`, so each of PgBouncer's own
  connections has it. A request narrows it for one transaction (`set_config(…, true)`, db/rls.py): at that transaction's
  end the connection is back to `on` before anyone else gets it, so no organisation's setting reaches another's.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

from sqlalchemy.engine import make_url

from agentcanvas.db.rls import ALL_TENANTS

PORT = 6432
SSL_MODES = ("disable", "allow", "prefer", "require", "verify-ca", "verify-full")


class PoolerError(ValueError):
    pass


def _quoted(value: str) -> str:
    """A connection string's value: in single quotes, a quote inside doubled."""
    if "\n" in value or "\r" in value:
        raise PoolerError("a line break in DATABASE_URL's host, name or user")
    return "'" + value.replace("'", "''") + "'"


def files(url: str, *, pool_size: int = 50, max_clients: int = 2000, ca_file: str = "") -> dict[str, str]:
    """pgbouncer.ini and userlist.txt for the database of `url`. `ca_file`: the authorities a `verify-*` URL trusts."""
    u = make_url(url)
    if not u.drivername.startswith("postgres") or not u.host or not u.database or not u.username:
        raise PoolerError("DATABASE_URL must be a postgresql:// address with a host, a database and a user")
    if u.password is None:
        raise PoolerError("DATABASE_URL has no password: PgBouncer signs in with one")
    mode = str(u.query.get("sslmode", "prefer"))
    if mode not in SSL_MODES:
        raise PoolerError(f"sslmode={mode} is not one of {', '.join(SSL_MODES)}")
    # `*`: whatever name a client asks for, it gets this database (PgBouncer takes only plain letters as a name here)
    ini = [
        "[databases]",
        f"* = host={_quoted(u.host)} port={u.port or 5432} "
        f"dbname={_quoted(u.database)} connect_query={_quoted(f'SET {ALL_TENANTS} = on')}",
        "",
        "[pgbouncer]",
        "listen_addr = *",
        f"listen_port = {PORT}",
        "unix_socket_dir =",
        "auth_type = scram-sha-256",
        "auth_file = userlist.txt",
        "pool_mode = transaction",
        "max_prepared_statements = 200",
        "ignore_startup_parameters = options,extra_float_digits",
        f"default_pool_size = {pool_size}",
        f"max_client_conn = {max_clients}",
        "server_idle_timeout = 300",
        f"server_tls_sslmode = {mode}",
    ]
    if mode.startswith("verify-"):
        ini.append(f"server_tls_ca_file = {ca_file or 'ca.crt'}")
    user, password = (v.replace('"', '""') for v in (u.username, str(u.password)))
    return {"pgbouncer.ini": "\n".join(ini) + "\n", "userlist.txt": f'"{user}" "{password}"\n'}


def write(folder: Path, url: str, *, pool_size: int, max_clients: int) -> None:
    made = files(url, pool_size=pool_size, max_clients=max_clients, ca_file=str(folder / "ca.crt"))
    # PgBouncer resolves a relative path from its own working folder
    made["pgbouncer.ini"] = made["pgbouncer.ini"].replace(
        "auth_file = userlist.txt", f"auth_file = {folder / 'userlist.txt'}"
    )
    for name, text in made.items():
        path = folder / name
        path.unlink(missing_ok=True)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as fh:
            fh.write(text)
    if "server_tls_ca_file" in made["pgbouncer.ini"]:
        import certifi

        root = str(make_url(url).query.get("sslrootcert", ""))
        shutil.copyfile(root if root and root != "system" else certifi.where(), folder / "ca.crt")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m agentcanvas.ops.pooler", description=(__doc__ or "").split("\n")[0]
    )
    parser.add_argument("folder", type=Path)
    parser.add_argument("--pool-size", type=int, default=50, help="connections to Postgres each PgBouncer opens")
    parser.add_argument("--max-clients", type=int, default=2000)
    args = parser.parse_args(argv)
    try:
        write(args.folder, os.environ.get("DATABASE_URL", ""), pool_size=args.pool_size, max_clients=args.max_clients)
    except (PoolerError, OSError) as exc:
        print(f"pooler: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 - an address SQLAlchemy cannot read; its message may quote the password
        print(f"pooler: DATABASE_URL cannot be read ({type(exc).__name__})", file=sys.stderr)
        return 1
    print(f"wrote {args.folder / 'pgbouncer.ini'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
