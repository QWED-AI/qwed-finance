"""
Query Guard - SQL safety verification using AST analysis
Ensures LLM-generated SQL queries are read-only and access only allowed tables

The guard admits what it knows and refuses the rest: one SELECT built from
statement parts, functions and data types listed in ``_sql_functions``.
"""

from dataclasses import dataclass
from enum import Enum
from bisect import bisect_right
from typing import Iterable, List, Optional, Set, Tuple
import re

from sqlglot import exp

from ._sql_analysis import (
    Analysis,
    analyse,
    display_name,
    parse_table_name,
    resolve_dialect,
    restricted_column_violations,
    table_key,
)
from ._sql_text import STRING, Segment, inside_quote_pairs, split_sql


class QueryRisk(Enum):
    """Risk levels for SQL queries"""
    SAFE = "safe"           # One read-only SELECT, allowed tables
    MEDIUM = "medium"       # The same, with joins or set operations
    HIGH = "high"           # Refused
    CRITICAL = "critical"   # DROP/TRUNCATE detected, or possible injection


@dataclass
class QueryResult:
    """Result of a SQL query verification"""
    safe: bool
    risk_level: QueryRisk
    query_type: str
    tables_accessed: List[str]
    violations: List[str]
    sanitized_query: Optional[str] = None


_NUMBER = re.compile(r"-?\d{1,40}(?:\.\d{1,40})?", re.ASCII)
_TOO_LARGE = 10**40
_EDGE = "%_ \t\r\n"
_WORD = re.compile(r"\w+")
_NOT_ONE_LITERAL = (
    "Possible SQL injection: the user input is not confined to one string or "
    "number in the query. Pass it as a query parameter"
)
_INPUT_NOT_FOUND = (
    "Possible SQL injection: the user input is not in the query as given. If "
    "it is passed separately, as a query parameter, say so with bound=True"
)
_NO_PARAMETER = (
    "Possible SQL injection: the user input is said to be bound, but the query "
    "has no parameter it could be passed in"
)


def _names(names: Iterable[str], what: str) -> List[str]:
    """*names* as a list. A bare string would be read as its letters."""
    if names is None or isinstance(names, (str, bytes)):
        given = "None" if names is None else "one string"
        raise ValueError(f"{what} must be a set or list of names, not {given}")
    return list(names)


def _column_name(entry: str) -> str:
    """The column of a restricted-column entry. ``users.ssn`` restricts
    ``ssn`` in every table, since the table a column belongs to is not
    always written in a query."""
    if not isinstance(entry, str):
        raise ValueError(f"A restricted column must be a string, not {type(entry).__name__}")
    return parse_table_name(entry)[-1][0]


def _is_escaped(sql: str, string: Segment, text: str, start: int, end: int) -> bool:
    """Whether the place is part of *text* with its quotes doubled, where the
    quote at the edge of *text* is also at the edge of the string.

    For O' the string is 'O'''. In 'O'' AND kind = ''x' the quote was not
    doubled: it is O' and 'x, which made one string of two. Only spaces and
    the signs of LIKE, % and _, may stand between the text and the edge.
    """
    core = text.strip("'")
    if not core:
        return False
    before = len(text) - len(text.lstrip("'"))
    after = len(text) - len(text.rstrip("'"))
    first, last = start - before, end + after
    return (
        sql[first:last].lower() == text.replace("'", "''").lower()
        and (not before or not sql[string.start + 1:first].strip(_EDGE))
        and (not after or not sql[last:string.end - 1].strip(_EDGE))
    )


