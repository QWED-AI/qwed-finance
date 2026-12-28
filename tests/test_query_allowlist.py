"""QueryGuard admits what it knows and refuses the rest (#49 to #57, #109, #47).

Each group holds the queries of one issue and the ways around its fix that
were tried: other keywords and endings, comments, tabs and newlines, case,
look-alike and invisible characters, and the sizes on both sides of a limit.
"""

import contextlib
import sqlite3

import pytest
from sqlglot import exp
from sqlglot.errors import ParseError

from _sql_samples import CALLS, query
from qwed_finance import CrossGuard, QueryGuard
from qwed_finance import _sql_analysis, _sql_text, query_guard
from qwed_finance._sql_functions import FUNCTIONS, POSTGRES_TYPE_NAMES
from qwed_finance.query_guard import QueryRisk

DIALECTS = ("postgres", "mysql", "sqlite")
PLAIN = "SELECT id FROM accounts"


def _tables(sql, allowed=("accounts",), dialect="postgres"):
    return QueryGuard(dialect=dialect).verify_table_access(sql, set(allowed))


def _columns(sql, restricted=("ssn",), dialect="postgres"):
    return QueryGuard(dialect=dialect).verify_column_access(sql, set(restricted))


# ==================== What still passes ====================


@pytest.mark.parametrize("sql", [
    "SELECT id, balance FROM accounts WHERE id = 1",
    "select Id from ACCOUNTS;",
    "SELECT id FROM accounts ; -- done",
    "SELECT\tid\r\nFROM\n accounts",
    "SELECT/**/id/* c */FROM/**/accounts",
    "SELECT customer_id, SUM(amount), COUNT(*) FROM accounts GROUP BY customer_id HAVING SUM(amount) > 10",
    "SELECT a.id FROM accounts a LEFT JOIN accounts b ON a.id = b.id",
    "WITH x AS (SELECT id FROM accounts) SELECT id FROM x",
    "WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM r WHERE n < 5) SELECT n FROM r",
    "(SELECT id FROM accounts) UNION ALL (SELECT id FROM accounts) ORDER BY 1",
    "SELECT id FROM accounts EXCEPT SELECT id FROM accounts",
    "SELECT SUM(x) FILTER (WHERE y > 1) OVER (PARTITION BY z ORDER BY d) FROM accounts",
    "SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY x) FROM accounts",
    "SELECT EXTRACT(year FROM d), DATE '2024-01-01', d - INTERVAL '1 day', CURRENT_DATE FROM accounts",
    "SELECT CASE WHEN a > 1 THEN 'x' ELSE 'y' END, x::numeric(10, 2) FROM accounts",
    "SELECT id FROM accounts WHERE note = 'please delete; drop this -- now'",
    "SELECT id FROM accounts WHERE name IN ('O''Brien', 'Zoë') AND id NOT IN (1, 2)",
    "SELECT id FROM accounts WHERE a = $1 AND b = %s AND c = :name AND d = ?",
    "SELECT id FROM accounts WHERE EXISTS (SELECT 1 FROM accounts b WHERE b.id = accounts.id)",
    "SELECT data->>'city', tags[1] FROM accounts",
    "SELECT DISTINCT ON (a) a FROM accounts ORDER BY a DESC NULLS LAST LIMIT 5 OFFSET 2",
    "SELECT größe FROM accounts",
    "SELECT EXTRACT(epoch FROM d), INTERVAL '1' day, d AT TIME ZONE 'UTC' FROM accounts ORDER BY id NULLS FIRST",
    "SELECT SUM(x) OVER (ORDER BY d ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) FROM accounts",
    "SELECT id FROM accounts ORDER BY id FETCH FIRST 5 ROWS ONLY",
])
def test_read_only_queries_pass(sql):
    result = _tables(sql)
    assert result.violations == []
    assert result.safe is True
    assert result.query_type == "SELECT"


@pytest.mark.parametrize(
    "dialect,name", [(d, n) for d in DIALECTS for n in sorted(FUNCTIONS[d])]
)
def test_every_listed_function_passes(dialect, name):
    assert _tables(query(name), dialect=dialect).violations == []


def test_the_samples_cover_the_list_exactly():
    assert set(CALLS) == set().union(*FUNCTIONS.values())


def test_risk_levels():
    guard = QueryGuard()
    assert guard.verify_readonly_safety(PLAIN).risk_level == QueryRisk.SAFE
    joined = guard.verify_readonly_safety("SELECT a.id FROM accounts a, accounts b")
    assert joined.risk_level == QueryRisk.MEDIUM
    # An unauthorised join used to stay MEDIUM.
    refused = _tables("SELECT a.id FROM accounts a JOIN users b ON a.id = b.id")
    assert refused.risk_level == QueryRisk.HIGH


# ==================== #49, #50: only a SELECT ====================


@pytest.mark.parametrize("sql", [
    "COPY accounts TO '/tmp/x'",
    "COPY accounts TO PROGRAM 'id'",
    "COPY accounts FROM '/tmp/x'",
    "COPY (SELECT id FROM accounts) TO '/tmp/x'",
    "SELECT * INTO accounts FROM accounts",
    "SELECT id INTO TEMP accounts FROM accounts",
    "LOAD DATA INPATH 'x' INTO TABLE accounts",
    "SET ROLE admin", "SET x = 1", "RESET ALL", "SHOW server_version",
    "USE accounts", "KILL 1", "VACUUM", "NOTIFY a", "LISTEN a", "CHECKPOINT",
    "BEGIN", "COMMIT", "LOCK TABLE accounts", "DO 'x'", "CALL p()", "EXECUTE p",
    "EXPLAIN SELECT id FROM accounts", "EXPLAIN ANALYZE DELETE FROM accounts",
    "PREPARE p AS SELECT id FROM accounts", "DECLARE c CURSOR FOR SELECT id FROM accounts",
    "ALTER TABLE accounts ADD x int", "GRANT ALL ON accounts TO x", "REVOKE ALL ON accounts FROM x",
    "MERGE INTO accounts USING accounts b ON true WHEN MATCHED THEN DELETE",
    "TRUNCATE/**/TABLE accounts", "TRUNCATE/* a */\n\tTABLE\taccounts", "tRuNcAtE accounts",
    "ALTER/**/TABLE accounts DROP x", "GRANT/**/ALL ON accounts TO x", "CALL/**/p()",
    "DROP/**/TABLE accounts", "DELETE/**/FROM accounts",
    "VALUES (1)", "TABLE accounts", "accounts", "1", "SELECT", "", " \n\t", ";", "-- x", "/* x */",
])
def test_anything_but_a_select_is_refused(sql):
    result = _tables(sql)
    assert result.safe is False
    assert result.violations


@pytest.mark.parametrize("sql", [
    "PRAGMA writable_schema = 1", "PRAGMA table_info(accounts)", "ATTACH 'x' AS y", "DETACH y",
    "REPLACE INTO accounts VALUES (1)", "VACUUM INTO 'x'", "REINDEX",
])
def test_sqlite_statements_are_refused(sql):
    assert _tables(sql, dialect="sqlite").safe is False


@pytest.mark.parametrize("sql", [
    "SELECT id FROM accounts INTO OUTFILE '/tmp/x'", "SELECT id INTO @x FROM accounts",
    "SELECT id FROM accounts LOCK IN SHARE MODE", "SELECT @x := 1", "SELECT @@datadir",
    "HANDLER accounts OPEN", "REPLACE INTO accounts VALUES (1)", "SELECT NEXT VALUE FOR s",
    "SELECT id FROM accounts PROCEDURE ANALYSE()", "SELECT SQL_NO_CACHE id FROM accounts",
    'SELECT "id" FROM accounts',
])
def test_mysql_forms_are_refused(sql):
    assert _tables(sql, dialect="mysql").safe is False


@pytest.mark.parametrize("sql", [
    "WITH d AS (DELETE FROM accounts RETURNING *) SELECT * FROM d",
    "WITH d AS (UPDATE accounts SET id = 1 RETURNING id) SELECT id FROM d",
    "WITH d AS (INSERT INTO accounts VALUES (1) RETURNING id) SELECT id FROM d",
])
def test_mutating_ctes_are_refused(sql):
    assert "Mutation detected in subquery" in str(_tables(sql).violations)


@pytest.mark.parametrize("lock", ["FOR UPDATE", "FOR SHARE", "FOR NO KEY UPDATE", "FOR UPDATE NOWAIT", "for\nupdate"])
def test_row_locks_are_refused(lock):
    assert _tables(f"{PLAIN} {lock}").safe is False


