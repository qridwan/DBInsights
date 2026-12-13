"""ORM-agnostic call-site discovery (DESIGN.md, M9.2): turns a repo into a bounded stream of
`CodeWindow`s for the two-stage pipeline (`pipeline.run`) to judge.

Deliberately a lightweight, line-based heuristic, not a parser. `packages/core`'s ts-morph
analysis already does this precisely — but only for Prisma, which is the entire reason this
package exists in Python instead of reusing it (DESIGN.md). Being ORM-agnostic here means
trading precision for coverage: this module decides only what is *worth asking about*; the
Discoverer agent decides whether a window actually matches anything. A false positive here
costs one model call, not a wrong `Finding` — a false negative is the more expensive failure to
avoid, so these heuristics lean permissive and `max_windows` is the cost control, not precision.

Ordering is deterministic (files sorted by path, lines in file order) so the same repo at the
same commit always produces the same windows in the same order — required for the stability
experiment (M9.4) to mean anything at all.
"""

import re
from collections.abc import Callable
from pathlib import Path

from .window import CodeWindow

#: Brace-delimited languages: the existing `{`/`}`-balance heuristic (`_enclosing_openers`)
#: applies to all of them unchanged, only the verb/loop/function keyword lists differ per
#: ecosystem (M9.7: PHP Eloquent/Doctrine/PDO, Rust Diesel/sqlx, C libpq/MySQL/SQLite).
_BRACE_EXTENSIONS = {
    ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs",
    ".php", ".rs", ".c", ".cc", ".cpp", ".h", ".hpp",
}  # fmt: skip
#: Python has no braces: block structure is indentation, so it gets its own engine
#: (`_py_enclosing_openers` and friends), not a variant of the brace-balance one.
_PY_EXTENSIONS = {".py"}
SOURCE_EXTENSIONS = _BRACE_EXTENSIONS | _PY_EXTENSIONS
SKIPPED_DIRS = {
    "node_modules",
    "dist",
    "build",
    ".next",
    "generated",
    ".git",
    "coverage",
    "__pycache__",
    # Build output / vendored assets a developer did not author, found the hard way (M9.7):
    # "universal" ORM-agnostic scanning of a real Laravel project walked a Webpack-Mix bundle
    # of jQuery/Bootstrap/lodash sitting in public/js/app.js, and the verb-matching heuristic
    # happily matched their generic .remove()/.update() calls as database-call candidates.
    "public",
    "vendor",
    "static",
    # Package-manager releases committed to the repository (Yarn Berry's .yarn/releases/*.cjs):
    # one minified file filled every window of a real monorepo scan before any app code.
    ".yarn",
}

#: Lines of context shown either side of a call site.
CONTEXT_LINES = 6
#: Lines scanned forward from a bulk-mutation call for a where-equivalent clause.
MUTATION_SPAN_LINES = 4
#: Lines scanned forward from a read call for a pagination bound.
PAGINATION_SPAN_LINES = 4

#: `.method(` (JS/PHP/Python/Rust), `->method(` (PHP), or `::method(` (PHP static, Rust path).
_CONNECTOR = r"(?:\.|->|::)"

