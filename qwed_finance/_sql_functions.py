"""The SQL that QueryGuard knows to be read-only.

Everything here is an allowlist. A function, statement part or data type that
is not listed is refused, because a list of dangerous ones can never be
complete: every database, extension and schema can add another.

A function is listed only when it computes from its arguments. Left out on
purpose: functions that read files, the network or settings, run SQL held in
a string, change a sequence or a session, sleep, or build very large values.
"""

from __future__ import annotations

_COMMON = frozenset({
    "abs", "avg", "cast", "ceil", "ceiling", "coalesce", "concat", "concat_ws", "count",
    "cume_dist", "date", "degrees", "dense_rank", "exp", "first_value", "floor", "lag",
    "last_value", "lead", "length", "ln", "log", "lower", "ltrim", "max", "min", "mod",
    "nth_value", "ntile", "nullif", "percent_rank", "pi", "pow", "power", "radians", "rank",
    "replace", "round", "row_number", "rtrim", "sign", "sqrt", "substr", "substring", "sum",
    "trim", "upper",
})

# The names each database gives its own built-in functions. A name another
# database uses is not listed: there, it could only be a routine someone
# created. (PostgreSQL has no LEN, for one.)
FUNCTIONS = {
    "postgres": _COMMON | frozenset({
        "age", "array_agg", "array_length", "ascii", "bool_and", "bool_or", "btrim",
        "cardinality", "cbrt", "char_length", "character_length", "chr", "corr", "covar_pop",
        "covar_samp", "date_part", "date_trunc", "div", "every", "extract", "greatest",
        "grouping", "initcap", "justify_days", "justify_hours", "justify_interval", "least",
        "left", "lpad", "make_date", "make_interval", "md5", "mode", "now", "octet_length",
        "overlay", "percentile_cont", "percentile_disc", "position", "regexp_replace",
        "regr_intercept", "regr_r2", "regr_slope", "reverse", "right", "rpad", "split_part",
        "starts_with", "stddev", "stddev_pop", "stddev_samp", "string_agg", "strpos", "to_char",
        "to_date", "to_number", "to_timestamp", "translate", "trunc", "var_pop", "var_samp",
        "variance", "width_bucket",
    }),
    "mysql": _COMMON | frozenset({
        "adddate", "any_value", "ascii", "char_length", "character_length", "curdate",
        "current_date", "current_time", "current_timestamp", "curtime", "date_add",
        "date_format", "date_sub", "datediff", "day", "dayname", "dayofmonth", "dayofweek",
        "dayofyear", "elt", "extract", "field", "find_in_set", "format", "from_days",
        "from_unixtime", "greatest", "group_concat", "grouping", "hour", "if", "ifnull",
        "instr", "isnull", "last_day", "least", "left", "locate", "log10", "log2", "lpad",
        "makedate", "maketime", "md5", "minute", "month", "monthname", "now", "octet_length",
        "period_add", "period_diff", "position", "quarter", "regexp_replace", "reverse",
        "right", "rpad", "second", "std", "stddev", "stddev_pop", "stddev_samp", "str_to_date",
        "strcmp", "subdate", "substring_index", "time", "timediff", "timestampadd",
        "timestampdiff", "to_days", "truncate", "unix_timestamp", "utc_date", "utc_timestamp",
        "var_pop", "var_samp", "variance", "week", "weekday", "year", "yearweek",
    }),
    "sqlite": _COMMON | frozenset({
        "datetime", "format", "group_concat", "hex", "ifnull", "iif", "instr", "julianday",
        "log10", "log2", "printf", "quote", "strftime", "string_agg", "time", "timediff",
        "total", "trunc", "typeof", "unicode", "unixepoch",
    }),
}