def test_statements_are_named_and_drop_is_critical():
    guard = QueryGuard()
    truncate = guard.verify_readonly_safety("TRUNCATE/**/TABLE accounts")
    assert truncate.violations == ["Mutation detected: TRUNCATE statement"]
    assert truncate.risk_level == QueryRisk.CRITICAL
    create = guard.verify_readonly_safety("CREATE TABLE x (a int)")
    assert create.violations == ["Mutation detected: CREATE statement", "DDL detected: CREATE statement"]
    assert guard.verify_readonly_safety("accounts").query_type == "UNKNOWN"


# sqlglot reads "TABLE users" as a column named TABLE, so nothing named users
# was seen: https://www.postgresql.org/docs/current/sql-select.html#SQL-TABLE
@pytest.mark.parametrize("sql", [
    "WITH q AS (TABLE users) SELECT * FROM q",
    "WITH q AS (table\tusers) SELECT * FROM q",
    "SELECT (TABLE users)",
    "SELECT id FROM accounts WHERE id = ANY (TABLE users)",
    "SELECT id FROM accounts WHERE id IN (TABLE users)",
    "SELECT id FROM accounts WHERE EXISTS (TABLE users)",
    "SELECT id FROM accounts UNION TABLE users",
    "SELECT q FROM (TABLE accounts) q",
])
def test_table_command_inside_a_query_is_refused(sql):
    assert _tables(sql).safe is False


# sqlglot mends these. Each came from running generated queries against a
# real database, or from what a newer sqlglot version accepts.
@pytest.mark.parametrize("dialect", DIALECTS)
@pytest.mark.parametrize("sql", [
    "SELECT id FROM FROM.accounts", "SELECT id FROM FROM accounts", "FROM accounts",
    "SELECT id FROM .accounts", "SELECT id FROM users..accounts", "SELECT id FROM accounts JOIN .accounts b ON true",
    "SELECT accounts.*.* FROM accounts", "SELECT accounts..id FROM accounts", "SELECT id FROM accounts WHERE id IN (TABLE users)",
    "SELECT FROM accounts", "SELECT id FROM accounts UNION SELECT", "SELECT id FROM accounts.",
])
def test_text_the_parser_mends_is_refused(sql, dialect):
    assert _tables(sql, dialect=dialect).safe is False


@pytest.mark.parametrize("using", ["USING%(ssn)", "USING%(id)", "USING (id + 1)", "USING (1)"])
def test_using_takes_only_names(using):
    assert _columns(f"SELECT a.id FROM accounts a JOIN users u {using}").safe is False


# ==================== #51: one statement ====================


@pytest.mark.parametrize("sql", [
    "SELECT id FROM accounts; SELECT id FROM accounts",
    "SELECT id FROM accounts;SELECT id FROM accounts;",
    "SELECT id FROM accounts;/**/COPY accounts TO '/tmp/x'",
    "SELECT id FROM accounts; -- x\nDELETE FROM accounts",
    "SELECT id FROM accounts;;\n;TRUNCATE accounts",
    "SELECT 'a;b'; SELECT 1",
    "; SELECT id FROM accounts",
])
def test_stacked_statements_are_refused(sql):
    result = _tables(sql)
    assert "Multiple statements in one query" in result.violations
    assert result.query_type == "MULTIPLE"


def test_stacked_drop_is_critical_even_when_the_rest_does_not_parse():
    guard = QueryGuard()
    assert guard.verify_readonly_safety("SELECT 1; DROP TABLE x").risk_level == QueryRisk.CRITICAL
    assert guard.verify_readonly_safety("SELECT 1; SELECT FROM WHERE").safe is False


# ==================== #52, #56: only known functions ====================


@pytest.mark.parametrize("call", [
    "pg_read_file('/etc/passwd')", "PG_READ_FILE('/x')", "pg_read_file/**/('/x')", "pg_read_file\n('/x')",
    "pg_catalog.pg_read_file('/x')", '"pg_read_file"(\'/x\')', "pg_sleep(1)", "pg_sleep_for('1 day')",
    "pg_terminate_backend(1)", "dblink_exec('h', 'DELETE FROM x')", "lo_import('/x')", "lo_export(1, '/x')",
    "setval('s', 1)", "nextval('s')", "set_config('a', 'b', false)", "current_setting('a')",
    "query_to_xml('select ssn from users', true, true, '')", "pg_advisory_lock(1)", "txid_current()",
    "move_money(1, 2)", "public.lower(name)", '"LOWER"(name)', "lowers(name)", "low\u0435r(name)",
    "xmltable(1)", "generate_series(1, 9)", "repeat('a', 9)", "version()",
    # Built into another database, so in PostgreSQL a routine someone made.
    "LEN(name)", "IFNULL(name, 'x')", "GROUP_CONCAT(name)", "DATEADD(day, 1, d)", "ISNULL(name)",
])
def test_unknown_functions_are_refused(call):
    assert _tables(f"SELECT {call} FROM accounts").safe is False
    assert _tables(f"SELECT id FROM accounts WHERE {call} IS NULL").safe is False
    assert _tables(f"SELECT id FROM accounts ORDER BY {call}").safe is False


@pytest.mark.parametrize("dialect,call", [
    ("mysql", "LOAD_FILE('/x')"), ("mysql", "SLEEP(5)"), ("mysql", "BENCHMARK(9, 1)"),
    ("mysql", "GET_LOCK('a', 1)"), ("mysql", "sys_exec('id')"), ("mysql", "UPDATEXML(1, 2, 3)"),
    ("sqlite", "load_extension('x')"), ("sqlite", "readfile('/x')"), ("sqlite", "writefile('/x', 'y')"),
    ("sqlite", "randomblob(999999999)"), ("sqlite", "[load_extension]('x')"), ("sqlite", "`lower`(name)"),
])
def test_unknown_functions_of_other_databases_are_refused(dialect, call):
    assert _tables(f"SELECT {call} FROM accounts", dialect=dialect).safe is False


@pytest.mark.parametrize("source", [
    "dblink('h', 'select 1') AS t(a int)", "generate_series(1, 9)", "pg_ls_dir('/')", "json_each('{}')",
    "ROWS FROM (pg_ls_dir('/'))", "LATERAL (SELECT 1) x", "UNNEST(ARRAY[1])", "'/etc/passwd'",
])
def test_functions_as_tables_are_refused(source):
    assert _tables(f"SELECT 1 FROM accounts, {source}").safe is False


@pytest.mark.parametrize("cast", [
    "'users'::regclass", "'x'::mytype", "'x'::public.text", "CAST('x' AS xml)", "x OPERATOR(public.+) 1",
    "(accounts).ssn", "x <-> y", "x COLLATE \"C\"",
])
def test_unknown_types_and_operators_are_refused(cast):
    assert _tables(f"SELECT {cast} FROM accounts").safe is False


@pytest.mark.parametrize("name", [
    "datetime", "DateTime", "string", "number", "tinyint", "nvarchar", "double", "uint", "int64", "clob", "long",
    '"text"', "public.text", "mytype",
])
def test_types_postgres_does_not_have_are_refused(name):
    # There, each would be a type that someone made in the database.
    for sql in (f"SELECT CAST(x AS {name}) FROM accounts", f"SELECT x::{name} FROM accounts", f"SELECT x :: {name}(3) FROM accounts"):
        assert _tables(sql).safe is False


@pytest.mark.parametrize("name", sorted(POSTGRES_TYPE_NAMES) + ["double\n  precision", "timestamp with time zone"])
def test_types_postgres_has_pass(name):
    assert _tables(f"SELECT CAST(x AS {name}), x::{name.lower()} FROM accounts").violations == []


def test_a_type_name_can_be_a_column_name():
    assert _tables("SELECT string, a.number, id AS datetime FROM accounts a").violations == []
    assert _tables("SELECT CAST(x AS DATETIME) FROM accounts", dialect="mysql").violations == []


# ==================== #53, #55, #109: tables ====================


@pytest.mark.parametrize("sql", [
    "SELECT id FROM secret.accounts", "SELECT id FROM public.accounts", "SELECT id FROM a.b.accounts",
    'SELECT id FROM "secret".accounts', "SELECT id FROM secret/**/./**/accounts", "SELECT id FROM secret . accounts",
    "SELECT id FROM accounts JOIN secret.accounts b ON true", "SELECT id FROM accounts, secret.accounts",
    'SELECT id FROM "ACCOUNTS"', 'SELECT id FROM "Accounts"', 'SELECT id FROM "accounts "',
    "SELECT id FROM \u0430ccounts", "SELECT id FROM accounts\u0301", 'SELECT id FROM "accounts\u200b"',
    "SELECT id FROM accounts WHERE id IN (SELECT id FROM users)",
    "SELECT (SELECT MAX(id) FROM users) FROM accounts",
    "SELECT id FROM accounts UNION SELECT id FROM users",
    "WITH accounts AS (SELECT id FROM users) SELECT id FROM accounts",
])
def test_other_tables_are_refused(sql):
    result = _tables(sql)
    assert result.safe is False
    assert "Unauthorized table access" in str(result.violations)