class QueryGuard:
    """
    Deterministic SQL safety verification using AST analysis.
    Prevents LLM-generated queries from mutating data or accessing restricted tables.

    A query is safe only when all of it is known to be read-only. An unknown
    statement, function, clause or data type is a violation.
    """

    def __init__(self, allowed_tables: Optional[Set[str]] = None, dialect: str = "postgres"):
        """
        Initialize the Query Guard.

        Args:
            allowed_tables: Names of the tables the AI is allowed to query,
                           written as in SQL: ``accounts`` is the table a
                           query names without a schema, ``public.accounts``
                           the one it names with it, and ``"Accounts"`` a
                           case-sensitive name. If None, all tables are
                           allowed (only the read-only check). If empty, none.
            dialect: The database that will run the query: "postgres",
                    "mysql" (also MariaDB) or "sqlite". Databases read the
                    same text differently, so a verdict holds only for this one.

        Raises:
            ValueError: for an unsupported dialect or a name that is not one.
        """
        self.dialect = resolve_dialect(dialect)
        self.allowed_tables = allowed_tables
        self._allowed_keys(allowed_tables)  # Report a wrong name now.

    # ==================== Results ====================

    def _allowed_keys(self, allowed: Optional[Iterable[str]]) -> Optional[Set[Tuple[str, ...]]]:
        if allowed is None:
            return None
        return {
            table_key(parse_table_name(entry), self.dialect)
            for entry in _names(allowed, "allowed_tables")
        }

    @staticmethod
    def _result(found: Analysis, extra: Iterable[str] = ()) -> QueryResult:
        """The result for *found*, with the violations in *extra* added."""
        violations = found.violations + [v for v in extra if v not in found.violations]
        if found.critical:
            risk = QueryRisk.CRITICAL
        elif violations:
            risk = QueryRisk.HIGH
        elif found.combines_sources:
            risk = QueryRisk.MEDIUM
        else:
            risk = QueryRisk.SAFE
        return QueryResult(
            safe=not violations,
            risk_level=risk,
            query_type=found.query_type,
            tables_accessed=[display_name(table) for table in found.tables],
            violations=violations,
        )

    # ==================== Read-Only Safety ====================

    def verify_readonly_safety(self, sql_query: str) -> QueryResult:
        """
        Verify that a SQL query is read-only: one SELECT, with nothing in it
        that is not known to only read.

        Args:
            sql_query: The SQL query to validate

        Returns:
            QueryResult with safety status
        """
        return self._result(analyse(sql_query, self.dialect))

    # ==================== Table Access Control ====================

    def verify_table_access(
        self,
        sql_query: str,
        allowed_tables: Optional[Set[str]] = None
    ) -> QueryResult:
        """
        Verify that a SQL query only accesses allowed tables.

        A table must match an allowed name in full: ``secret.accounts`` is
        not ``accounts``. The name of a CTE is not a table.

        Args:
            sql_query: The SQL query to validate
            allowed_tables: Allowed table names (overrides the instance
                           default unless None). An empty set allows none.

        Returns:
            QueryResult with access verification
        """
        allowed = self._allowed_keys(
            self.allowed_tables if allowed_tables is None else allowed_tables
        )
        found = analyse(sql_query, self.dialect)
        if allowed is None:
            return self._result(found)
        return self._result(found, [
            f"Unauthorized table access: {display_name(table)}"
            for table in found.tables if table_key(table, self.dialect) not in allowed
        ])

    # ==================== Column Access Control ====================

    def verify_column_access(
        self,
        sql_query: str,
        restricted_columns: Set[str]
    ) -> QueryResult:
        """
        Verify that a SQL query doesn't access restricted columns (PII).

        A read that could reach a restricted column without naming it is a
        violation too: ``*`` over a table, a whole row, NATURAL JOIN, and a
        path into a JSON value. A JSON column read whole is not looked into:
        restrict the column itself if it can hold restricted data.

        Args:
            sql_query: The SQL query to validate
            restricted_columns: Column names that are restricted, in every
                table and whatever their case

        Returns:
            QueryResult with column access verification
        """
        restricted = [_column_name(entry) for entry in _names(restricted_columns, "restricted_columns")]
        found = analyse(sql_query, self.dialect)
        if found.tree is None or not restricted:
            return self._result(found)
        return self._result(
            found, restricted_column_violations(found, restricted, self.dialect)
        )

    # ==================== SQL Injection Prevention ====================

    def verify_no_injection(
        self,
        sql_query: str,
        user_input: str | int,
        bound: bool = False
    ) -> QueryResult:
        """
        Verify that user input doesn't introduce SQL injection.

        Input that stays inside one string or number cannot change what the
        query does, whatever words it holds. So the input must be found, and
        only there. There is no list of attack patterns to miss one.

        A query parameter is safer still, but the query's text cannot show
        which value the application binds to it. Say so with ``bound``.

        Check every input that goes into the query, each with a call of its
        own: two that look harmless can change the query together.

        Args:
            sql_query: The full SQL query
            user_input: The user-provided input that's in the query, as the
                user gave it
            bound: True if the application passes *user_input* to the
                database separately, as the value of a parameter such as
                ``?`` or ``%s``. The guard takes this on trust. It checks
                only that the query has a parameter, and that an input of
                more than one word is not written into the query as well.

        Returns:
            QueryResult with injection check
        """
        found = analyse(sql_query, self.dialect)
        violation = self._injection_violation(sql_query, user_input, bound, found)
        result = self._result(found, [violation] if violation else [])
        if not result.safe:
            result.risk_level = QueryRisk.CRITICAL
        return result

    def _injection_violation(
        self, sql_query: str, user_input: str | int, bound: bool, found: Analysis
    ) -> Optional[str]:
        if isinstance(user_input, bool) or not isinstance(user_input, (str, int)):
            return f"The user input must be a string, not {type(user_input).__name__}"
        if isinstance(user_input, int) and abs(user_input) >= _TOO_LARGE:
            return "The user input is a number of more than 40 digits"
        text = str(user_input).strip()
        if not text:
            return None
        if found.tree is None:
            return _NOT_ONE_LITERAL
        if bound and not any(found.tree.find_all(exp.Placeholder, exp.Parameter)):
            return _NO_PARAMETER
        if bound and (_WORD.fullmatch(text) or _NUMBER.fullmatch(text)):
            # A bound value such as "id" can also be the name of a column.
            return None
        return self._place_violation(sql_query, text, bound)

    def _place_violation(self, sql_query: str, text: str, bound: bool) -> Optional[str]:
        """What is wrong with where *text* is written in the query."""
        places = self._places(sql_query, text)
        if not places:
            return None if bound else _INPUT_NOT_FOUND
        if _NUMBER.fullmatch(text) or self._inside_strings(sql_query, text, places):
            return None
        return _NOT_ONE_LITERAL

    @staticmethod
    def _places(sql_query: str, text: str) -> List[Tuple[int, int]]:
        """Where *text* is in the query, as given or with its quotes doubled.
        ASCII case is ignored. A plain word or number is looked for as a
        whole word, so that "a" is not found in "balance"."""
        places = []
        for form in {text, text.replace("'", "''")}:
            pattern = re.escape(form)
            if _WORD.fullmatch(form) or _NUMBER.fullmatch(form):
                pattern = rf"(?<!\w){pattern}(?!\w)"
            # A lookahead, so overlapping places are all found.
            for match in re.finditer(f"(?=({pattern}))", sql_query, re.IGNORECASE):
                places.append(match.span(1))
        return places

    def _inside_strings(self, sql_query: str, text: str, places: List[Tuple[int, int]]) -> bool:
        # Text that split_sql refuses has no tree, so it does not get here.
        strings = [s for s in split_sql(sql_query, self.dialect) if s.kind == STRING]
        starts = [string.start for string in strings]
        broken = inside_quote_pairs(sql_query, strings)
        for start, end in places:
            # The last string that starts before the place.
            at = bisect_right(starts, start - 1) - 1
            if at < 0 or end >= strings[at].end:
                return False
            if (start in broken or end in broken) and not _is_escaped(
                sql_query, strings[at], text, start, end
            ):
                return False
        return True

    # ==================== Query Sanitization ====================

    def sanitize_query(self, sql_query: str) -> QueryResult:
        """
        Return a safe query unchanged in ``sanitized_query``.

        An unsafe query is refused with its violations. It is not rewritten:
        a query with its dangerous part removed is not the query that was
        asked for, and nothing shows that the rest is harmless.

        Args:
            sql_query: The SQL query to sanitize

        Returns:
            QueryResult, with the query if it is safe. The instance's
            ``allowed_tables`` applies.
        """
        result = self.verify_table_access(sql_query)
        if result.safe:
            result.sanitized_query = sql_query
        else:
            result.violations.append("Could not sanitize query")
        return result
