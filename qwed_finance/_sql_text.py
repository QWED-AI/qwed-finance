"""Split SQL text into code, strings, quoted names and comments.

QueryGuard analyses a query with sqlglot, and the database then runs it. The
analysis only describes what runs if both split the text into the same
tokens. This module splits it by the rules PostgreSQL, MySQL and SQLite share
and refuses text that one of them, or one of their server settings, could
split another way:

- a backslash (an escape in MySQL unless NO_BACKSLASH_ESCAPES is set, and in
  PostgreSQL when standard_conforming_strings is off);
- ``--`` that is not followed by whitespace (not a comment in MySQL);
- a comment inside a comment (only PostgreSQL nests them), a comment MySQL or
  MariaDB executes, and a comment or string that does not end;
- a string with a prefix (``E'...'``, ``U&'...'``, ``_utf8'...'``) and a
  dollar-quoted string;
- a string in double quotes in MySQL, which ANSI_QUOTES turns into a name;
- a number with letters right after it: MySQL reads ``1e1FROM users`` as
  ``1e1 FROM users``, and ``1FROM users`` as a column named 1FROM;
- in SQLite, ``::`` and a parameter with a bracket right after it: SQLite
  reads all of ``$1::char('...')`` as the name of one parameter, up to the
  first space, so the string is no string;
- control characters, a lone carriage return, and invisible or unusual
  characters outside strings and comments.

Comments are removed before parsing, so they can hide nothing.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Iterator, List, Set, Tuple

MAX_SQL_CHARS = 20_000
MAX_PAREN_DEPTH = 50

CODE = "code"
STRING = "string"
QUOTED_NAME = "quoted name"
COMMENT = "comment"

# MySQL runs the body of /*! ... */ (and /*!NNNNN ... */), MariaDB also
# /*M! ... */ (GHSA-q8r4-6gpp-5fx2). Matched anywhere in the text, strings
# included: a false refusal is preferred over an unanalysed query.
_EXECUTABLE_COMMENT = re.compile(r"/\*[mM]?!")
EXECUTABLE_COMMENT_VIOLATION = (
    "Executable comment (/*! ... */) detected: its content is executed "
    "by MySQL/MariaDB but invisible to analysis"
)

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]|\r(?!\n)")
# A digit that starts a word, unless a whole number starts there: 1, 1.5,
# 1e+5, 1.e5 or 0x1F.
_NUMBER = r"(?:\d+(?:\.?[eE][+-]?\d+)?|0[xX][0-9a-fA-F]+)(?!\w)(?!\.[^\W\d])"
_GLUED_NUMBER = re.compile(rf"(?<!\w)(?!{_NUMBER})\d")
# In SQLite a parameter's name goes on through :: and one (...).
_SQLITE_LONG_PARAMETER = re.compile(r"::|#|[$:@]\w*\(")
_WHITESPACE = " \t\r\n"
_NAME_QUOTES = {"postgres": '"', "mysql": "`", "sqlite": '"`'}


class UnreadableSQL(ValueError):
    """The text can be read in more than one way, or is too large to read.
    ``violation`` says which, in words of this module only."""

    def __init__(self, violation: str):
        super().__init__(violation)
        self.violation = violation


@dataclass(frozen=True)
class Segment:
    """``sql[start:end]``, quotes and comment markers included."""

    kind: str
    start: int
    end: int


def _quoted_end(sql: str, start: int) -> int:
    """The index after the quoted run at *start*; a doubled quote is one
    quote inside it."""
    quote = sql[start]
    at = start + 1
    while True:
        at = sql.find(quote, at)
        if at < 0:
            raise UnreadableSQL(f"Unterminated {quote} in the query")
        if sql[at + 1 : at + 2] != quote:
            return at + 1
        at += 2


def _line_comment_end(sql: str, start: int) -> int:
    end = sql.find("\n", start)
    return len(sql) if end < 0 else end


def _block_comment_end(sql: str, start: int) -> int:
    end = sql.find("*/", start + 2)
    if end < 0:
        raise UnreadableSQL("Unterminated /* comment in the query")
    if "/*" in sql[start + 2 : end]:
        raise UnreadableSQL("A comment inside a comment is read differently by different databases")
    return end + 2


def _is_name_character(char: str) -> bool:
    return char.isalnum() or char in "_$&"


def _check_string_start(sql: str, at: int, dialect: str) -> None:
    if sql[at] == '"' and dialect == "mysql":
        raise UnreadableSQL('"..." is a string or a name in MySQL, depending on ANSI_QUOTES')
    if at and _is_name_character(sql[at - 1]):
        raise UnreadableSQL("A string or quoted name with a prefix is not supported")


def _run_at(sql: str, at: int, dialect: str) -> Tuple[str, int]:
    """(kind, end) of the string, quoted name or comment that starts at
    *at*, or (CODE, at + 1)."""
    char, pair = sql[at], sql[at : at + 2]
    if char == "'" or char in _NAME_QUOTES[dialect] or char == '"':
        _check_string_start(sql, at, dialect)
        return (STRING if char == "'" else QUOTED_NAME), _quoted_end(sql, at)
    if pair == "--":
        if sql[at + 2 : at + 3] and sql[at + 2] not in _WHITESPACE:
            raise UnreadableSQL("-- without a space after it is not a comment in MySQL")
        return COMMENT, _line_comment_end(sql, at)
    if char == "#" and dialect == "mysql":
        return COMMENT, _line_comment_end(sql, at)
    if pair == "/*":
        return COMMENT, _block_comment_end(sql, at)
    return CODE, at + 1


def _runs(sql: str, dialect: str) -> Iterator[Segment]:
    at = code_start = 0
    while at < len(sql):
        kind, end = _run_at(sql, at, dialect)
        if kind != CODE:
            if at > code_start:
                yield Segment(CODE, code_start, at)
            yield Segment(kind, at, end)
            code_start = end
        at = end
    if len(sql) > code_start:
        yield Segment(CODE, code_start, len(sql))


def _check_code(code: str, dialect: str) -> None:
    """Refuse characters that a database reads differently from sqlglot."""
    for char in code:
        if ord(char) > 126 and unicodedata.category(char)[0] not in "LM":
            raise UnreadableSQL(f"Unexpected character U+{ord(char):04X} outside a string")
    refused = "`[{" if dialect == "sqlite" else "`{"
    refused += "@" if dialect == "mysql" else ""
    found = next((char for char in code if char in refused), None)
    if found:
        raise UnreadableSQL(f"Unexpected {found} outside a string")
    if re.search(r"\$(?!\d)", code, re.ASCII) or re.search(r"\w\$", code):
        raise UnreadableSQL("$ is only supported in a numbered parameter such as $1")
    if dialect == "sqlite" and _SQLITE_LONG_PARAMETER.search(code):
        raise UnreadableSQL("SQLite reads ::, # and a bracket right after a parameter as part of its name")
    if _GLUED_NUMBER.search(code):
        raise UnreadableSQL("A number with letters right after it: put a space between them, or quote a name")


def _check_depth(sql: str, segments: List[Segment]) -> None:
    depth = 0
    for segment in segments:
        if segment.kind != CODE:
            continue
        for char in sql[segment.start : segment.end]:
            depth += (char == "(") - (char == ")")
            if depth > MAX_PAREN_DEPTH:
                raise UnreadableSQL(f"More than {MAX_PAREN_DEPTH} nested brackets")


def split_sql(sql: str, dialect: str) -> List[Segment]:
    """The segments of *sql*, in order and without gaps, or UnreadableSQL."""
    if len(sql) > MAX_SQL_CHARS:
        raise UnreadableSQL(f"The query is longer than {MAX_SQL_CHARS} characters")
    if _EXECUTABLE_COMMENT.search(sql):
        raise UnreadableSQL(EXECUTABLE_COMMENT_VIOLATION)
    if _CONTROL.search(sql):
        raise UnreadableSQL("Control character in the query")
    if "\\" in sql:
        raise UnreadableSQL("A backslash is read differently depending on server settings")
    segments = list(_runs(sql, dialect))
    for segment in segments:
        if segment.kind == CODE:
            _check_code(sql[segment.start : segment.end], dialect)
    _check_depth(sql, segments)
    return segments


def without_comments(sql: str, segments: List[Segment]) -> str:
    """*sql* with each comment replaced by one space, as databases read it."""
    return "".join(
        " " if segment.kind == COMMENT else sql[segment.start : segment.end]
        for segment in segments
    )


def is_stacked(sql: str, segments: List[Segment]) -> bool:
    """Whether anything but semicolons, whitespace and comments follows the
    first semicolon."""
    ended = False
    for segment in segments:
        if segment.kind == COMMENT:
            continue
        text = sql[segment.start : segment.end]
        if segment.kind == CODE and not ended:
            _, semicolon, text = text.partition(";")
            ended = bool(semicolon)
        if ended and text.strip(_WHITESPACE + ";"):
            return True
    return False


def inside_quote_pairs(sql: str, strings: List[Segment]) -> Set[int]:
    """Each index between the two quotes of a doubled quote in *strings*.
    Text that starts or ends there holds half of an escaped quote."""
    middles: Set[int] = set()
    for string in strings:
        at = sql.find("''", string.start + 1, string.end - 1)
        while at >= 0:
            middles.add(at + 1)
            at = sql.find("''", at + 2, string.end - 1)
    return middles
