"""Migrations only add. During an upgrade the servers of the release before go on serving on the new schema
(`infra/scripts/upgrade.sh`, Helm's rolling update), and a rollback puts them back on it, so a migration must leave
everything they use: no column, table or constraint dropped or renamed, no column made required, no new rule their
writes could break. Remove something one release after the code stopped using it.

Where that is so, or a change is looser than it looks (a CHECK dropped and made again with one more value), say it in a
comment on the call, or on the line above it:

    # not additive: the release before (1.4) stopped reading this column
    batch.drop_column("old")

The migrations up to `BASELINE` are left as they ran."""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic.script import ScriptDirectory

BASELINE = "d4f7a1c9e3b6"
MARKER = re.compile(r"#\s*not additive:\s*\S.{9,}")  # with a reason
DROPS = {"drop_column", "drop_table", "drop_constraint", "drop_index", "rename_table"}
RULES = {"create_check_constraint", "create_unique_constraint", "create_foreign_key", "create_exclude_constraint"}
SQL = re.compile(
    r"\bDROP\s+(?!NOT\s+NULL|POLICY|TRIGGER)[\w{]+(\s+\w+)?|\bRENAME\b|\bSET\s+NOT\s+NULL\b|\bREVOKE\b|\bTRUNCATE\b"
    r"|\bALTER\s+(COLUMN\s+)?\S+\s+(SET\s+DATA\s+)?TYPE\b|\bADD\s+(CONSTRAINT|CHECK|UNIQUE|FOREIGN|PRIMARY|EXCLUDE)\b"
    r"|\bCREATE\s+UNIQUE\s+INDEX\b",
    re.I,
)
DROP_INDEX = re.compile(r"\bDROP\s+INDEX\s+(?:CONCURRENTLY\s+)?(?:IF\s+EXISTS\s+)?([\w{}]+)", re.I)
UNKNOWN = "a table named at run time"


def _newer() -> list[Path]:
    script = ScriptDirectory(str(Path(__file__).parents[1] / "migrations"))
    before = {r.revision for r in script.iterate_revisions(BASELINE, "base")}
    # not only what follows the baseline: a branch merged later may have begun before it
    return [Path(r.path) for r in script.walk_revisions() if r.revision not in before]


def _reached(tree: ast.Module) -> Iterator[ast.stmt]:
    """What `upgrade` runs: itself, and the module's own functions and constants it names, however far (what only
    `downgrade` uses is left out: a downgrade does drop things)."""
    named: dict[str, ast.stmt] = {}
    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            named[stmt.name] = stmt
        elif isinstance(stmt, (ast.Assign, ast.AnnAssign)):
            for target in stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]:
                if isinstance(target, ast.Name):
                    named[target.id] = stmt
    todo, seen = ["upgrade"], set()
    while todo:
        name = todo.pop()
        if name in seen or name not in named:
            continue
        seen.add(name)
        yield named[name]
        todo += [n.id for n in ast.walk(named[name]) if isinstance(n, ast.Name)]


def _text(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "{x}" for v in node.values)  # type: ignore[misc]
    return None


def _arg(call: ast.Call, at: int, name: str) -> ast.expr | None:
    return next((k.value for k in call.keywords if k.arg == name), call.args[at] if len(call.args) > at else None)


def _is(node: ast.expr | None, value: object) -> bool:
    return isinstance(node, ast.Constant) and node.value is value