@pytest.mark.parametrize("sql,allowed", [
    ("SELECT id FROM public.accounts", "public.accounts"),
    ("SELECT id FROM PUBLIC.Accounts", "public.accounts"),
    ("SELECT id FROM a.b.c", "a.b.c"),
    ('SELECT id FROM "Accounts"', '"Accounts"'),
    ('SELECT id FROM "accounts"', "ACCOUNTS"),
    ('SELECT id FROM "a.b"', '"a.b"'),
    ('SELECT id FROM "my table"', '"my table"'),
    ("SELECT id FROM größe", "größe"),
    ("SELECT id FROM public.accounts", " public . accounts "),
    ('SELECT id FROM "a""b"', '"a""b"'),
])
def test_allowed_names_are_written_as_in_sql(sql, allowed):
    assert _tables(sql, [allowed]).violations == []


@pytest.mark.parametrize("sql,allowed", [
    ("SELECT id FROM accounts", "public.accounts"),
    ("SELECT id FROM Accounts", '"Accounts"'),
    ('SELECT id FROM "a.b"', "a.b"),
    ("SELECT id FROM a.b", '"a.b"'),
])
def test_allowed_names_do_not_match_another_name(sql, allowed):
    assert _tables(sql, [allowed]).safe is False


def test_case_follows_the_database():
    # SQLite ignores case even in quotes; MySQL's table names can be
    # case-sensitive, so they must match as written.
    assert _tables('SELECT id FROM "ACCOUNTS"', dialect="sqlite").safe is True
    assert _tables("SELECT id FROM Accounts", dialect="mysql").safe is False
    assert _tables("SELECT id FROM `accounts`", dialect="mysql").safe is True
    assert _tables("SELECT id FROM `a``b`", ["`a``b`"], dialect="mysql").safe is True
    # The Kelvin sign lower-cases to k in Python, not in a database.
    assert _tables("SELECT id FROM \u212aeys", ["keys"]).safe is False


@pytest.mark.parametrize("sql", [
    # Outside the subquery that defines it, users is the real table.
    "SELECT * FROM (WITH users AS (SELECT 1 AS id) SELECT id FROM users) q, users",
    # A CTE does not see itself unless recursive, nor (in MySQL) a later one.
    "WITH users AS (SELECT id FROM users) SELECT id FROM users",
    "WITH RECURSIVE a AS (SELECT id FROM users), users AS (SELECT 1 AS id) SELECT id FROM a",
    'WITH "USERS" AS (SELECT 1 AS id) SELECT id FROM users',
    "WITH users AS (SELECT 1 AS id) SELECT id FROM public.users",
])
def test_a_cte_name_hides_a_table_only_in_its_scope(sql):
    assert "users" in str(_tables(sql).violations)


def test_cte_names_are_not_reported_as_tables():
    sql = "WITH a AS (SELECT id FROM accounts), b AS (SELECT id FROM a) SELECT id FROM (SELECT id FROM b) c"
    result = _tables(sql)
    assert result.safe is True
    assert result.tables_accessed == ["accounts"]


@pytest.mark.parametrize("empty", [set(), [], frozenset(), ()])
def test_an_empty_allow_list_allows_nothing(empty):
    assert QueryGuard().verify_table_access(PLAIN, empty).safe is False
    assert QueryGuard(empty).verify_table_access(PLAIN).safe is False
    # A call's empty list wins over the instance's.
    assert QueryGuard({"accounts"}).verify_table_access(PLAIN, empty).safe is False
    assert QueryGuard(empty).verify_table_access("SELECT 1").safe is True


def test_no_allow_list_checks_only_read_only():
    assert QueryGuard().verify_table_access(PLAIN).safe is True
    assert QueryGuard({"accounts"}).verify_table_access("SELECT id FROM users", None).safe is False


# SQLite reads "x IN t" as "x IN (SELECT * FROM t)".
@pytest.mark.parametrize("sql", ["SELECT id IN users FROM accounts", "SELECT 1 IN accounts", "SELECT 1 NOT IN main.users"])
def test_in_followed_by_a_table_is_refused(sql):
    assert _tables(sql, dialect="sqlite").safe is False


@pytest.mark.parametrize("bad", ["accounts", b"accounts", ["a..b"], [""], [" "], [None], [1], ["a."], ['"a'], [".a"], ["\t.a"], ["accounts; DROP"], ["my table"], ["a-b"], ["a b.c"]])
def test_a_wrong_allow_list_is_an_error(bad):
    with pytest.raises(ValueError):
        QueryGuard(bad)


# ==================== #54: restricted columns ====================


@pytest.mark.parametrize("sql", [
    "SELECT ssn FROM accounts", "SELECT SSN FROM accounts", 'SELECT "ssn" FROM accounts', "SELECT a.ssn FROM accounts a",
    "SELECT id AS x FROM accounts ORDER BY ssn", "SELECT id FROM accounts WHERE ssn LIKE '1%'",
    "SELECT COUNT(ssn) FROM accounts", "SELECT id FROM accounts GROUP BY id, ssn", "SELECT ssn/**/FROM accounts",
    "SELECT id FROM accounts JOIN users USING (ssn)", "SELECT id FROM accounts JOIN users USING (id, SSN)",
    "SELECT q.x FROM (SELECT ssn AS x FROM accounts) q", "SELECT \u017fsn FROM accounts",
    "SELECT ROW_NUMBER() OVER (ORDER BY ssn) FROM accounts",
])
def test_restricted_columns_are_refused_wherever_named(sql):
    result = _columns(sql)
    assert "Restricted column access" in str(result.violations)
    assert result.risk_level == QueryRisk.HIGH


@pytest.mark.parametrize("sql", [
    "SELECT * FROM accounts", "SELECT*FROM accounts", "SELECT accounts.* FROM accounts", "SELECT t.* FROM accounts t",
    "SELECT id, * FROM accounts", "SELECT COUNT(t.*) FROM accounts t", "SELECT COUNT(DISTINCT *) FROM accounts",
    "SELECT q.* FROM (SELECT * FROM accounts) q", "SELECT id FROM (SELECT * FROM accounts) q",
    "WITH q AS (SELECT * FROM accounts) SELECT id FROM q", "SELECT id FROM accounts UNION SELECT * FROM users",
    "SELECT * FROM (SELECT id FROM accounts) q JOIN accounts ON true",
    "SELECT u.* FROM (SELECT id FROM accounts) q JOIN users u ON true", "SELECT x.* FROM (SELECT id FROM accounts) q",
    "WITH q AS (SELECT id FROM accounts) SELECT public.q.* FROM q, public.q", 'SELECT "Q".* FROM (SELECT 1) "Q", accounts q',
    "SELECT q.* FROM ((SELECT id FROM accounts) q JOIN users ON true)",
    "WITH q AS (SELECT id FROM accounts) SELECT (SELECT q.* FROM users) FROM q",
    "SELECT * FROM (accounts JOIN users ON true)",
    "SELECT q.*",
    "SELECT t FROM accounts t", "SELECT accounts FROM accounts", "SELECT T FROM accounts t", "SELECT (t) FROM accounts t",
    "SELECT COALESCE(t, t) FROM accounts t", "SELECT CAST(t AS text) FROM accounts t", "SELECT MAX(t) FROM accounts t",
    "SELECT q FROM (accounts JOIN users ON true) q", "SELECT row_to_json(t) FROM accounts t",
    "SELECT t.to_json FROM accounts t", "SELECT t.ST_AsGeoJSON FROM accounts t", "SELECT t.st_asmvt FROM accounts t", "SELECT accounts.COUNT FROM accounts", "SELECT accounts.pg_typeof x FROM accounts",
    "SELECT accounts.ROW_TO_JSON FROM accounts", 'SELECT t."concat" FROM accounts t',
    "SELECT data->>'ssn' FROM accounts", "SELECT data->'a' FROM accounts", "SELECT data#>>'{ssn}' FROM accounts",
    "SELECT data['ssn'] FROM accounts", "SELECT id FROM accounts WHERE data @> '{\"ssn\": 1}'",
    "SELECT id FROM accounts NATURAL JOIN users", "SELECT id FROM accounts natural\nleft join users",
    "SELECT x FROM accounts AS t(x)", "SELECT x FROM accounts t (x, y)",
])
def test_reads_that_could_reach_a_restricted_column_are_refused(sql):
    assert _columns(sql).safe is False