# Words that may stand before "(" without calling anything.
SYNTAX_WORDS = frozenset({
    "ALL", "AND", "ANY", "AS", "BETWEEN", "BY", "CASE", "CUBE", "DISTINCT", "ELSE", "ESCAPE",
    "EXCEPT", "EXISTS", "FILTER", "FROM", "GROUP", "HAVING", "ILIKE", "IN", "INTERSECT",
    "INTERVAL", "IS", "JOIN", "LIKE", "LIMIT", "MATERIALIZED", "NOT", "OFFSET", "ON", "OR",
    "OVER", "ROLLUP", "SELECT", "SETS", "SOME", "THEN", "UNION", "USING", "WHEN", "WHERE",
})
TYPE_WORDS = frozenset({
    "CHAR", "CHARACTER", "DEC", "DECIMAL", "FLOAT", "NUMERIC", "TIME", "TIMESTAMP",
    "TIMESTAMPTZ", "VARCHAR", "VARYING",
})

# The types above as PostgreSQL names them. sqlglot knows the names of every
# database, so it reads x::datetime as a type that PostgreSQL does not have:
# there it is one that someone made, with functions of its own. MySQL and
# SQLite have no such types.
POSTGRES_TYPE_NAMES = frozenset({
    "BIGINT", "BOOL", "BOOLEAN", "CHAR", "CHAR VARYING", "CHARACTER", "CHARACTER VARYING",
    "DATE", "DEC", "DECIMAL", "DOUBLE PRECISION", "FLOAT", "FLOAT4", "FLOAT8", "INT", "INT2",
    "INT4", "INT8", "INTEGER", "INTERVAL", "JSON", "JSONB", "NCHAR", "NUMERIC", "REAL",
    "SMALLINT", "TEXT", "TIME", "TIMESTAMP", "TIMESTAMPTZ", "UUID", "VARCHAR",
})

# Words of a clause that sqlglot's tokenizer reads as names: WITHIN GROUP,
# NULLS LAST, EXTRACT(YEAR FROM ...), OVERLAY(... PLACING ...).
CLAUSE_WORDS = frozenset({
    "AT",
    "CENTURY", "CURRENT", "DAY", "DAYS", "DECADE", "DOW", "DOY", "EPOCH", "EXCLUDE", "FIRST",
    "FOLLOWING", "GROUP", "HOUR", "HOURS", "ISODOW", "ISOYEAR", "LAST", "MICROSECOND",
    "MICROSECONDS", "MILLENNIUM", "MILLISECONDS", "MINUTE", "MINUTES", "MONTH", "MONTHS", "NO",
    "NULLS", "ONLY", "OTHERS", "PLACING", "PRECEDING", "QUARTER", "SECOND", "SECONDS",
    "SEPARATOR", "TIES", "TIME", "UNBOUNDED", "WEEK", "WEEKS", "WITHIN", "YEAR", "YEARS", "ZONE",
})

# Words that cannot be a name unless quoted. As a bare name one means that
# sqlglot read the query another way than the database does.
RESERVED_WORDS = frozenset({
    "ALL", "ALTER", "ANALYSE", "ANALYZE", "AND", "ANY", "ARRAY", "AS", "ASC", "ASYMMETRIC",
    "BOTH", "CALL", "CASE", "CAST", "CHECK", "COLLATE", "COLUMN", "CONSTRAINT", "CREATE",
    "DEFAULT", "DEFERRABLE", "DELETE", "DESC", "DISTINCT", "DO", "DROP", "ELSE", "END",
    "EXCEPT", "FALSE", "FETCH", "FOR", "FOREIGN", "FROM", "GRANT", "GROUP", "HAVING", "IN",
    "INITIALLY", "INSERT", "INTERSECT", "INTO", "LATERAL", "LEADING", "LIMIT", "LOAD", "LOCK",
    "NATURAL", "NOT", "NULL", "OFFSET", "ON", "ONLY", "OR", "ORDER", "PLACING", "PRIMARY",
    "PROCEDURE", "REFERENCES", "RETURNING", "REVOKE", "SELECT", "SOME", "SYMMETRIC", "TABLE",
    "TABLESAMPLE", "THEN", "TO", "TRAILING", "TRUE", "UNION", "UNIQUE", "UPDATE", "USING",
    "VARIADIC", "WHEN", "WHERE", "WINDOW", "WITH",
})