def _wrong(call: ast.Call, method: str, new: set[str], batches: list[tuple[ast.With, str, str]]) -> str | None:
    """What this alembic call takes from the release before, or None. `new`: the tables this migration makes, which
    that release does not know."""
    owner = call.func.value if isinstance(call.func, ast.Attribute) else None
    around = [b for b in batches if isinstance(owner, ast.Name) and b[1] == owner.id
              and b[0].lineno <= call.lineno <= (b[0].end_lineno or 0)]  # fmt: skip
    batch = max(around, key=lambda b: b[0].lineno)[2] if around else None  # the innermost of that name
    at = 0 if batch is not None else 1  # `op.` calls name the table, a batch's do not
    if batch is not None:
        table = batch
    else:
        where = _arg(call, 0 if method in ("drop_table", "rename_table", "add_column", "drop_column", "alter_column")
                     else 1, "source_table" if method == "create_foreign_key" else "table_name")  # fmt: skip
        table = (_text(where) if where is not None else None) or UNKNOWN
    if table in new:
        return None
    if method in DROPS:
        return f"{method} on {table}"
    if method in RULES or (method == "create_index" and _is(_arg(call, 9, "unique"), True)):
        return f"{method} on {table}: a row the release before writes may break it"
    if method == "add_column":
        column = _arg(call, at, "column")
        if isinstance(column, ast.Call):
            given = {k.arg: k.value for k in column.keywords}
            if _is(given.get("nullable"), False) and "server_default" not in given:
                return f"add_column on {table}: required, without a server_default the release before cannot insert"
    if method == "alter_column":
        given = {k.arg: k.value for k in call.keywords}
        tightened = [
            what for what, is_so in (
                ("renamed", "new_column_name" in given), ("made required", _is(given.get("nullable"), False)),
                ("another type", "type_" in given), ("its default removed", _is(given.get("server_default"), None)),
            ) if is_so
        ]  # fmt: skip
        if tightened:
            return f"alter_column on {table}: {', '.join(tightened)}"
    return None


def not_additive(source: str) -> list[str]:
    """Each change of a migration's `upgrade` that the release before could trip over, unless a comment excuses it."""
    lines, stmts = source.splitlines(), list(_reached(ast.parse(source)))
    nodes = [n for stmt in stmts for n in ast.walk(stmt)]
    calls = [(n, n.func.attr) for n in nodes if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)]
    new = {t for n, m in calls if m == "create_table" and n.args and (t := _text(n.args[0]))}
    batches: list[tuple[ast.With, str, str]] = []
    for n in nodes:
        for item in n.items if isinstance(n, ast.With) else []:
            opened, name = item.context_expr, item.optional_vars
            if isinstance(opened, ast.Call) and isinstance(name, ast.Name) and "batch_alter" in ast.dump(opened.func):
                table = _arg(opened, 0, "table_name")
                batches.append((n, name.id, (_text(table) if table is not None else None) or UNKNOWN))
    # an index this migration makes may be dropped first: what a concurrent build cut short left behind
    made = {(_text(n.args[0]) or "{x}") for n, m in calls if m == "create_index" and n.args}

    def tidied(sql: str) -> str:
        return DROP_INDEX.sub(lambda m: "" if m[1] in made else m[0], sql)

    found: list[tuple[ast.expr, str]] = []
    for n, method in calls:
        if what := _wrong(n, method, new, batches):
            found.append((n, what))
    docs = {id(s.body[0].value) for s in stmts if isinstance(s, ast.FunctionDef) and isinstance(s.body[0], ast.Expr)}
    inside = {id(v) for n in nodes if isinstance(n, ast.JoinedStr) for v in ast.walk(n) if v is not n}
    for n in nodes:
        if (
            isinstance(n, ast.expr)
            and id(n) not in docs | inside
            and (sql := _text(n))
            and (hit := SQL.search(tidied(sql)))
        ):
            found.append((n, f"SQL: {' '.join(hit.group().split())}"))

    def excused(n: ast.expr) -> bool:
        return any(MARKER.search(line) for line in lines[max(0, n.lineno - 2) : n.end_lineno])

    return [f"line {n.lineno}: {what}" for n, what in sorted(found, key=lambda f: f[0].lineno) if not excused(n)]


def test_new_migrations_only_add():
    offenders = {p.name: found for p in _newer() if (found := not_additive(p.read_text()))}
    assert offenders == {}, "the servers of the release before still run on this schema: see the top of this file"