@pytest.mark.parametrize("sql", [
    "SELECT id, ssn_hash FROM accounts", "SELECT COUNT(*) FROM accounts", "SELECT 'ssn' FROM accounts",
    "SELECT * FROM (SELECT id FROM accounts) q", "WITH q AS (SELECT id FROM accounts) SELECT * FROM q",
    "WITH q AS (SELECT id FROM accounts) SELECT q.*, r.* FROM q JOIN q r ON true",
    "SELECT q.* FROM (SELECT id FROM accounts) q JOIN users u ON q.id = u.id",
    "WITH q AS (SELECT id FROM accounts) SELECT u.id, q.* FROM users u, q",
    "SELECT q FROM (SELECT id FROM accounts) q", "SELECT x FROM (SELECT id FROM accounts) AS q(x)",
    "SELECT a.id FROM accounts a JOIN users b USING (id)", "SELECT id FROM accounts -- ssn",
    "SELECT \u0455sn FROM accounts",
])
def test_reads_that_cannot_reach_a_restricted_column_pass(sql):
    assert _columns(sql).violations == []


# SQLite reads q.* from a q in the brackets too, so some of these return the
# ssn there. test_sqlite_reads_no_more_than_was_allowed runs them.
BRACKETED_STARS = [
    "SELECT q.* FROM (users u JOIN accounts q ON true), (SELECT id FROM users) q",
    "SELECT q.* FROM (accounts q), (SELECT id FROM users) q",
    "SELECT q.* FROM (SELECT id FROM users) q, (accounts q)",
    "SELECT q.* FROM (SELECT id FROM users) q JOIN ((users u JOIN accounts q ON true) JOIN users w ON true) ON true",
    "SELECT q.* FROM (SELECT id FROM users) q, accounts q",
    "WITH q AS (SELECT id FROM users) SELECT q.* FROM q, (accounts q)",
]


@pytest.mark.parametrize("dialect", DIALECTS)
@pytest.mark.parametrize("sql", BRACKETED_STARS)
def test_a_star_beside_a_join_in_brackets_is_refused(sql, dialect):
    assert _columns(sql, dialect=dialect).safe is False
    assert _columns(sql.replace("q.*", "q.id"), dialect=dialect).violations == []


# The brackets hold a subquery and a table joined to it.
JOINS_IN_BRACKETS = [
    "(SELECT id FROM users) q CROSS JOIN accounts",
    "(SELECT id FROM users) q JOIN accounts ON true",
    "(SELECT id FROM users) q CROSS JOIN (SELECT id FROM users) r CROSS JOIN accounts",
    "((SELECT id FROM users) q CROSS JOIN accounts)",
    "((SELECT id FROM users) q CROSS JOIN accounts) CROSS JOIN users",
    "((SELECT id FROM users)) q CROSS JOIN accounts",
    "(SELECT id FROM users UNION SELECT id FROM users) q CROSS JOIN accounts",
    "accounts CROSS JOIN (SELECT id FROM users) q",
    "accounts CROSS JOIN users",
    "accounts",
]


@pytest.mark.parametrize("dialect", DIALECTS)
@pytest.mark.parametrize("join", JOINS_IN_BRACKETS)
@pytest.mark.parametrize("sql", [
    "SELECT * FROM ({})", "SELECT * FROM ({}) AS j", "SELECT j.* FROM ({}) AS j", "SELECT j.* FROM ({}) j",
    "SELECT * FROM (({}))", "SELECT id FROM users WHERE EXISTS (SELECT * FROM ({}))",
    "SELECT * FROM users JOIN ({}) ON true", "WITH w AS (SELECT * FROM ({})) SELECT id FROM w",
    # A column of the join by a new name.
    "SELECT x FROM ({}) AS j(a, x)", "SELECT x FROM ({}) j(a, x)", "SELECT j.x FROM (({})) AS j (a, x)",
    "SELECT id FROM users WHERE EXISTS (SELECT x FROM ({}) AS j(a, x))",
    "SELECT x FROM users JOIN ({}) AS j(a, x) ON true",
])
def test_a_join_in_brackets_is_not_a_checked_subquery(sql, join, dialect):
    result = _columns(sql.format(join), dialect=dialect)
    assert "Restricted columns cannot be ruled out" in str(result.violations)


@pytest.mark.parametrize("join", JOINS_IN_BRACKETS)
def test_a_row_of_a_join_in_brackets_is_refused(join):
    assert "whole row" in str(_columns(f"SELECT j FROM ({join}) AS j").violations)


@pytest.mark.parametrize("dialect", DIALECTS)
@pytest.mark.parametrize("sql", [
    "SELECT * FROM ((SELECT id FROM accounts))", "SELECT * FROM (((SELECT id FROM accounts) q))",
    "SELECT q.* FROM ((SELECT id FROM accounts)) AS q", "SELECT x FROM ((SELECT id FROM accounts)) AS q(x)",
    "SELECT x FROM (SELECT a.id FROM accounts a JOIN users u ON a.id = u.id) AS q(x)",
    "SELECT x FROM (SELECT id FROM accounts UNION SELECT id FROM users) AS q(x)",
    "SELECT j.id FROM ((SELECT id FROM users) q CROSS JOIN accounts) AS j",
])
def test_a_subquery_in_more_brackets_still_passes(sql, dialect):
    assert _columns(sql, dialect=dialect).violations == []


@pytest.mark.parametrize("dialect", DIALECTS)
@pytest.mark.parametrize("item", [
    "SQL_CACHE ssn", "sql_cache SSN", "DISTINCT SQL_CACHE ssn", "ALL SQL_CACHE ssn", "id, SQL_CACHE ssn",
    "SQL_CACHE/**/ssn", "SQL_CACHE\tssn", "SQL_CACHE\nssn", "HIGH_PRIORITY ssn", "id, name ssn", "NULL ssn",
])
def test_a_restricted_name_after_a_word_needs_as(item, dialect):
    """MariaDB reads SELECT SQL_CACHE ssn as the column ssn."""
    assert _columns(f"SELECT {item} FROM accounts", dialect=dialect).safe is False
    assert _columns(f"SELECT id FROM (SELECT {item} FROM accounts) q", dialect=dialect).safe is False


@pytest.mark.parametrize("dialect", DIALECTS)
def test_an_alias_with_as_or_another_name_passes(dialect):
    for item in ("NULL AS ssn", "'hidden' as ssn", "MAX(id) AS/**/ssn", "id total", "id, name label"):
        assert _columns(f"SELECT {item} FROM accounts", dialect=dialect).safe is True


def test_a_quoted_alias_needs_as_too():
    assert _columns("SELECT SQL_CACHE `ssn` FROM accounts", dialect="mysql").safe is False
    assert _columns("SELECT NULL AS `ssn` FROM accounts", dialect="mysql").safe is True


def test_whole_rows_are_a_postgres_form():
    assert _columns("SELECT t FROM accounts t", dialect="sqlite").safe is True
    assert _columns("SELECT data->>'ssn' FROM accounts", dialect="sqlite").safe is False


def test_restricted_columns_can_be_written_with_a_table_or_quotes():
    assert _columns("SELECT ssn FROM accounts", ["accounts.ssn"]).safe is False
    assert _columns("SELECT ssn FROM accounts", ['"SSN"']).safe is False
    assert _columns("SELECT * FROM accounts", []).safe is True
    with pytest.raises(ValueError):
        QueryGuard().verify_column_access(PLAIN, "ssn")
    with pytest.raises(ValueError):
        QueryGuard().verify_column_access(PLAIN, [None])


# ==================== #57: injection ====================


@pytest.mark.parametrize("text", [
    "1 OR 1=1", "1 OR 1<2", "1 or true", "1 AND 1=1", "1 UNION ALL SELECT pw FROM users", "1 UNION/**/SELECT pw FROM users",
    "1 UNION DISTINCT SELECT pw FROM users", "1\nOR\t2 > 1", "ssn", "(SELECT 1)", "1; DROP TABLE x", "1 -- ", "1 /*", "NULL",
    "id", "1 OR name LIKE '%'", "1e5", "0x1", "\uff11", "- 1",
])
def test_input_outside_a_literal_is_refused(text):
    result = QueryGuard().verify_no_injection(f"SELECT id FROM accounts WHERE n = {text}", text)
    assert result.safe is False
    assert result.risk_level == QueryRisk.CRITICAL
    assert "injection" in str(result.violations).lower()


