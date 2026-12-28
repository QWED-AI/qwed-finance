"""What a SQL query does, reads and calls, for QueryGuard.

``analyse`` admits one SELECT (with joins, CTEs, subqueries and set
operations) made only of parts listed in ``_sql_functions``. Whatever is not
listed becomes a violation, so a statement, function or clause nobody thought
of is refused rather than missed.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Dict, Iterable, Iterator, List, Optional, Set, Tuple

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError
from sqlglot.tokens import TokenType

from . import _sql_functions as known
from ._sql_text import (
    UnreadableSQL,
    is_stacked,
    split_sql,
    without_comments,
)

DIALECTS = ("postgres", "mysql", "sqlite")
_DIALECT_ALIASES = {"postgresql": "postgres", "mariadb": "mysql", "sqlite3": "sqlite"}

MAX_NODES = 5_000
MAX_VIOLATIONS = 20
_MAX_LABEL = 60
# PostgreSQL cuts a longer name to this many bytes, so it names another object.
_POSTGRES_NAME_BYTES = 63

_WORD = re.compile(r"\w+", re.UNICODE)
_PLAIN_NAME = re.compile(r"\w[\w$]*")

NamePart = Tuple[str, bool]
TableName = Tuple[NamePart, ...]


@dataclass
class Analysis:
    """The result of ``analyse``. ``tree`` is None when the text could not
    be read as one statement."""

    query_type: str = "UNKNOWN"
    violations: List[str] = field(default_factory=list)
    critical: bool = False
    combines_sources: bool = False
    tables: List[TableName] = field(default_factory=list)
    tree: Optional[exp.Expression] = None
    # The names given to a value without AS, as x in SELECT id x.
    bare_aliases: List[str] = field(default_factory=list)
    # The words that are in the text but not, as a name, in the tree.
    other_words: List[str] = field(default_factory=list)

    def refuse(self, violation: str) -> None:
        if violation not in self.violations and len(self.violations) < MAX_VIOLATIONS:
            self.violations.append(violation)


def resolve_dialect(dialect: str) -> str:
    """The name of a supported dialect, or ValueError."""
    name = str(dialect).strip().lower()
    name = _DIALECT_ALIASES.get(name, name)
    if name not in DIALECTS:
        raise ValueError(f"Unsupported SQL dialect {dialect!r}: use one of {', '.join(DIALECTS)}")
    return name


# ==================== Names ====================


def _ascii_lower(name: str) -> str:
    """Databases fold only ASCII letters in names; str.lower also maps, for
    one, the Kelvin sign to k."""
    return "".join(char.lower() if char.isascii() else char for char in name)


def _name_key(part: NamePart, dialect: str) -> str:
    """The name as the database compares it."""
    name, quoted = part
    if dialect == "sqlite" or (dialect == "postgres" and not quoted):
        return _ascii_lower(name)
    return name


def table_key(table: TableName, dialect: str) -> Tuple[str, ...]:
    return tuple(_name_key(part, dialect) for part in table)


def display_name(table: TableName) -> str:
    return ".".join(name for name, _ in table)


def _quoted_name(text: str) -> str:
    """The name in quotes that *text* starts with, as written, or "" if
    there is none. A quote in the name is doubled."""
    quote, at = text[0], 1
    while (at := text.find(quote, at)) != -1:
        if text[at + 1:at + 2] != quote:
            return text[:at + 1] if at > 1 else ""
        at += 2
    return ""


def _name_part(text: str) -> Tuple[Optional[NamePart], str]:
    """The name that *text* starts with, None if there is none, and the
    text after it."""
    if text[:1] in ('"', "`"):
        written, quote = _quoted_name(text), text[0]
        part = (written[1:-1].replace(quote * 2, quote), True)
    else:
        match = _PLAIN_NAME.match(text)
        written = match.group() if match else ""
        part = (written, False)
    return (part if written else None), text[len(written):].lstrip()


def parse_table_name(entry: str) -> TableName:
    """An allow-list entry, written as in SQL: ``accounts``,
    ``public.accounts`` or ``"Accounts"``. A name with a space or a sign
    in it must be quoted, as in a query."""
    if not isinstance(entry, str):
        raise ValueError(f"A table name must be a string, not {type(entry).__name__}")
    parts: List[NamePart] = []
    rest, more = entry.strip(), True
    while more:
        part, rest = _name_part(rest)
        more = rest.startswith(".")
        if part is None or (rest and not more):
            raise ValueError(f"Not a name as written in SQL: {entry!r}. Quote one with other characters in it")
        parts.append(part)
        rest = rest[1:].lstrip()
    return tuple(parts)


def spellings(name: str) -> Set[str]:
    """The forms under which some database could read *name* as the same
    column: case, accents and compatibility characters folded. Used only to
    refuse, so a wide match is the safe side."""
    if name.isascii():
        return {name.lower()}
    compatible = unicodedata.normalize("NFKC", name)
    bare = "".join(
        char for char in unicodedata.normalize("NFKD", name)
        if unicodedata.category(char) not in ("Mn", "Cf")
    )
    return {form.casefold() for form in (name, name.upper(), compatible, bare, bare.upper())}


# ==================== Walking the tree ====================


def _children(node: exp.Expression) -> Iterator[exp.Expression]:
    """The nodes under *node*, except in a part that is refused as a whole."""
    allowed = known.ALLOWED_PARTS.get(node.key)
    for part, value in node.args.items():
        if allowed is not None and part not in allowed:
            continue
        for item in value if isinstance(value, list) else (value,):
            if isinstance(item, exp.Expression):
                yield item


def _with_clause(node: exp.Expression) -> Optional[exp.Expression]:
    return node.args.get("with_") or node.args.get("with")


def _from_clause(node: exp.Expression) -> Optional[exp.Expression]:
    return node.args.get("from_") or node.args.get("from")


def _identifier_part(node: Optional[exp.Expression]) -> Optional[NamePart]:
    if isinstance(node, exp.Identifier):
        return str(node.this), bool(node.args.get("quoted"))
    return None


def _ctes_seen_from(cte: exp.Expression, clause: exp.With) -> List[exp.Expression]:
    """The CTEs of *clause* that *cte*, one of them, can read."""
    ctes = clause.expressions
    at = next(index for index, other in enumerate(ctes) if other is cte)
    return ctes[: at + 1 if clause.args.get("recursive") else at]


def _visible_ctes(table: exp.Table) -> Iterator[exp.Expression]:
    """The CTEs in scope at *table*: every one of an enclosing query, but
    from inside a CTE only the earlier ones, and itself when recursive.
    PostgreSQL lets a recursive WITH name a later one too, MySQL does not,
    so a later one is read as a real table."""
    child, parent = table, table.parent
    while parent is not None:
        if isinstance(parent, exp.With):
            yield from _ctes_seen_from(child, parent)
            # The query that owns this WITH adds nothing more.
            parent = parent.parent
        elif _with_clause(parent) is not None:
            yield from _with_clause(parent).expressions
        child, parent = parent, parent.parent if parent is not None else None


def _is_cte(table: exp.Table, dialect: str) -> bool:
    name = _identifier_part(table.this)
    if name is None or table.args.get("db") or table.args.get("catalog"):
        return False
    key = _name_key(name, dialect)
    for cte in _visible_ctes(table):
        alias = cte.args.get("alias")
        part = _identifier_part(alias.this) if alias is not None else None
        if part is not None and _name_key(part, dialect) == key:
            return True
    return False


# ==================== Read-only rules ====================


def _unwrapped(node: exp.Expression) -> exp.Expression:
    """What is inside a CTE, EXISTS or brackets."""
    wrappers = (exp.CTE, exp.Exists, exp.Subquery, exp.Paren)
    while isinstance(node, wrappers) and isinstance(node.this, exp.Expression):
        node = node.this
    return node


def _label(node: exp.Expression) -> str:
    if isinstance(node, exp.Anonymous):
        return str(node.name)[:_MAX_LABEL]
    return node.key.upper()


def _statement_name(root: exp.Expression) -> str:
    if isinstance(root, exp.Command):
        return str(root.this).upper()[:_MAX_LABEL]
    # sqlglot reads a statement it does not know as an expression.
    if root.key in known.READ_ONLY_NODES:
        return "UNKNOWN"
    return root.key.upper()


def _refuse_statement(found: Analysis, root: exp.Expression) -> None:
    """Name a statement that is not a query."""
    mutation = known.MUTATIONS.get(root.key)
    found.query_type = mutation or _statement_name(root)
    if mutation is None:
        found.refuse(f"Not a read-only query: {found.query_type} statement")
        return
    found.refuse(f"Mutation detected: {mutation} statement")
    if mutation == "DROP":
        found.refuse("CRITICAL: DROP statement detected!")
    if mutation == "CREATE":
        found.refuse("DDL detected: CREATE statement")
    found.critical = found.critical or mutation in ("DROP", "TRUNCATE")


def _part_violations(node: exp.Expression) -> Iterator[str]:
    """The parts of *node* that are present but not known to only read."""
    allowed = known.ALLOWED_PARTS.get(node.key)
    if allowed is None:
        return
    for part, value in node.args.items():
        if value and part not in allowed:
            if part == "locks":
                yield "Row lock detected: SELECT ... FOR UPDATE or FOR SHARE is not read-only"
            elif part == "into":
                yield "Mutation detected: SELECT INTO creates a table"
            else:
                yield f"Not known to be read-only: {part.strip('_').upper()} on {node.key.upper()}"


def _bare_keyword(node: exp.Expression) -> Optional[str]:
    """A keyword that *node* has as its whole name. sqlglot reads "TABLE
    users" (every row of users) as a column named TABLE. After a dot or AS
    a keyword is a name to the database too."""
    if not isinstance(node, (exp.Column, exp.Table)) or len(node.parts) != 1:
        return None
    name = _identifier_part(node.this)
    if name is None or name[1] or name[0].upper() not in known.RESERVED_WORDS:
        return None
    return name[0].upper()


def _identifier_violations(name: str, dialect: str) -> Iterator[str]:
    if not name:
        yield "Empty name in the query"
    elif dialect == "postgres" and len(name.encode("utf-8")) > _POSTGRES_NAME_BYTES:
        yield f"A name longer than {_POSTGRES_NAME_BYTES} bytes, which PostgreSQL shortens"


def _is_sequence_call(node: exp.Expression) -> bool:
    """Whether *node* is ``s.nextval``. In quotes it is a column."""
    if not isinstance(node, exp.Column) or not node.table:
        return False
    name = _identifier_part(node.this)
    return name is not None and not name[1] and _ascii_lower(name[0]) in known.SEQUENCE_WORDS


def _name_violations(node: exp.Expression, dialect: str) -> Iterator[str]:
    keyword = _bare_keyword(node)
    if keyword:
        yield f"The keyword {keyword} is used as a name: quote it if it is one"
    if isinstance(node, exp.Identifier):
        yield from _identifier_violations(str(node.this), dialect)
    elif isinstance(node, exp.Table) and not isinstance(node.this, exp.Identifier):
        yield "A function or expression is used as a table"
    elif isinstance(node, exp.Column) and not isinstance(node.this, (exp.Identifier, exp.Star)):
        yield "A column name that is not a plain name"
    elif dialect == "mysql" and _is_sequence_call(node):
        yield f"{node.name.upper()} of a sequence is not read-only in MariaDB's Oracle mode"
    elif isinstance(node, exp.DataType):
        kind = getattr(node.this, "value", None)
        if kind not in known.DATA_TYPES:
            yield f"Data type not known to be safe: {str(kind)[:_MAX_LABEL]}"


def _holds_a_query(node: exp.Expression) -> bool:
    """Whether a CTE or EXISTS holds a query, and a subquery a query or a
    join in brackets."""
    held = _unwrapped(node)
    return held.key in known.QUERY_NODES or (
        isinstance(node, exp.Subquery) and isinstance(held, exp.Table)
    )


def _using_is_named(join: exp.Join) -> bool:
    return all(isinstance(name, (exp.Identifier, exp.Column)) for name in join.args.get("using") or [])


def _is_listed(node: exp.Expression, dialect: str) -> bool:
    """Whether the kind of *node* is known to only read. A function without
    a kind of its own in sqlglot is judged by its name."""
    if isinstance(node, exp.Anonymous):
        return str(node.name).lower() in known.FUNCTIONS[dialect]
    return node.key in known.READ_ONLY_NODES


def _node_violations(node: exp.Expression, dialect: str) -> Iterator[str]:
    if node.key in known.MUTATIONS:
        yield f"Mutation detected in subquery: {node.key} statement"
    elif not _is_listed(node, dialect):
        kind = "Function" if isinstance(node, exp.Func) else "Syntax"
        yield f"{kind} not known to be read-only: {_label(node)}"
    if isinstance(node, (exp.CTE, exp.Exists, exp.Subquery)) and not _holds_a_query(node):
        yield f"{_label(node)} of something other than a SELECT"
    if isinstance(node, exp.Join) and not _using_is_named(node):
        yield "USING of something other than column names"
    yield from _part_violations(node)
    yield from _name_violations(node, dialect)


def _check_nodes(found: Analysis, root: exp.Expression, dialect: str) -> None:
    """Check every node, and collect the tables. Iterative, so a deep tree
    cannot exhaust the stack."""
    pending, seen = [root], 0
    deletes: List[str] = []
    while pending:
        node = pending.pop()
        seen += 1
        if seen > MAX_NODES:
            found.refuse(f"The query has more than {MAX_NODES} parts")
            return
        for violation in _node_violations(node, dialect):
            if violation.startswith("Mutation detected in subquery"):
                deletes.append(violation)
            found.refuse(violation)
        if isinstance(node, exp.Table) and not _is_cte(node, dialect):
            _add_table(found, node)
        if isinstance(node, (exp.Join, exp.Union, exp.Except, exp.Intersect)):
            found.combines_sources = True
        pending.extend(_children(node))
    # One violation for each mutating subquery, not for each kind.
    for violation in set(deletes):
        found.violations.extend([violation] * (deletes.count(violation) - 1))
    del found.violations[MAX_VIOLATIONS:]


def _add_table(found: Analysis, table: exp.Table) -> None:
    parts = [
        _identifier_part(table.args.get(part)) for part in ("catalog", "db", "this")
        if table.args.get(part) is not None
    ]
    name = tuple(part for part in parts if part is not None)
    if len(name) == len(parts) and name and name not in found.tables:
        found.tables.append(name)


# ==================== The text against the tree ====================


def _alias_starts(root: exp.Expression) -> Set[int]:
    """Where the names of aliases with a column list start: ``x (a, b)`` in
    ``WITH x (a, b) AS`` is not a call."""
    return {
        alias.this.meta.get("start", -1) for alias in root.find_all(exp.TableAlias)
        if isinstance(alias.this, exp.Identifier) and alias.args.get("columns")
    }


def _call_violation(token, before, dialect: str) -> Optional[str]:
    """What is wrong with *token*, which stands before "(" and may call a
    function; *before* is the token in front of it."""
    if token.token_type == TokenType.IDENTIFIER:
        return f"A quoted name is called as a function: {token.text[:_MAX_LABEL]}"
    words = _WORD.findall(token.text)
    if token.token_type in (TokenType.STRING, TokenType.NUMBER) or not words:
        return None
    if before is not None and before.token_type == TokenType.DOT:
        return f"A function is called through a schema: {token.text[:_MAX_LABEL]}"
    word = words[-1]
    if word.upper() in known.SYNTAX_WORDS | known.TYPE_WORDS or word.lower() in known.FUNCTIONS[dialect]:
        return None
    return f"Function not known to be read-only: {word[:_MAX_LABEL]}"


def _is_lost_name(token, names: Set[int], dialect: str) -> bool:
    """Whether *token* is a name that is not in the tree. *names* holds
    where the names of the tree start."""
    if token.start in names:
        return False
    if token.token_type == TokenType.IDENTIFIER:
        return True
    word = token.text.upper()
    return token.token_type == TokenType.VAR and not (
        word in known.CLAUSE_WORDS | known.SYNTAX_WORDS | known.TYPE_WORDS
        or word.lower() in known.FUNCTIONS[dialect]
    )


def _is_loose_dot(tokens: list, at: int, names: Set[int]) -> bool:
    """Whether the token at *at* is a dot that does not join two names, or
    a name and ``*``."""
    if tokens[at].token_type != TokenType.DOT:
        return False
    if at == 0 or at + 1 == len(tokens) or tokens[at - 1].start not in names:
        return True
    return tokens[at + 1].start not in names and tokens[at + 1].token_type != TokenType.STAR


def _check_types(found: Analysis, tokens: list, root: exp.Expression) -> None:
    """PostgreSQL: check each type by the name written in the query."""
    names = _name_starts(root)
    for token in tokens:
        if token.token_type.name not in known.DATA_TYPES or token.start in names:
            continue
        if " ".join(token.text.upper().split()) not in known.POSTGRES_TYPE_NAMES:
            found.refuse(f"Data type not known to be safe: {token.text[:_MAX_LABEL]}")


def _name_starts(root: exp.Expression) -> Set[int]:
    """Where in the query the names of the tree start."""
    return {name.meta.get("start", -1) for name in root.find_all(exp.Identifier)}


def _bare_aliases(tokens: list, root: exp.Expression) -> List[str]:
    """The names given to a value without AS."""
    after_as = {
        token.start for before, token in zip(tokens, tokens[1:], strict=False)
        if before.token_type == TokenType.ALIAS
    }
    return [
        alias.alias for alias in root.find_all(exp.Alias)
        if alias.args["alias"].meta.get("start", -1) not in after_as
    ]


# The tokens of %s and of %(n)s, and which of them can look like a name.
_PERCENT_PARAMETERS = (
    ((TokenType.MOD, "s"), (1,)),
    ((TokenType.MOD, TokenType.L_PAREN, None, TokenType.R_PAREN, "s"), (2, 4)),
)


def _is_parameter_name(tokens: list, at: int) -> bool:
    """Whether the token at *at* is the n in ``:n``, ``@n`` or ``%(n)s``, or
    one of the two s in ``%s`` and ``%(n)s``."""
    if tokens[at].token_type == TokenType.IDENTIFIER or at == 0:
        return False
    before = tokens[at - 1]
    if before.token_type in (TokenType.COLON, TokenType.PARAMETER):
        return before.start + 1 == tokens[at].start
    return any(
        at >= place and _matches(tokens[at - place:at - place + len(shape)], shape)
        for shape, places in _PERCENT_PARAMETERS for place in places
    )


def _matches(tokens: list, shape: tuple) -> bool:
    """Whether *tokens* are those of *shape*: a type, a word, or None for any."""
    return len(tokens) == len(shape) and all(
        want is None or (token.text == want if isinstance(want, str) else token.token_type == want)
        for token, want in zip(tokens, shape, strict=True)
    )


def _is_word(text: str) -> bool:
    """Whether *text* is letters, digits and underscores only."""
    return text.replace("_", "a").isalnum()


def _other_words(tokens: list, root: exp.Expression, dialect: str) -> List[str]:
    """The words of the query that sqlglot did not read as a name, and that
    the database might: it reads ``date_trunc(name, now())`` and, in MySQL,
    ``SELECT text 'x'`` without a column. Left out are the words that are
    surely a type, a function, a parameter or a reserved word."""
    names = _name_starts(root)
    words = []
    for at, token in enumerate(tokens):
        if token.start in names or not _is_word(token.text) or token.token_type in (
            TokenType.STRING, TokenType.NUMBER
        ):
            continue
        if token.token_type != TokenType.IDENTIFIER and (
            _is_syntax(tokens, at, dialect) or _is_word_by_place(tokens, at, names)
        ):
            continue
        words.append(token.text)
    return words


def _is_syntax(tokens: list, at: int, dialect: str) -> bool:
    """Whether the word at *at* can only be a type, a function, a parameter
    or a reserved word."""
    word = tokens[at].text.upper()
    before = tokens[at - 1].token_type if at else None
    after = tokens[at + 1].token_type if at + 1 < len(tokens) else None
    return (
        word in known.NEVER_A_COLUMN
        or before in (TokenType.ALIAS, TokenType.DCOLON)
        or after == TokenType.L_PAREN
        or (after == TokenType.STRING and word in known.LITERAL_TYPES[dialect])
        or (word != "S" and _is_parameter_name(tokens, at))
    )


# What can end a value, besides a name.
_VALUE_ENDS = frozenset({
    TokenType.STRING, TokenType.NUMBER, TokenType.R_PAREN, TokenType.END, TokenType.NULL,
})


def _is_word_by_place(tokens: list, at: int, names: Set[int]) -> bool:
    """Whether the word at *at* stands where no column can: YEAR in
    ``EXTRACT(YEAR FROM d)``, MONTH in ``INTERVAL '1' MONTH``, DESC after a
    value, or LAST in ``NULLS LAST``. SQLite takes DESC for a column where a
    value starts."""
    word = tokens[at].text.upper()
    before = [token.text.upper() for token in tokens[max(at - 2, 0):at]]
    after = tokens[at + 1].token_type if at + 1 < len(tokens) else None
    if not before:
        return False
    if word in ("ASC", "DESC"):
        return tokens[at - 1].start in names or tokens[at - 1].token_type in _VALUE_ENDS
    if word in ("FIRST", "LAST"):
        return before[-1] == "NULLS"
    if before == ["EXTRACT", "("]:
        return after == TokenType.FROM
    return before[0] == "INTERVAL" and tokens[at - 1].token_type in (TokenType.STRING, TokenType.NUMBER)


def _check_nothing_is_lost(found: Analysis, tokens: list, root: exp.Expression, dialect: str) -> None:
    """Refuse a query of which sqlglot left something out or added
    something. It mends text that is not SQL: it reads ``x..accounts`` and
    ``FROM FROM.accounts`` as the table accounts, and from version 30
    ``TABLE users`` as a SELECT."""
    names = _name_starts(root)
    if any(
        _is_lost_name(token, names, dialect) and not _is_parameter_name(tokens, at)
        for at, token in enumerate(tokens)
    ):
        found.refuse("SQL parse error: a name in the query was not understood")
    if any(_is_loose_dot(tokens, at, names) for at in range(len(tokens))):
        found.refuse("SQL parse error: a dot without a name on each side")
    written = sum(token.token_type == TokenType.SELECT for token in tokens)
    selects = list(root.find_all(exp.Select))
    if written != len(selects) or not all(select.expressions for select in selects):
        found.refuse("SQL parse error: a query without SELECT, or a SELECT of nothing")


def _check_calls(found: Analysis, tokens: list, root: exp.Expression, dialect: str) -> None:
    """Check each function by the name written in the query. The tree alone
    is not enough: sqlglot reads LEN(x) as LENGTH(x) in any dialect, while
    PostgreSQL would call a routine someone named len."""
    aliases = _alias_starts(root)
    for at in range(len(tokens) - 1):
        token = tokens[at]
        if tokens[at + 1].token_type != TokenType.L_PAREN or token.start in aliases:
            continue
        violation = _call_violation(token, tokens[at - 1] if at else None, dialect)
        if violation:
            found.refuse(violation)


# ==================== Entry point ====================


def _statements(sql: str, dialect: str) -> List[exp.Expression]:
    """The statements in *sql*, without the empty ones around a semicolon."""
    return [
        statement for statement in sqlglot.parse(sql, read=dialect)
        if statement is not None and statement.key != "semicolon"
    ]


def _refuse_stacked(found: Analysis, sql: str, dialect: str) -> None:
    found.refuse("Multiple statements in one query")
    try:
        statements = _statements(sql, dialect)
    except Exception:  # The query is refused already; this only adds detail.
        statements = []
    for statement in statements:
        if _unwrapped(statement).key not in known.QUERY_NODES:
            _refuse_statement(found, statement)
    found.query_type = "MULTIPLE"


def _parse_problem(error: ParseError) -> str:
    """What sqlglot could not parse, and where."""
    first = error.errors[0] if error.errors else {}
    problem = first.get("description") or "the query could not be read"
    if not first.get("line"):
        return problem
    return f"{problem} (line {first['line']}, column {first.get('col')})"


def _name_bracketed_mutations(found: Analysis, sql: str, dialect: str) -> None:
    """Name each statement in brackets that writes, in a query that did not
    parse: ``SELECT * FROM (DELETE FROM users)``. Only adds detail."""
    tokens = sqlglot.tokenize(sql, read=dialect)
    for before, token in zip(tokens, tokens[1:], strict=False):
        if before.token_type == TokenType.L_PAREN and token.text.upper() in known.MUTATIONS.values():
            found.refuse(f"Mutation detected: {token.text.upper()} in brackets")


def analyse(sql: str, dialect: str) -> Analysis:
    """Read *sql* as *dialect* does and list everything in it that is not
    known to be read-only. Never raises for what the query contains."""
    found = Analysis()
    if not isinstance(sql, str):
        found.refuse(f"The query must be a string, not {type(sql).__name__}")
        return found
    try:
        segments = split_sql(sql, dialect)
        text = without_comments(sql, segments)
        if is_stacked(sql, segments):
            _refuse_stacked(found, text, dialect)
            return found
        statements = _statements(text, dialect)
        if len(statements) != 1:
            found.refuse("SQL parse error: expected exactly one statement")
            return found
        root = statements[0]
        if _unwrapped(root).key not in known.QUERY_NODES:
            _refuse_statement(found, root)
            return found
        found.query_type = "SELECT"
        _check_nodes(found, root, dialect)
        tokens = sqlglot.tokenize(text, read=dialect)
        _check_calls(found, tokens, root, dialect)
        _check_nothing_is_lost(found, tokens, root, dialect)
        if dialect == "postgres":
            _check_types(found, tokens, root)
        found.bare_aliases = _bare_aliases(tokens, root)
        found.other_words = _other_words(tokens, root, dialect)
        found.tree = root
    except UnreadableSQL as error:
        found.refuse(error.violation)
    except ParseError as error:
        found.refuse(f"SQL parse error: {_parse_problem(error)}")
        _name_bracketed_mutations(found, text, dialect)
    except Exception:  # A query that cannot be read is refused.
        found.refuse("SQL parse error: the query could not be read")
    return found


# ==================== Restricted columns ====================


def _is_row_count(star: exp.Star) -> bool:
    """COUNT(*) reads no column; COUNT(t.*) and COUNT(DISTINCT *) do."""
    parent = star.parent
    return isinstance(parent, exp.Count) and parent.this is star and not parent.expressions


def _holds_only_a_query(source: Optional[exp.Expression]) -> bool:
    """Whether *source* is one query in brackets, however many. In
    ``((SELECT id FROM t) q JOIN accounts)`` the brackets hold a join too."""
    while isinstance(source, exp.Subquery):
        if source.args.get("joins"):
            return False
        source = source.this
    return isinstance(source, exp.Expression) and source.key in known.QUERY_NODES


def _reads_checked_query(source: Optional[exp.Expression], dialect: str) -> bool:
    """Whether *source* is a subquery or CTE, whose own columns are checked
    where it is written."""
    if source is None or source.args.get("joins"):
        return False
    if isinstance(source, exp.Subquery):
        return _holds_only_a_query(source)
    return isinstance(source, exp.Table) and _is_cte(source, dialect)


def _starred_sources(select: exp.Select, item: exp.Expression) -> List[Optional[exp.Expression]]:
    """What ``*`` reads in *select*: every source, or for ``q.*`` those that
    go by the name q. ``[None]`` when that cannot be told, as with a join in
    brackets: SQLite reads ``q.*`` from the tables inside it too."""
    clause = _from_clause(select)
    sources = [clause.this if clause is not None else None]
    sources += [join.this for join in select.args.get("joins") or []]
    if not isinstance(item, exp.Column):
        return sources
    if item.args.get("db") or not all(_has_one_name(source) for source in sources):
        return [None]
    wanted = spellings(item.table)
    return [s for s in sources if spellings(s.alias_or_name) & wanted] or [None]


def _has_one_name(source: Optional[exp.Expression]) -> bool:
    """Whether *source* is one table or subquery, not a join."""
    if source is None or source.args.get("joins"):
        return False
    return isinstance(source, exp.Table) or _holds_only_a_query(source)


def _star_is_checked(star: exp.Star, dialect: str) -> bool:
    if _is_row_count(star):
        return True
    item = star.parent if isinstance(star.parent, exp.Column) else star
    select = item.parent
    if not isinstance(select, exp.Select):
        return False
    return all(_reads_checked_query(source, dialect) for source in _starred_sources(select, item))


def _table_names(root: exp.Expression, dialect: str) -> Set[str]:
    """The names and aliases that stand for the rows of a real table."""
    names: Set[str] = set()
    for source in root.find_all(exp.Table, exp.Subquery):
        if not _reads_checked_query(source, dialect):
            names |= spellings(source.name) if isinstance(source, exp.Table) else set()
            names |= spellings(source.alias)
    return names - {""}


def _is_natural(join: exp.Join) -> bool:
    return str(join.args.get("method") or "").upper() == "NATURAL"


def _renames_columns(source: exp.Expression, dialect: str) -> bool:
    """Whether *source*, a table or a join in brackets, gives its columns new
    names. A subquery or CTE may: its own columns are checked where it is written."""
    alias = source.args.get("alias")
    if alias is None or not alias.args.get("columns"):
        return False
    return not _reads_checked_query(source, dialect)


def _unnamed_reads(root: exp.Expression, dialect: str) -> Iterator[str]:
    """The ways the query reads columns without naming them."""
    if any(not _star_is_checked(star, dialect) for star in root.find_all(exp.Star)):
        yield "* reads every column"
    if any(_is_natural(join) for join in root.find_all(exp.Join)):
        yield "NATURAL JOIN compares every shared column"
    if any(_renames_columns(source, dialect) for source in root.find_all(exp.Table, exp.Subquery)):
        yield "a table's columns are renamed"
    if any(node.key in known.PATH_NODES for node in root.walk()):
        yield "a JSON or array value is read by path"
    names = list(_named_columns(root))
    for name, _ in names:
        if _is_key_alias(name, dialect):
            yield f"{name[:_MAX_LABEL]} can be another name of a key column"
    if dialect == "postgres":
        tables = _table_names(root, dialect)
        for name, qualifier in names:
            yield from _row_reads(name, qualifier, tables)
    if dialect == "sqlite":
        yield from _full_text_reads(root, names)


def _named_columns(root: exp.Expression) -> Iterator[Tuple[str, str]]:
    """(column, qualifier) for each column the query names."""
    for column in root.find_all(exp.Column):
        if not isinstance(column.this, exp.Star):
            yield column.name, column.table
    for join in root.find_all(exp.Join):
        # Anything else in USING is a violation of its own.
        for name in join.args.get("using") or []:
            if isinstance(name, (exp.Identifier, exp.Column)):
                yield name.name, ""


def _is_key_alias(name: str, dialect: str) -> bool:
    return _ascii_lower(name) in known.KEY_ALIASES[dialect]


def _full_text_reads(root: exp.Expression, names: List[Tuple[str, str]]) -> Iterator[str]:
    """SQLite: a full-text table has a hidden column with the table's own
    name, and ``docs = 'word'`` searches every column of docs."""
    tables: Dict[str, Set[str]] = {}
    for table in root.find_all(exp.Table):
        if not _is_cte(table, "sqlite"):
            tables.setdefault(_ascii_lower(table.alias_or_name), set()).add(_ascii_lower(table.name))
    every = set().union(*tables.values())
    # A subquery or a join in brackets can go by the name of a table elsewhere.
    unsure = {_ascii_lower(source.alias) for source in root.find_all(exp.Subquery)}
    for name, qualifier in names:
        source = _ascii_lower(qualifier)
        reach = every if source in unsure else tables.get(source, every)
        if _ascii_lower(name) in reach:
            yield f"{name[:_MAX_LABEL]} can stand for every column of a full-text table"


def _row_reads(name: str, qualifier: str, tables: Set[str]) -> Iterator[str]:
    """PostgreSQL: a table's name used as a value is its whole row, and
    ``t.to_json`` calls to_json on it."""
    if not qualifier and spellings(name) & tables:
        yield f"{name[:_MAX_LABEL]} is a whole row"
    if spellings(qualifier) & tables and _ascii_lower(name) in known.ROW_FUNCTIONS:
        yield f"{name[:_MAX_LABEL]} reads a whole row"


def restricted_column_violations(
    query: Analysis, restricted: Iterable[str], dialect: str
) -> List[str]:
    """Each way the query, one that has a tree, reads a restricted column,
    or could without naming it."""
    refused: Set[str] = set()
    for name in restricted:
        refused |= spellings(name)
    found = Analysis()
    for name, _ in _named_columns(query.tree):
        if spellings(name) & refused:
            found.refuse(f"Restricted column access: {name[:_MAX_LABEL]}")
    for name in query.bare_aliases:
        # MariaDB reads SELECT SQL_CACHE ssn as the column ssn. Which words do
        # that differs by version, so AS has to show that it is an alias.
        if spellings(name) & refused or _is_key_alias(name, dialect):
            found.refuse(
                f"Restricted columns cannot be ruled out: {name[:_MAX_LABEL]} is an alias without AS"
            )
    for word in query.other_words:
        if spellings(word) & refused:
            found.refuse(
                f"Restricted columns cannot be ruled out: {word[:_MAX_LABEL]} may be a column or a word of SQL"
            )
    for read in _unnamed_reads(query.tree, dialect):
        found.refuse(f"Restricted columns cannot be ruled out: {read}")
    return found.violations