#: ORM/driver method names distinctive enough to signal a database call across common clients:
#: Prisma/Drizzle/TypeORM/Knex/node-postgres/Supabase (JS), Eloquent/Doctrine/PDO (PHP),
#: Django/SQLAlchemy/DB-API (Python), Diesel/sqlx (Rust). Bare `.find(`, `.get(`, `.all(` and
#: `.from(` are deliberately excluded: they collide too often with Array/Map/Object/collection
#: methods in every one of these languages (M9.3 found this the hard way against TypeORM's
#: `.find()`, which is why `.findBy`/`.findOneBy` are listed instead of the bare form).
_CALL_VERB = re.compile(
    _CONNECTOR
    + r"(findMany|findFirst|findUnique|findOne|findOneBy|findBy|findAll|insertMany|createMany"
    r"|updateMany|deleteMany|upsert|aggregate|query|execute|raw|save|remove|softDelete"
    r"|softRemove|insert|update|delete|select"
    r"|paginate|chunk|firstOrFail|findOrFail|persist|flush"  # PHP: Eloquent/Doctrine
    r"|filter|filter_by|values|values_list|bulk_create|bulk_update"  # Python: Django/SQLAlchemy
    r"|fetchall|fetchone|fetchmany"  # Python: DB-API cursors
    r"|load|get_result|get_results|fetch_all|fetch_one|fetch_optional|first"  # Rust: Diesel/sqlx
    r")\s*\("
)
#: Bare (unprefixed) function calls: C's libpq/MySQL/SQLite client APIs have no object to call
#: a method on at all, just a function name.
_BARE_CALL_VERB = re.compile(
    r"\b(PQexec\w*|mysql_query|mysql_real_query|sqlite3_exec|SQLExecDirect\w*)\s*\("
)
_SQL_TAGGED_TEMPLATE = re.compile(r"\bsql\s*`")
#: Bulk-mutation verbs: plural ORM methods (Prisma/Drizzle-style) and the singular,
#: criteria-based ones TypeORM/Drizzle/Supabase/Django/SQLAlchemy use for the same thing.
#: `.save(`/`.remove(`/`.persist(` are excluded here (not in `_MUTATION_VERB`): those act on
#: specific entities passed in, not a criteria filter, so "no restriction nearby" doesn't mean
#: "unbounded" there. Known gap: Diesel's free-function `diesel::delete(target).execute(conn)`
#: has no `.`/`->`/`::` before "delete" at all, so it is not matched (DESIGN.md-style tradeoff:
#: matching bare `delete(`/`update(` anywhere would be noisy across every language here).
_MUTATION_VERB = re.compile(
    _CONNECTOR + r"(deleteMany|updateMany|delete|update|softDelete|bulk_update)\s*\("
)
_READ_VERB = re.compile(
    _CONNECTOR + r"(findMany|findAll|findOneBy|findBy|select|query"
    r"|paginate|chunk|firstOrFail|findOrFail"
    r"|filter|filter_by|values|values_list|fetchall|fetchone|fetchmany"
    r"|load|get_result|get_results|fetch_all|fetch_one|fetch_optional"
    r")\s*\("
)
_SQL_MUTATION = re.compile(r"\b(DELETE\s+FROM|UPDATE)\b", re.IGNORECASE)
_AWAIT = re.compile(r"\bawait\b")
_PROMISE_ALL = re.compile(r"Promise\.all\s*\(")
# A literal WHERE/where (SQL and Prisma/TypeORM/Eloquent-style), or one of the query-builder
# filter methods Drizzle/Knex/Supabase/Django/SQLAlchemy use instead of that word.
_HAS_RESTRICTION = re.compile(
    rf"\bwhere\b|{_CONNECTOR}(eq|neq|gt|gte|lt|lte|like|ilike|match|filter|filter_by|in)\s*\(",
    re.IGNORECASE,
)
_HAS_PAGINATION_BOUND = re.compile(r"\b(take|limit|skip|cursor|offset)\b", re.IGNORECASE)
#: `.query`/`.execute`/`.raw`/`.exec` (node-postgres, Drizzle's `.execute`, Prisma's
#: `$queryRaw`, PDO's `->query()`/`->exec()`, ...) pass a SQL string through verbatim, so the
#: verb alone can't say whether it reads or writes — the embedded SQL keyword can. Without this,
#: `pool.query("DELETE FROM ...")` was misread as a pagination candidate (M9.3 found this
#: against the raw-pg fixtures) instead of a mutation one. C's bare client calls (`PQexec`, ...)
#: carry the same ambiguity and are folded into this same classification.
_RAW_SQL_VERB = re.compile(_CONNECTOR + r"(query|execute|exec|raw)\s*\(")
_SQL_STRING_MUTATION = re.compile(r"""['"`]\s*(?:UPDATE|DELETE\s+FROM)\b""", re.IGNORECASE)
_SQL_STRING_READ = re.compile(r"""['"`]\s*SELECT\b""", re.IGNORECASE)
_LOOP_OPEN = re.compile(
    r"\bfor\s*(?:await)?\s*\(|\bwhile\s*\(|\.map\s*\(|\.forEach\s*\(|\.for_each\s*\("
    r"|\bforeach\s*\("  # PHP
    r"|\bfor\s+\S+\s+in\b|\bwhile\s+\S"  # Rust: paren-less `for x in y {` / `while cond {`
)
#: Control-flow keywords that would otherwise look like a class-method-shorthand definition
#: (`for (...) {`, `if (...) {`, ...) to the third alternative below.
_NOT_A_NAME = r"(?:for|foreach|while|if|switch|catch|else|loop|match|try|do)"
_FUNC_NAME = re.compile(
    r"function\s+([A-Za-z_$][\w$]*)"  # JS/TS/PHP
    r"|fn\s+([A-Za-z_]\w*)"  # Rust
    r"|(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>"
    rf"|^\s*(?:public\s+|private\s+|protected\s+|static\s+|async\s+|pub\s+)*(?!{_NOT_A_NAME}\b)([A-Za-z_$][\w$]*)\s*\([^)]*\)\s*\{{"
)
_IDENTIFIER = re.compile(r"[A-Za-z_]\w*")
#: PSR-12 (PHP) and Allman style (C/C++, sometimes Rust) put the opening brace alone on its own
#: line, with the signature on the line above — found against a real Laravel project (M9.7),
#: whose controller methods were all coming back with no enclosing function at all because the
#: brace-balance scan's "opener" is that bare-`{` line, never the signature line above it.
_BARE_BRACE = re.compile(r"^\s*\{\s*$")