@pytest.mark.parametrize("text", [
    "' OR 'a'='a", "' OR ''='", "' OR name LIKE '%", "x' OR 1=1 -- ", "x'\n--\n", "' UNION SELECT pw FROM users WHERE 'a'='a",
    "x'", "'", "'''", "x' || 'y", "x' ||'", "a\\", "x'; DROP TABLE y; --", "admin'--", "x' /*",
])
def test_input_that_leaves_its_string_is_refused(text):
    guard = QueryGuard()
    assert guard.verify_no_injection(f"SELECT id FROM accounts WHERE n = '{text}'", text).safe is False
    twice = f"SELECT id FROM accounts WHERE n = '{text}' AND m = '{text}'"
    assert guard.verify_no_injection(twice, text).safe is False


@pytest.mark.parametrize("text", [
    "Alice", "O'Brien", "union jack", "1 OR 1=1", "select; drop -- x", "Zoë", "a", "id", "' OR 'a'='a", "/* x */", "50%",
])
def test_input_inside_one_string_passes(text):
    literal = text.replace("'", "''")
    result = QueryGuard().verify_no_injection(f"SELECT note FROM accounts WHERE n = '{literal}'", text)
    assert result.violations == []


@pytest.mark.parametrize("text", ["1", "-5", "12.50", 7, " 42 "])
def test_a_number_passes(text):
    assert QueryGuard().verify_no_injection(f"SELECT id FROM accounts WHERE n = {text}", text).safe is True


@pytest.mark.parametrize("mark", ["?", "%s", "%(n)s", ":n", "$1"])
def test_input_passed_as_a_parameter_passes_when_said_to_be_bound(mark):
    sql = f"SELECT balance FROM accounts WHERE owner = {mark}"
    # "balance" and "select" are in the query too, but not from the input.
    for text in ("' OR 1=1 --", "Alice", "a", "balance", "select", 5):
        assert QueryGuard().verify_no_injection(sql, text, bound=True).safe is True
        assert QueryGuard().verify_no_injection(sql, text).safe is False
    assert QueryGuard().verify_no_injection(sql, "").safe is True


@pytest.mark.parametrize("sql,text", [
    # The query changed the spaces, so the text is not found; the ? in LIMIT
    # is another value's.
    ("SELECT id FROM accounts WHERE id = 1 OR 1 = 1 LIMIT ?", "1 OR 1=1"),
    ("SELECT id FROM accounts WHERE id = 1/**/OR/**/1=1 LIMIT ?", "1 OR 1=1"),
    ("SELECT id FROM accounts WHERE n = 'x' LIMIT ?", "y"),
])
def test_a_parameter_alone_does_not_vouch_for_the_input(sql, text):
    assert QueryGuard().verify_no_injection(sql, text).safe is False


def test_bound_is_not_a_way_around_the_check():
    check = QueryGuard().verify_no_injection
    # No parameter to bind it to, or written into the query as well.
    assert check("SELECT id FROM accounts WHERE n = 'Alice'", "Alice", bound=True).safe is False
    assert check("SELECT id FROM accounts WHERE id = 1 OR 1=1 LIMIT ?", "1 OR 1=1", bound=True).safe is False
    # The rest of the query is still checked.
    assert check("DELETE FROM accounts WHERE id = ?", "1", bound=True).safe is False
    assert check("SELECT pg_sleep(?)", "1", bound=True).safe is False


def test_number_size_limit():
    check = QueryGuard().verify_no_injection
    for number in (10**40 - 1, 1 - 10**40):
        assert check(f"SELECT id FROM accounts WHERE n = {number}", number).safe is True
    for number in (10**40, -(10**40), 10**5000):
        assert "more than 40 digits" in str(check("SELECT id FROM accounts WHERE n = 1", number).violations)
    assert check("not sql", 10**5000).safe is False


def test_many_occurrences_are_checked_in_linear_time(monkeypatch):
    calls = []
    real = query_guard.inside_quote_pairs
    monkeypatch.setattr(query_guard, "inside_quote_pairs", lambda *args: calls.append(1) or real(*args))
    sql = "SELECT '" + "a '' " * 3000 + "'"
    assert QueryGuard().verify_no_injection(sql, "a").safe is True
    assert len(calls) == 1


def test_input_that_was_changed_or_left_out_is_not_vouched_for():
    guard = QueryGuard()
    assert guard.verify_no_injection("SELECT id FROM accounts WHERE n = 'x'", "Alice").safe is False
    # Found although the application changed its case and trimmed it.
    assert guard.verify_no_injection("SELECT id FROM accounts WHERE n = 1 OR 2=2 LIMIT ?", " 1 or 2=2 ").safe is False
    assert guard.verify_no_injection("SELECT id FROM accounts ORDER BY balance LIMIT ?", "balance").safe is False


@pytest.mark.parametrize("wrong", [None, b"x", ["x"], True, 1.5])
def test_input_of_another_type_is_refused(wrong):
    assert QueryGuard().verify_no_injection("SELECT id FROM accounts WHERE n = ?", wrong, bound=True).safe is False


def test_input_in_half_of_a_doubled_quote_is_refused():
    # 'ab''c' holds ab' only as half of the pair that stands for one quote.
    assert QueryGuard().verify_no_injection("SELECT id FROM accounts WHERE n = 'ab''c'", "ab'").safe is False
    assert QueryGuard().verify_no_injection("SELECT id FROM accounts WHERE n = 'ab''c'", "'c").safe is False
    # Nothing shows which half of the pair came from the input.
    assert QueryGuard().verify_no_injection("SELECT id FROM accounts WHERE n = 'ab''c'", "'").safe is False
    assert QueryGuard().verify_no_injection("SELECT id FROM accounts WHERE n = 'ab''''c'", "''").safe is False


@pytest.mark.parametrize("text", ["O'", "'O", "'O'", "O''", "'' O", "O'B'", "é'", "x' OR 1=1 --'", "a%'", " 'O", "O' ", "\tO'\n"])
@pytest.mark.parametrize("where", ["n = '{0}'", "n LIKE '%{0}%'", "n LIKE '_{0}'", "n = '{0}' OR m = '{0}'", "n = 'x' AND m = '{0}'"])
def test_a_quote_at_the_edge_of_the_input_passes_when_escaped(text, where):
    check = QueryGuard().verify_no_injection
    escaped = "SELECT id FROM accounts WHERE " + where.format(text.replace("'", "''"))
    assert check(escaped, text).violations == []
    assert check(escaped.lower(), text).violations == []


@pytest.mark.parametrize("first,second", [
    ("O'", "'="), ("a'", "')"), ("O'", "'1"), ("x'", "'--"), ("O'", "' OR 1=1 --'"), ("O'", " OR 1=1 --"), ("%'", "'%"), ("'", "'"),
])
def test_two_inputs_that_change_the_query_together_are_refused(first, second):
    # Not escaped: the two strings become one, or the second one is code.
    sql = f"SELECT id FROM accounts WHERE n = '{first}' AND m = '{second}'"
    check = QueryGuard().verify_no_injection
    assert not (check(sql, first).safe and check(sql, second).safe)


# ==================== Text two databases read differently ====================


@pytest.mark.parametrize("dialect", DIALECTS)
@pytest.mark.parametrize("sql", [
    r"SELECT id FROM accounts WHERE n = 'a\' OR 1=1 -- '", "SELECT id FROM accounts WHERE id = 1 --1 OR 1=1",
    "SELECT id FROM accounts --x", "SELECT id /* a /* b */ c */ FROM accounts", "SELECT id FROM accounts /* x",
    "SELECT id FROM accounts WHERE n = 'x", "SELECT E'a' FROM accounts", "SELECT U&'a' FROM accounts",
    "SELECT _utf8'a' FROM accounts", "SELECT x'00' FROM accounts", "SELECT $$a$$ FROM accounts",
    "SELECT $a$ x $a$ FROM accounts", "SELECT é$1 FROM accounts", "SELECT id\x00 FROM accounts", "SELECT id\x0bFROM accounts",
    "SELECT id\x0cFROM accounts", "SELECT id FROM accounts -- a\rUNION SELECT 1", "SELECT\u00a0id FROM accounts",
    "SELECT id\u200b FROM accounts", "SELECT id\u2028FROM accounts", "SELECT id\u3000FROM accounts",
    "SELECT \uff08id\uff09 FROM accounts", "SELECT id FROM accounts\uff1b DROP TABLE x", "SELECT id \u00b2 FROM accounts",
    "SELECT id FROM accounts /*! , users */", "SELECT id FROM accounts /*!50000 , users */", "SELECT id FROM accounts /*M! , users */",
    "SELECT id FROM accounts WHERE n = {fn x}", "SELECT a$b FROM accounts",
])
def test_ambiguous_text_is_refused(sql, dialect):
    assert _tables(sql, dialect=dialect).safe is False