# The common words that no database takes for a column without quotes. (ANY and
# END are columns to SQLite, EXISTS is one to PostgreSQL.)
NEVER_A_COLUMN = frozenset({
    "ALL", "AND", "AS", "CASE", "DISTINCT", "ELSE", "FROM", "GROUP", "HAVING", "IN", "IS", "JOIN",
    "LIMIT", "NOT", "NULL", "ON", "OR", "ORDER", "SELECT", "THEN", "UNION", "USING", "WHEN", "WHERE",
})

# sqlglot's names (Expression.key) for the parts of a query that only read.
QUERY_NODES = frozenset({"select", "union", "except", "intersect"})
_STRUCTURE_NODES = QUERY_NODES | frozenset({
    "alias", "all", "any", "attimezone", "between", "boolean", "column", "cte", "cube",
    "datatype", "datatypeparam", "distinct", "escape", "fetch", "filter", "from", "group",
    "groupingsets", "having", "identifier", "ignorenulls", "in", "interval", "is", "join",
    "limit", "limitoptions", "literal", "neg", "not", "null", "offset", "order", "ordered",
    "parameter", "paren", "placeholder", "respectnulls", "rollup", "star", "subquery", "table",
    "tablealias", "tuple", "var", "where", "window", "windowspec", "with", "withingroup",
})
_OPERATOR_NODES = frozenset({
    "add", "bitwiseand", "bitwiseor", "bitwisexor", "div", "dpipe", "eq", "glob", "gt", "gte",
    "ilike", "intdiv", "like", "lt", "lte", "mod", "mul", "neq", "nullsafeeq", "nullsafeneq",
    "regexpilike", "regexplike", "similarto", "sub",
})
# Reads inside a JSON or array value. Which value is only known when the
# query runs, so verify_column_access refuses these.
PATH_NODES = frozenset({
    "arraycontainsall", "bracket", "jsonbcontains", "jsonbextract", "jsonbextractscalar",
    "jsonextract", "jsonextractscalar", "jsonpath", "jsonpathkey", "jsonpathroot",
    "jsonpathsubscript", "slice",
})
# The kinds sqlglot parses the functions above, CASE and CURRENT_DATE into.
_FUNCTION_NODES = frozenset({
    "abs", "and", "anyvalue", "arrayagg", "arraysize", "ascii", "avg", "case", "cast", "cbrt",
    "ceil", "chr", "coalesce", "concat", "concatws", "corr", "count", "covarpop", "covarsamp",
    "cumedist", "currentdate", "currenttime", "currenttimestamp", "date", "dateadd", "datediff",
    "datefromparts", "datesub", "day", "dayname", "dayofmonth", "dayofweek", "dayofyear",
    "degrees", "denserank", "elt", "exists", "exp", "extract", "findinset", "firstvalue",
    "floor", "format", "greatest", "groupconcat", "grouping", "hex", "hour", "if", "initcap",
    "justifydays", "justifyhours", "justifyinterval", "lag", "lastday", "lastvalue", "lead",
    "least", "left", "length", "ln", "localtime", "localtimestamp", "log", "logicaland",
    "logicalor", "lower", "makeinterval", "max", "md5", "min", "minute", "mode", "month",
    "nthvalue", "ntile", "nullif", "numbertostr", "or", "overlay", "pad", "percentilecont",
    "percentiledisc", "percentrank", "pi", "pow", "quarter", "radians", "rank", "regexpreplace",
    "regrintercept", "regrr2", "regrslope", "replace", "reverse", "right", "round", "rownumber",
    "second", "sign", "splitpart", "sqrt", "startswith", "stddev", "stddevpop", "stddevsamp",
    "strposition", "strtodate", "substring", "substringindex", "sum", "time", "timefromparts",
    "timestampadd", "timestampdiff", "timestamptrunc", "timetostr", "tonumber", "translate",
    "trim", "trunc", "tsordstodate", "tsordstotimestamp", "typeof", "unicode", "unixtotime",
    "upper", "utcdate", "utctimestamp", "variance", "variancepop", "week", "widthbucket",
    "year",
})
READ_ONLY_NODES = _STRUCTURE_NODES | _OPERATOR_NODES | PATH_NODES | _FUNCTION_NODES