# ---------------------------------------------------------------------------
# Python: indentation-based block structure, no braces at all — a separate engine, not a
# variant of the brace-balance one above (M9.7).
# ---------------------------------------------------------------------------
_PY_INDENT = re.compile(r"^(\s*)\S")
_PY_BLOCK_HEADER = re.compile(r":\s*(#.*)?$")
_PY_LOOP_OPEN = re.compile(r"^\s*(?:async\s+)?(?:for|while)\b")
_PY_DEF = re.compile(r"^\s*(?:async\s+)?def\s+(\w+)")


def _py_indent(line: str) -> int | None:
    """None for a blank (or whitespace-only) line — it has no indentation of its own to compare."""
    match = _PY_INDENT.match(line)
    return len(match.group(1)) if match else None


def _py_enclosing_openers(lines: list[str], i: int, max_levels: int = 8) -> list[int]:
    """Line indices (nearest first) of the block headers (`def`/`for`/`while`/`if`/...) that
    enclose line `i`, found by walking backward for strictly decreasing indentation — the same
    "nearest first" contract as `_enclosing_openers`, just by indentation instead of braces."""
    openers: list[int] = []
    ref_indent = _py_indent(lines[i])
    if ref_indent is None:
        ref_indent = 0
    for j in range(i - 1, -1, -1):
        indent = _py_indent(lines[j])
        if indent is None or indent >= ref_indent:
            continue
        if _PY_BLOCK_HEADER.search(lines[j]):
            openers.append(j)
            ref_indent = indent
            if len(openers) >= max_levels:
                break
    return openers


def _py_is_in_loop(lines: list[str], i: int) -> bool:
    return any(_PY_LOOP_OPEN.search(lines[j]) for j in _py_enclosing_openers(lines, i))


def _py_enclosing_function(lines: list[str], i: int) -> str:
    for j in _py_enclosing_openers(lines, i):
        match = _PY_DEF.search(lines[j])
        if match:
            return match.group(1)
    return ""


_AddWindow = Callable[..., None]