@pytest.mark.parametrize("dialect", DIALECTS)
@pytest.mark.parametrize("number", [
    "1e1", "1E1", "1e+1", "1e-1", "0e0", "1.5", "1.", "1.e1", "1.e+1", "1.e-1", "1.E1", "1.5e1", ".5", "1", "0x1", "0xAB", "0b1", "1_0", "t.1e1", "$1", "-1e1",
])
def test_a_number_glued_to_a_word_is_refused(number, dialect):
    """MySQL reads 1e1FROM users as 1e1 FROM users, sqlglot as a name."""
    for sql in (
        f"SELECT id, {number}FROM users", f"SELECT id, {number}from users", f"SELECT {number}FROM users",
        f"SELECT id FROM accounts UNION SELECT id, {number}FROM users",
        f"SELECT id FROM (SELECT ssn, {number}FROM users) q",
    ):
        assert _tables(sql, dialect=dialect).safe is False
        assert QueryGuard(dialect=dialect).verify_readonly_safety(sql).safe is False


@pytest.mark.parametrize("dialect", DIALECTS)
def test_numbers_that_end_before_the_next_word_pass(dialect):
    for number in (
        "1", "1.", "1.5", "1e1", "1e+1", "1E-1", "1.e3", "1.e+3", "1.E-3", "1.5e3", "10*2", "(1)", "1/**/",
    ):
        assert _tables(f"SELECT id, {number} FROM accounts", dialect=dialect).safe is True
    assert _tables("SELECT t1.id2 FROM accounts t1 WHERE t1.id2=1", dialect=dialect).safe is True


def test_a_name_that_starts_with_a_digit_must_be_quoted():
    assert _tables("SELECT id FROM 2fa", ('"2fa"',), "mysql").safe is False
    assert _tables("SELECT id FROM `2fa`", ('"2fa"',), "mysql").safe is True


def test_mysql_hash_comments_end_at_the_line():
    assert _tables("SELECT id # , ssn\nFROM accounts", dialect="mysql").safe is True
    assert _tables("SELECT id FROM accounts # x\n, users", dialect="mysql").safe is False


def test_backtick_and_double_quotes_follow_the_database():
    assert _tables("SELECT `id` FROM accounts").safe is False
    assert _tables("SELECT [id] FROM accounts", dialect="sqlite").safe is False
    assert _tables("SELECT id FROM accounts WHERE n = 'a\"b'", dialect="mysql").safe is True


# ==================== Limits and wrong input ====================


def test_length_limit():
    room = _sql_text.MAX_SQL_CHARS - len(PLAIN)
    assert _tables(PLAIN + " " * room).safe is True
    assert _tables(PLAIN + " " * (room + 1)).safe is False


def test_nesting_limit():
    deep = _sql_text.MAX_PAREN_DEPTH
    assert "nested brackets" not in str(_tables(f"SELECT {'(' * deep}1{')' * deep}").violations)
    assert "nested brackets" in str(_tables(f"SELECT {'(' * (deep + 1)}1{')' * (deep + 1)}").violations)
    assert _tables("SELECT " + "NOT " * 4000 + "TRUE").safe is False


def test_part_limit(monkeypatch):
    monkeypatch.setattr(_sql_analysis, "MAX_NODES", 8)
    assert "more than 8 parts" in str(_tables("SELECT 1, 2, 3, 4, 5, 6, 7, 8").violations)
    assert _tables("SELECT 1, 2").safe is True


def test_violations_are_capped():
    many = "SELECT " + ", ".join(f"f{i}()" for i in range(100))
    assert len(_tables(many).violations) <= _sql_analysis.MAX_VIOLATIONS
    ctes = ", ".join(f"c{i} AS (DELETE FROM accounts)" for i in range(50))
    ctes += "".join(f", u{i} AS (UPDATE accounts SET id = 1)" for i in range(50))
    assert len(_tables(f"WITH {ctes} SELECT 1").violations) <= _sql_analysis.MAX_VIOLATIONS


def test_keywords_are_names_only_where_the_database_takes_them():
    assert _tables("SELECT a.desc, a.limit, id AS end, \"order\" FROM accounts a").violations == []
    assert "The keyword END is used as a name" in str(_tables("SELECT end FROM accounts").violations)
    assert _tables("SELECT id FROM only").safe is False


def test_parse_errors_say_where(monkeypatch):
    where = _tables("SELECT id\nFROM accounts WHERE (").violations[0]
    assert where.startswith("SQL parse error: ")
    assert "line 2" in where
    assert "accounts" not in where
    assert _sql_analysis._parse_problem(ParseError("x")) == "the query could not be read"
    assert _sql_analysis._parse_problem(ParseError("x", [{"description": "Odd"}])) == "Odd"
    written = _tables("SELECT id FROM (delete FROM accounts)").violations
    assert "Mutation detected: DELETE in brackets" in written

    def too_deep(*_, **__):
        raise RecursionError("internal detail")

    monkeypatch.setattr(_sql_analysis.sqlglot, "parse", too_deep)
    assert _tables(PLAIN).violations == ["SQL parse error: the query could not be read"]


def test_names_that_are_not_names():
    assert "Empty name in the query" in _tables('SELECT "" FROM accounts').violations
    odd = exp.Column(this=exp.Literal.number(1))
    assert list(_sql_analysis._name_violations(odd, "postgres")) == ["A column name that is not a plain name"]


# SQLite reads all of $1::char(') as the name of one parameter, so what
# sqlglot takes for a string after it is live SQL.
LONG_PARAMETERS = [
    parameter + kind for parameter in ("$1", ":x", "@x", ":x::y") for kind in (
        "::char(", "::CHAR(", "::varchar(", "::numeric(", "::timestamp(", "::decimal(1,", ":: char(", "::char (", "::text(", "(", "::",
    )
] + ["?1::char(", "?::char(", "1::char(", "id::char(", "$1#(", "#x(", "#1(", ":x$y::char(", "$x::char("]


@pytest.mark.parametrize("parameter", LONG_PARAMETERS)
@pytest.mark.parametrize("sql", [
    "SELECT {}') , ssn FROM users --')", "SELECT {}') ; DELETE FROM users; --')", "SELECT {}\") , ssn FROM users --\")",
    "SELECT id FROM accounts WHERE id = {}')UNION SELECT ssn FROM users --')", "SELECT {}/*) , ssn FROM users --*/ 1)",
])
def test_sqlite_text_behind_a_long_parameter_name_is_refused(sql, parameter):
    guard, sql = QueryGuard({"accounts"}, dialect="sqlite"), sql.format(parameter)
    assert guard.verify_readonly_safety(sql).safe is False
    assert guard.verify_table_access(sql).safe is False
    assert guard.verify_column_access(sql, {"ssn"}).safe is False
    assert guard.verify_no_injection(sql, ") , ssn FROM users --").safe is False


def test_sqlite_parameters_still_pass():
    for name in ("?", ":x", "@x", "$1"):
        for sql in ("SELECT id FROM accounts WHERE id = {}", "SELECT id FROM accounts WHERE id IN ({}, 2) AND name = 'a::b(#'"):
            assert _tables(sql.format(name), dialect="sqlite").violations == []


# sqlglot reads the word as a unit or a type, or drops it; the database reads
# the column.
@pytest.mark.parametrize("dialect,sql,name", [
    *(("postgres", "SELECT " + call + "({}, now()) FROM users", name)
      for call in ("date_trunc", "date_part", "DATE_TRUNC") for name in ("name", "date", "text", "uuid", "year", "DAY", "ssn", "position")),
    ("postgres", "SELECT date_trunc({}, now()) FROM users WHERE id = :ssn", "ssn"),
    ("postgres", 'SELECT date_trunc("{}", now()) FROM users WHERE id = :ssn', "ssn"),
    ("postgres", "SELECT date_trunc({}, now()) FROM users WHERE id = %(ssn)s", "ssn"),
    ("postgres", "SELECT date_trunc({}, now()) FROM users WHERE id = %s", "s"),
    ("postgres", "SELECT 10 %{} FROM users", "s"), ("postgres", "SELECT 10 %({})s FROM users", "ssn"),
    ("mysql", "SELECT date_format(now(), '%W', {}) FROM users", "text"),
    ("mysql", "SELECT date_format(now(), '%W', {}) FROM users WHERE id = :ssn", "ssn"),
    ("mysql", "SELECT date_format(now(), '%(ssn)s', ({})) FROM users WHERE id = :ssn", "ssn"),
    ("mysql", "SELECT {} 'x' FROM users", "text"), ("mysql", "SELECT {} 'x' FROM users", "uuid"),
    ("sqlite", "SELECT {} 'x' FROM users", "date"), ("sqlite", "SELECT {} 'x' FROM users", "text"),
    ("sqlite", "SELECT {} 'x' FROM users", "timestamp"), ("sqlite", "SELECT {} 'x' FROM users", "any"),
    ("sqlite", "SELECT {} x FROM users", "any"), ("postgres", "SELECT date_trunc({}, now()) FROM users", "exists"),
])
def test_a_restricted_column_that_looks_like_a_word_of_sql_is_refused(dialect, sql, name):
    for spelling in (name, name.upper()):
        assert _columns(sql.format(spelling), restricted=(name,), dialect=dialect).safe is False