# The parts (sqlglot args) each of these may have. A part that is not listed
# is refused: SELECT ... INTO writes, FOR UPDATE locks rows.
_FROM_PARTS = frozenset({"from", "from_"})
_WITH_PARTS = frozenset({"with", "with_"})
_QUERY_PARTS = _WITH_PARTS | frozenset({"limit", "offset", "order"})
ALLOWED_PARTS = {
    "select": _FROM_PARTS | _QUERY_PARTS | frozenset({
        "distinct", "expressions", "group", "having", "joins", "where", "windows",
    }),
    "union": _QUERY_PARTS | frozenset({"distinct", "expression", "this"}),
    "except": _QUERY_PARTS | frozenset({"distinct", "expression", "this"}),
    "intersect": _QUERY_PARTS | frozenset({"distinct", "expression", "this"}),
    "subquery": _QUERY_PARTS | frozenset({"alias", "joins", "this"}),
    "table": frozenset({"alias", "catalog", "db", "joins", "this"}),
    "column": frozenset({"catalog", "db", "table", "this"}),
    # Not "field": SQLite reads x IN t as x IN (SELECT * FROM t).
    "in": frozenset({"expressions", "query", "this"}),
    "join": frozenset({"kind", "method", "on", "side", "this", "using"}),
    "with": frozenset({"expressions", "recursive"}),
    "cte": frozenset({"alias", "materialized", "this"}),
    "tablealias": frozenset({"columns", "this"}),
    "star": frozenset(),
}

# The data types a cast may name. PostgreSQL's REGCLASS and its relatives read
# the catalogue, and a type someone created can run code of its own.
DATA_TYPES = frozenset({
    "BIGINT", "BOOLEAN", "CHAR", "DATE", "DATETIME", "DECIMAL", "DOUBLE", "FLOAT", "INT",
    "INTERVAL", "JSON", "JSONB", "NCHAR", "NVARCHAR", "SMALLINT", "TEXT", "TIME", "TIMESTAMP",
    "TIMESTAMPTZ", "TINYINT", "UBIGINT", "UINT", "UUID", "VARCHAR",
})

# The types that DATE '2024-01-01' can name. Elsewhere, as in SELECT text 'x',
# the word is a column and the string its alias.
LITERAL_TYPES = {
    "postgres": DATA_TYPES | POSTGRES_TYPE_NAMES,
    "mysql": frozenset({"DATE", "TIME", "TIMESTAMP"}),
    "sqlite": frozenset(),
}

# PostgreSQL reads t.f, where t has no column f, as f(t). These turn a whole
# row into one value, so t.to_json is every column of t.
ROW_FUNCTIONS = frozenset({
    "any_out", "any_value", "anycompatible_out", "anycompatiblenonarray_out", "anyelement_out",
    "anynonarray_out", "array_agg", "concat", "count", "hash_record", "hstore", "json_agg",
    "json_agg_strict", "json_build_array", "json_build_object", "jsonb_agg", "jsonb_agg_strict",
    "jsonb_build_array", "jsonb_build_object", "max", "min", "num_nonnulls", "num_nulls",
    "pg_collation_for", "pg_column_compression", "pg_column_size", "pg_column_toast_chunk_id",
    "pg_typeof", "quote_literal", "quote_nullable", "record_out", "record_send", "row_to_json",
    "st_asflatgeobuf", "st_asgeobuf", "st_asgeojson", "st_asmvt", "to_json", "to_jsonb",
})

# Names a database gives a table's integer key besides its own: where ssn is
# the INTEGER PRIMARY KEY, SQLite reads rowid as ssn. In MySQL and MariaDB it
# is _rowid, also for a unique key. PostgreSQL has none.
KEY_ALIASES = {
    "postgres": frozenset(),
    "mysql": frozenset({"_rowid"}),
    "sqlite": frozenset({"rowid", "oid", "_rowid_"}),
}

# In MariaDB's Oracle mode, s.nextval moves the sequence s on.
SEQUENCE_WORDS = frozenset({"currval", "nextval"})

# How a refused statement is named in a violation, by sqlglot's name for it.
MUTATIONS = {
    "alter": "ALTER", "create": "CREATE", "delete": "DELETE", "drop": "DROP",
    "insert": "INSERT", "merge": "MERGE", "truncatetable": "TRUNCATE", "update": "UPDATE",
}