def _iter_source_files(source_dir: Path):
    for path in sorted((p for p in source_dir.rglob("*") if p.is_file()), key=str):
        if path.suffix not in SOURCE_EXTENSIONS and path.suffix != ".sql":
            continue
        if any(part in SKIPPED_DIRS for part in path.relative_to(source_dir).parts):
            continue
        yield path


def _enclosing_openers(lines: list[str], i: int, max_levels: int = 8) -> list[int]:
    """Line indices (nearest first) whose `{` is still open at line `i`.

    Found by a backward brace-balance scan: walking back, a line where closing braces
    outnumber opening ones (net negative) is a block that was opened before `i` and not yet
    closed. Heuristic, not a parser — a brace inside a string or comment can mislead it, which
    is acceptable here (this module decides what is worth asking about, not the final answer).
    """
    openers: list[int] = []
    depth = 0
    for j in range(i, -1, -1):
        depth += lines[j].count("}") - lines[j].count("{")
        if depth < 0:
            openers.append(j)
            depth = 0
            if len(openers) >= max_levels:
                break
    return openers


def _enclosing_function(lines: list[str], i: int) -> str:
    for j in (i, *_enclosing_openers(lines, i)):
        match = _FUNC_NAME.search(lines[j])
        if match:
            return next(g for g in match.groups() if g)
        # A bare `{` opener (PSR-12/Allman) has no signature on it at all — the signature,
        # if any, is the line above.
        if j > 0 and _BARE_BRACE.match(lines[j]):
            match = _FUNC_NAME.search(lines[j - 1])
            if match:
                return next(g for g in match.groups() if g)
    return ""


def _is_in_loop(lines: list[str], i: int) -> bool:
    return any(_LOOP_OPEN.search(lines[j]) for j in _enclosing_openers(lines, i))


def _window_text(lines: list[str], start: int, end: int, pad: int = CONTEXT_LINES) -> str:
    lo, hi = max(0, start - pad), min(len(lines), end + pad + 1)
    return "\n".join(lines[lo:hi])


def _forward_span(lines: list[str], i: int, count: int) -> str:
    return "\n".join(lines[i : min(len(lines), i + 1 + count)])


def _schema_excerpt(schema_text: str, call_line: str, max_lines: int = 12) -> str:
    """Lines of a schema/DDL file that mention an identifier also present in the call line.

    Name-matching across ORMs (a Prisma model, a Drizzle table variable, a raw SQL table name)
    is approximate by nature: it is supplementary context for the Discoverer, which still has to
    decide whether an index is actually missing, not a precise schema lookup.
    """
    if not schema_text:
        return ""
    identifiers = {m.group().lower() for m in _IDENTIFIER.finditer(call_line) if len(m.group()) > 2}
    if not identifiers:
        return ""
    hits = [
        line
        for line in schema_text.splitlines()
        if any(ident in line.lower() for ident in identifiers)
    ]
    return "\n".join(hits[:max_lines])