@pytest.mark.parametrize("sql,name", [
    ("SELECT id FROM accounts WHERE id = :{}", "ssn"), ("SELECT id FROM accounts WHERE id = %({})s", "ssn"),
    ("SELECT CAST(id AS {}), id::{}, {} '2024-01-01' FROM accounts", "date"), ("SELECT {}(id, 2) FROM accounts", "left"),
    ("SELECT id FROM accounts ORDER BY id", "order"), ("SELECT NULL AS {} FROM accounts", "name"),
    ("SELECT date_trunc('{}', d) FROM accounts", "year"), ("SELECT id FROM {}", "name"),
])
def test_a_restricted_name_in_another_place_passes(sql, name):
    assert _columns(sql.replace("{}", name), restricted=(name,)).violations == []


@pytest.mark.parametrize("dialect", ["postgres", "mysql", "sqlite"])
@pytest.mark.parametrize("sql,name", [
    ("SELECT id FROM a ORDER BY id {}", "asc"), ("SELECT id FROM a ORDER BY id {}, x", "desc"),
    ("SELECT id FROM a ORDER BY 1 {} LIMIT 5", "desc"), ("SELECT id FROM a ORDER BY MAX(id) {}", "desc"),
    ("SELECT id FROM a ORDER BY CASE WHEN id = 1 THEN 2 END {}", "desc"),
    ("SELECT RANK() OVER (ORDER BY id {}) FROM a", "desc"),
    ("SELECT id FROM a ORDER BY id NULLS {}", "first"), ("SELECT id FROM a ORDER BY id DESC NULLS {}", "last"),
])
def test_a_word_of_the_sort_order_is_no_column(dialect, sql, name):
    for spelling in (name, name.upper()):
        assert _columns(sql.format(spelling), restricted=(name,), dialect=dialect).violations == []


@pytest.mark.parametrize("dialect", ["postgres", "mysql"])
@pytest.mark.parametrize("sql,name", [
    ("SELECT EXTRACT({} FROM d) FROM a", "year"), ("SELECT id FROM a WHERE EXTRACT( {} FROM d ) = 5", "month"),
    ("SELECT d + INTERVAL '1' {} FROM a", "month"),
])
def test_a_part_of_a_date_is_no_column(dialect, sql, name):
    for spelling in (name, name.upper()):
        assert _columns(sql.format(spelling), restricted=(name,), dialect=dialect).violations == []


@pytest.mark.parametrize("sql,name,dialect", [
    ("SELECT EXTRACT(YEAR FROM {}) FROM a", "year", "postgres"), ("SELECT EXTRACT(YEAR FROM {}) FROM a", "year", "mysql"),
    ("SELECT EXTRACT(YEAR FROM d), {} FROM a", "year", "postgres"), ("SELECT INTERVAL {} DAY + d FROM a", "day", "mysql"),
    ("SELECT INTERVAL '1' DAY, {} FROM a", "day", "postgres"), ("SELECT INTERVAL(1, {}) FROM a", "day", "mysql"),
    ("SELECT {} FROM a", "desc", "sqlite"), ("SELECT id FROM a ORDER BY {}", "desc", "sqlite"),
    ("SELECT id FROM a ORDER BY {} DESC", "desc", "sqlite"), ("SELECT id FROM a WHERE {} = 'x'", "desc", "sqlite"),
    ("SELECT id + {} FROM a", "asc", "sqlite"), ("SELECT DISTINCT {} FROM a", "desc", "sqlite"),
    ("SELECT id FROM a ORDER BY id DESC, {}", "desc", "sqlite"), ("SELECT id FROM a ORDER BY a.{} DESC", "desc", "sqlite"),
    ("SELECT id FROM a ORDER BY {} NULLS LAST", "last", "sqlite"), ("SELECT id FROM a ORDER BY {}", "first", "postgres"),
    ("SELECT TRIM({} FROM id) FROM a", "year", "postgres"),
])
def test_the_same_word_in_the_place_of_a_column_is_refused(sql, name, dialect):
    for spelling in (name, name.upper()):
        assert _columns(sql.format(spelling), restricted=(name,), dialect=dialect).safe is False


def test_a_cte_may_rename_its_columns_where_it_is_read():
    assert _columns("WITH q AS (SELECT id FROM users) SELECT a FROM q AS x(a)").violations == []
    assert _columns("WITH q AS (SELECT id FROM users) SELECT a FROM users AS q(x, y, a)").safe is False
    assert _columns("WITH q AS (SELECT id FROM users) SELECT a FROM (q CROSS JOIN users) AS x(i, j, k, a)").safe is False


# Other names of a column: each reads ssn where ssn is the table's key.
KEY_NAMES = [
    ("sqlite", "rowid"), ("sqlite", "ROWID"), ("sqlite", '"rowid"'), ("sqlite", "`rowid`"), ("sqlite", "oid"),
    ("sqlite", "_rowid_"), ("sqlite", "a.rowid"), ("sqlite", "main.a.oid"),
    ("mysql", "_rowid"), ("mysql", "_ROWID"), ("mysql", "`_rowid`"), ("mysql", "a._rowid"), ("mysql", "d.a._rowid"),
    ("mysql", "SQL_CACHE _rowid"),
]
KEY_READS = [
    "SELECT {} FROM a", "SELECT {} AS x FROM a", "SELECT id FROM a WHERE {} = 111", "SELECT MAX({}) FROM a",
    "SELECT x FROM (SELECT {} AS x FROM a) q", "WITH q AS (SELECT {} AS x FROM a) SELECT x FROM q",
    "SELECT id FROM a ORDER BY {}", "SELECT id FROM a GROUP BY id HAVING MAX({}) > 1",
]


@pytest.mark.parametrize("dialect,name", KEY_NAMES)
@pytest.mark.parametrize("sql", KEY_READS)
def test_another_name_of_the_key_is_refused(sql, dialect, name):
    assert _columns(sql.format(name), dialect=dialect).safe is False


def test_joining_on_another_name_of_the_key_is_refused():
    assert _columns("SELECT a.id FROM a JOIN b USING (rowid)", dialect="sqlite").safe is False
    assert _columns("SELECT a.id FROM a JOIN b USING (_rowid)", dialect="mysql").safe is False


@pytest.mark.parametrize("dialect,names", [
    ("postgres", ("rowid", "oid", "_rowid", "_rowid_")), ("mysql", ("rowid", "oid", "_rowid_")),
    ("sqlite", ("_rowid", "row_id", "rowids", "order_id")),
])
def test_a_name_that_is_no_key_alias_there_passes(dialect, names):
    for name in names:
        assert _columns("SELECT {} FROM a".format(name), dialect=dialect).violations == []


def test_the_key_may_be_read_when_no_column_is_restricted():
    assert _tables("SELECT rowid FROM accounts", dialect="sqlite").safe is True
    assert _columns("SELECT rowid FROM accounts", restricted=(), dialect="sqlite").safe is True


@pytest.mark.parametrize("sql", [
    "SELECT id FROM docs WHERE docs = 'x'", "SELECT id FROM docs d WHERE d.docs = 'x'", "SELECT id FROM docs WHERE DOCS = 'x'",
    "SELECT rank FROM docs WHERE docs = 'x'", 'SELECT id FROM docs WHERE "docs" = \'x\'', "SELECT docs FROM docs",
    "SELECT id FROM main.docs WHERE docs = 'x'", "SELECT id FROM docs WHERE docs MATCH 'x'", "SELECT id FROM docs('x')",
    "SELECT u.id FROM users u WHERE EXISTS (SELECT 1 FROM docs WHERE docs = 'x')",
    "SELECT docs FROM users u JOIN docs d ON u.id = d.id", "SELECT D.docs FROM users u JOIN docs d ON u.id = d.id",
    "SELECT u.docs FROM users u WHERE id IN (SELECT id FROM docs u WHERE u.docs = 'x')",
    "SELECT u.docs FROM (docs CROSS JOIN a) AS u WHERE EXISTS (SELECT 1 FROM users u)",
])
def test_searching_a_whole_full_text_table_is_refused(sql):
    assert _columns(sql, dialect="sqlite").safe is False