def up(*body: str) -> str:
    lines = [f"    {line}" for line in body]
    return "\n".join(["def upgrade():", *lines, "def downgrade():", "    op.drop_table('t')"])


@pytest.mark.parametrize("line", [
    'op.drop_column("run", "error")', 'op.drop_table("run")', 'op.rename_table("run", "runs")',
    'op.drop_constraint("c", "run")', 'op.drop_index("i", table_name="run")',
    'op.add_column("run", sa.Column("x", sa.Text(), nullable=False))',
    'op.alter_column("run", "x", nullable=False)', 'op.alter_column("run", "x", new_column_name="y")',
    'op.alter_column("run", "x", type_=sa.Integer())', 'op.alter_column("run", "x", server_default=None)',
    'op.create_unique_constraint("u", "run", ["x"])', 'op.create_check_constraint("c", "run", "x > 0")',
    'op.create_foreign_key("f", "run", "thread", ["x"], ["id"])',
    'op.create_index("i", "run", ["x"], unique=True)', 'op.drop_column(name, "x")',
    'op.execute("DROP INDEX IF EXISTS i")',
    'op.execute("ALTER TABLE run DROP COLUMN x")', 'op.execute("ALTER TABLE run DROP x")',
    'op.execute(f"ALTER TABLE {t} ALTER COLUMN x SET NOT NULL")', 'op.execute("ALTER TABLE run RENAME x TO y")',
    'op.execute("ALTER TABLE run ALTER x TYPE bigint")', 'op.execute("ALTER TABLE run ADD CONSTRAINT c CHECK (x>0)")',
    'op.execute(sa.text("create unique index i on run (x)"))',
])  # fmt: skip
def test_the_check_finds_what_the_release_before_would_miss(line):
    (found,) = not_additive(up(line))
    assert found.startswith("line 2: ")
    assert not_additive(up("# not additive: nothing has read it since 1.4", line)) == []
    assert not_additive(up(f"{line}  # not additive: nothing has read it since 1.4")) == []
    assert not_additive(up("# not additive:", line)) == [found.replace("line 2", "line 3")]  # a reason is asked


def test_the_check_follows_batches_helpers_and_constants():
    batch = up('with op.batch_alter_table("run") as batch:', '    batch.drop_column("x")',
               '    batch.add_column(sa.Column("y", sa.Text(), nullable=True))')  # fmt: skip
    assert not_additive(batch) == ["line 3: drop_column on run"]
    two = up('with op.batch_alter_table("run") as batch:', '    batch.drop_column("x")', 'op.create_table("t")',
             'with op.batch_alter_table("t") as batch:', '    batch.drop_column("x")')  # fmt: skip
    assert not_additive(two) == ["line 3: drop_column on run"]
    helper = 'GONE = "DROP TABLE run"\ndef gone():\n    op.execute(GONE)\n' + up("gone()")
    assert not_additive(helper) == ["line 1: SQL: DROP TABLE run"]


def test_what_only_adds_passes():
    assert not_additive(up(
        '"""Adds; the downgrade does DROP TABLE t."""',
        'op.create_table("t", sa.Column("id", sa.String(), nullable=False))',
        'op.create_unique_constraint("u", "t", ["id"])', 'op.create_index("i", "t", ["id"], unique=True)',
        'op.add_column("run", sa.Column("x", sa.Text(), nullable=True))',
        'op.add_column("run", sa.Column("y", sa.Integer(), nullable=False, server_default="0"))',
        'op.execute("DROP INDEX CONCURRENTLY IF EXISTS j")',
        'op.create_index("j", "run", ["x"])', 'op.alter_column("run", "x", nullable=True)',
        'op.execute("ALTER TABLE run ALTER x DROP NOT NULL")', "op.execute(\"UPDATE run SET x = 'a'\")",
    )) == []  # fmt: skip