def find_call_sites(
    source_dir: Path, schema_text: str = "", max_windows: int = 200
) -> list[CodeWindow]:
    """Walks `source_dir` and returns up to `max_windows` `CodeWindow`s worth asking about."""
    windows: list[CodeWindow] = []
    seen: set[tuple[str, int, int]] = set()

    def add(
        file_rel: str,
        lines: list[str],
        start: int,
        end: int,
        enclosing: str,
        call_text: str,
        extra: str = "",
    ) -> None:
        key = (file_rel, start, end)
        if key in seen or len(windows) >= max_windows:
            return
        seen.add(key)
        text = _window_text(lines, start, end)
        if extra:
            text = f"{text}\n\n-- schema context --\n{extra}"
        windows.append(
            CodeWindow(
                file=file_rel,
                start_line=start + 1,
                end_line=end + 1,
                enclosing_function=enclosing,
                call_text=call_text.strip(),
                window_text=text,
            )
        )

    for path in _iter_source_files(source_dir):
        if len(windows) >= max_windows:
            break
        file_rel = path.relative_to(source_dir).as_posix()
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()

        if path.suffix == ".sql":
            _scan_sql_file(lines, file_rel, add)
            continue

        # Python has no braces; every other supported extension does (_BRACE_EXTENSIONS).
        if path.suffix in _PY_EXTENSIONS:
            enclosing_function, is_in_loop = _py_enclosing_function, _py_is_in_loop
        else:
            enclosing_function, is_in_loop = _enclosing_function, _is_in_loop

        awaited_reads: list[int] = []
        for i, line in enumerate(lines):
            if len(windows) >= max_windows:
                break
            is_bare_call = _BARE_CALL_VERB.search(line)
            if not (_CALL_VERB.search(line) or is_bare_call or _SQL_TAGGED_TEMPLATE.search(line)):
                continue
            enclosing = enclosing_function(lines, i)
            in_loop = is_in_loop(lines, i)

            if in_loop:
                add(file_rel, lines, i, i, enclosing, line)  # N_PLUS_ONE_IN_LOOP candidate

            # A verb-matched mutation, or any raw-SQL passthrough (a connector-based one like
            # .query()/.exec(), or a bare C client call like PQexec) whose embedded string is a
            # mutation — the verb alone can't say read-vs-write for either kind of passthrough.
            is_raw_passthrough = bool(_RAW_SQL_VERB.search(line) or is_bare_call)
            raw_sql_mutation = is_raw_passthrough and _SQL_STRING_MUTATION.search(line)
            if (_MUTATION_VERB.search(line) or raw_sql_mutation) and not _HAS_RESTRICTION.search(
                _forward_span(lines, i, MUTATION_SPAN_LINES)
            ):
                add(
                    file_rel, lines, i, i + MUTATION_SPAN_LINES, enclosing, line
                )  # UNBOUNDED_MUTATION

            # A plain read verb, or a raw passthrough whose embedded string is a SELECT — but
            # not one whose embedded string is a mutation (ruled out above already).
            looks_like_read = _READ_VERB.search(line) and not raw_sql_mutation
            raw_sql_read = is_raw_passthrough and _SQL_STRING_READ.search(line)
            if (looks_like_read or raw_sql_read) and not _HAS_PAGINATION_BOUND.search(
                _forward_span(lines, i, PAGINATION_SPAN_LINES)
            ):
                extra = _schema_excerpt(schema_text, line)
                add(file_rel, lines, i, i + PAGINATION_SPAN_LINES, enclosing, line, extra)

            # "await" only exists in languages with async/await (JS/TS, Rust, async Python) —
            # this category is a known no-op for PHP, C, and synchronous Python, which have no
            # equivalent marker for "this call could have run concurrently with the next one."
            if _AWAIT.search(line) and not in_loop:
                awaited_reads.append(i)

        # SEQUENTIAL_INDEPENDENT_AWAITS: consecutive awaited calls in the same function with no
        # Promise.all between them. Each line is consumed by at most one pair.
        j = 0
        while j < len(awaited_reads) - 1:
            a, b = awaited_reads[j], awaited_reads[j + 1]
            same_function = enclosing_function(lines, a) == enclosing_function(lines, b)
            unguarded = not any(_PROMISE_ALL.search(lines[k]) for k in range(a, b + 1))
            if same_function and unguarded:
                add(
                    file_rel, lines, a, b, enclosing_function(lines, a),
                    lines[a].strip() + "\n" + lines[b].strip(),
                )  # fmt: skip
                j += 2
            else:
                j += 1

    return windows


def _scan_sql_file(lines: list[str], file_rel: str, add: _AddWindow) -> None:
    """Raw `.sql` files have no functions or loops: only the unbounded-mutation category applies."""
    for i, line in enumerate(lines):
        if _SQL_MUTATION.search(line) and not _HAS_RESTRICTION.search(
            "\n".join(lines[i : min(len(lines), i + MUTATION_SPAN_LINES + 1)])
        ):
            add(file_rel, lines, i, i + MUTATION_SPAN_LINES, "", line)