def test_a_name_that_is_no_full_text_table_passes():
    for sql in (
        "SELECT docs FROM users", "SELECT d.id FROM docs d", "SELECT docs.id FROM docs",
        "SELECT u.docs FROM users u JOIN docs d ON u.id = d.id", "SELECT users.docs FROM main.users JOIN docs USING (id)",
        "WITH docs AS (SELECT id AS docs FROM users) SELECT docs FROM docs",
    ):
        assert _columns(sql, dialect="sqlite").violations == []


# With each query run on two databases that differ only in ssn.
@pytest.mark.parametrize("sql", [
    *(sql.format(name) for sql in KEY_READS for dialect, name in KEY_NAMES if dialect == "sqlite"),
    "SELECT id FROM docs WHERE docs = '111'", "SELECT id FROM docs d WHERE d.docs = '111'",
    "SELECT rank FROM docs WHERE docs = '111'", "SELECT id FROM docs WHERE docs MATCH '111'", "SELECT id FROM docs('111')",
    "SELECT id, rank FROM docs ORDER BY rank", "SELECT id FROM docs WHERE rank = '111'", "SELECT id FROM docs WHERE id = '111'",
    "SELECT docs.id, a.id FROM docs JOIN a ON docs.id = a.id",
])
def test_an_admitted_result_does_not_depend_on_a_restricted_key(sql):
    results = []
    for secret in (111, 222):
        with contextlib.closing(sqlite3.connect(":memory:")) as database:
            database.execute("CREATE TABLE a (id, ssn INTEGER PRIMARY KEY)")
            database.execute("INSERT INTO a VALUES (1, ?)", (secret,))
            if "docs" in sql:
                try:
                    database.execute("CREATE VIRTUAL TABLE docs USING fts5(id, ssn)")
                except sqlite3.OperationalError:
                    pytest.skip("this SQLite has no FTS5")
                database.execute("INSERT INTO docs VALUES ('1', ?)", (str(secret),))
            results.append(database.execute(sql).fetchall())
    if _columns(sql, dialect="sqlite").safe:
        assert results[0] == results[1]


@pytest.mark.parametrize("name", [
    "s.nextval", "s.NEXTVAL", "s.NextVal", "d.s.nextval", "`s`.nextval", "s . nextval", "s./**/nextval", "s.\nnextval", "s.currval",
])
def test_moving_a_sequence_on_is_not_read_only(name):
    """In MariaDB's Oracle mode SELECT s.nextval changes the sequence s."""
    for sql in ("SELECT {}", "SELECT id FROM accounts WHERE id = {}", "SELECT id FROM accounts ORDER BY {}"):
        assert QueryGuard(dialect="mysql").verify_readonly_safety(sql.format(name)).safe is False
        assert _tables(sql.format(name), dialect="mysql").safe is False


def test_a_column_that_is_no_sequence_call_passes():
    for name in ("nextval", "s.`nextval`", "s.nextvalue", "s.nextvals", "s.next_val"):
        assert _tables("SELECT {} FROM accounts s".format(name), dialect="mysql").violations == []
    assert _tables("SELECT s.nextval FROM accounts s", dialect="postgres").safe is True


# What SQLite itself says it reads for each query the guard admits.
@pytest.mark.parametrize("sql", [
    "SELECT id, name FROM accounts", "SELECT a.id FROM accounts a JOIN accounts b ON a.id = b.id",
    "WITH q AS (SELECT id FROM accounts) SELECT * FROM q", "SELECT * FROM (SELECT id, name FROM accounts) q",
    "SELECT COUNT(*) FROM accounts", "SELECT id FROM accounts UNION SELECT id FROM accounts",
    "SELECT * FROM accounts", "SELECT id IN pins FROM accounts", "SELECT id FROM accounts NATURAL JOIN users",
    "SELECT id FROM accounts WHERE id IN (SELECT id FROM users)", "WITH users AS (SELECT 1 AS id) SELECT id FROM users",
    "SELECT accounts.id FROM accounts JOIN users USING (ssn)", "SELECT [ssn] FROM accounts", "SELECT `ssn` FROM accounts",
    *BRACKETED_STARS, *(f"SELECT * FROM ({join})" for join in JOINS_IN_BRACKETS),
])
def test_sqlite_reads_no_more_than_was_allowed(sql):
    reads = set()

    def watch(action, table, column, database, _):
        if action == sqlite3.SQLITE_READ and database == "main":
            reads.add((table, column))
        return sqlite3.SQLITE_OK

    with contextlib.closing(sqlite3.connect(":memory:")) as database:
        database.execute("CREATE TABLE accounts (id, name, ssn)")
        database.execute("CREATE TABLE users (id, name, ssn)")
        database.execute("CREATE TABLE pins (ssn)")
        database.set_authorizer(watch)
        database.execute(sql)
    if _tables(sql, dialect="sqlite").safe:
        assert {table for table, _ in reads} <= {"accounts"}
    if _columns(sql, dialect="sqlite").safe:
        assert "ssn" not in {column for _, column in reads}


def test_postgres_shortens_long_names():
    assert _columns(f"SELECT {'a' * 63} FROM accounts").safe is True
    assert _columns(f"SELECT {'a' * 64} FROM accounts").safe is False
    assert _tables(f"SELECT {'a' * 64} FROM accounts", dialect="sqlite").safe is True


@pytest.mark.parametrize("wrong", [None, 1, b"SELECT 1", ["SELECT 1"]])
def test_a_query_that_is_not_text_is_refused(wrong):
    guard = QueryGuard({"accounts"})
    assert guard.verify_readonly_safety(wrong).safe is False
    assert guard.verify_table_access(wrong).safe is False
    assert guard.verify_column_access(wrong, {"ssn"}).safe is False
    assert guard.verify_no_injection(wrong, "x").safe is False
    assert guard.sanitize_query(wrong).safe is False


def test_dialects():
    assert QueryGuard().dialect == "postgres"
    assert QueryGuard(dialect=" PostgreSQL ").dialect == "postgres"
    assert QueryGuard(dialect="mariadb").dialect == "mysql"
    for wrong in ("tsql", "", None, "oracle"):
        with pytest.raises(ValueError):
            QueryGuard(dialect=wrong)


# ==================== #47: sanitize_query ====================


@pytest.mark.parametrize("sql", [
    "SELECT name FROM accounts; DROP TABLE users", "WITH d AS (DELETE FROM accounts RETURNING id) SELECT id FROM d",
    f"{PLAIN} FOR UPDATE", "SELECT id FROM users", "SELECT pg_sleep(1)",
])
def test_an_unsafe_query_is_never_returned_as_sanitized(sql):
    result = QueryGuard({"accounts"}).sanitize_query(sql)
    assert result.safe is False
    assert result.sanitized_query is None
    assert result.violations[-1] == "Could not sanitize query"
    assert len(result.violations) > 1


def test_a_safe_query_is_returned_unchanged():
    assert QueryGuard({"accounts"}).sanitize_query(f" {PLAIN} -- x").sanitized_query == f" {PLAIN} -- x"


# ==================== CrossGuard ====================


def test_cross_guard_applies_every_rule():
    guard = CrossGuard()
    check = guard.verify_query_with_pii_protection
    assert check(PLAIN, ["accounts"], ["ssn"]).passed is True
    assert check(PLAIN, [], ["ssn"]).passed is False
    for sql in ("SELECT * FROM accounts", "SELECT id FROM secret.accounts", "SELECT pg_sleep(1) FROM accounts"):
        result = check(sql, ["accounts"], ["ssn"])
        assert result.passed is False
        assert result.violations
    with pytest.raises(ValueError):
        check(PLAIN, "accounts", ["ssn"])


def test_cross_guard_does_not_read_none_as_every_table():
    check = CrossGuard().verify_query_with_pii_protection
    with pytest.raises(ValueError):
        check(PLAIN, None, ["ssn"])
    with pytest.raises(ValueError):
        check(PLAIN, ["accounts"], None)


def test_cross_guard_takes_the_dialect():
    sql = "SELECT IFNULL(name, 'x') FROM accounts"
    assert CrossGuard().verify_query_with_pii_protection(sql, ["accounts"], ["ssn"]).passed is False
    assert CrossGuard(sql_dialect="mysql").verify_query_with_pii_protection(sql, ["accounts"], ["ssn"]).passed is True
