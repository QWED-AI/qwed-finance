"""One call of every function QueryGuard lists, for each database."""

_ONE = {name: f"{name.upper()}(x)" for name in (
    "abs avg ceil ceiling count date degrees exp floor length ln log lower ltrim max min radians round "
    "rtrim sign sqrt sum trim upper age array_agg ascii bool_and bool_or btrim cardinality cbrt char_length "
    "character_length chr every grouping initcap justify_days justify_hours justify_interval md5 "
    "octet_length reverse stddev stddev_pop stddev_samp trunc var_pop var_samp variance any_value day "
    "dayname dayofmonth dayofweek dayofyear from_days from_unixtime group_concat hour isnull last_day log10 "
    "log2 minute month monthname quarter second std time to_days unix_timestamp week weekday year yearweek "
    "datetime hex julianday quote total typeof unicode unixepoch to_timestamp"
).split()}
_TWO = {name: f"{name.upper()}(x, 2)" for name in (
    "coalesce concat mod nullif pow power substr array_length div greatest least left lpad right starts_with "
    "strpos to_char to_date to_number corr covar_pop covar_samp regr_intercept regr_r2 regr_slope string_agg "
    "date_format datediff elt field find_in_set format ifnull instr locate makedate period_add period_diff "
    "rpad str_to_date strcmp timediff truncate"
).split()}
_NONE = {name: f"{name.upper()}()" for name in (
    "pi now curdate current_date current_time current_timestamp curtime utc_date utc_timestamp"
).split()}
_OVER = {name: f"{name.upper()}() OVER (ORDER BY x)" for name in (
    "cume_dist dense_rank percent_rank rank row_number"
).split()}
_OVER.update({name: f"{name.upper()}(x) OVER (ORDER BY x)" for name in "first_value lag last_value lead".split()})
_OTHER = {
    "cast": "CAST(x AS DECIMAL(10, 2))",
    "concat_ws": "CONCAT_WS('-', x, y)",
    "nth_value": "NTH_VALUE(x, 2) OVER (ORDER BY x)",
    "ntile": "NTILE(4) OVER (ORDER BY x)",
    "replace": "REPLACE(x, 'a', 'b')",
    "substring": "SUBSTRING(x, 1, 2)",
    "date_part": "DATE_PART('year', x)",
    "date_trunc": "DATE_TRUNC('month', x)",
    "extract": "EXTRACT(YEAR FROM x)",
    "make_date": "MAKE_DATE(2026, 1, 2)",
    "make_interval": "MAKE_INTERVAL(1)",
    "mode": "MODE() WITHIN GROUP (ORDER BY x)",
    "overlay": "OVERLAY(x PLACING 'a' FROM 1)",
    "percentile_cont": "PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY x)",
    "percentile_disc": "PERCENTILE_DISC(0.5) WITHIN GROUP (ORDER BY x)",
    "position": "POSITION('a' IN x)",
    "regexp_replace": "REGEXP_REPLACE(x, 'a', 'b')",
    "split_part": "SPLIT_PART(x, ',', 1)",
    "translate": "TRANSLATE(x, 'a', 'b')",
    "width_bucket": "WIDTH_BUCKET(x, 0, 10, 5)",
    "adddate": "ADDDATE(x, INTERVAL 1 DAY)",
    "date_add": "DATE_ADD(x, INTERVAL 1 DAY)",
    "date_sub": "DATE_SUB(x, INTERVAL 1 DAY)",
    "subdate": "SUBDATE(x, INTERVAL 1 DAY)",
    "if": "IF(x > 1, 'a', 'b')",
    "iif": "IIF(x > 1, 'a', 'b')",
    "maketime": "MAKETIME(1, 2, 3)",
    "substring_index": "SUBSTRING_INDEX(x, ',', 1)",
    "timestampadd": "TIMESTAMPADD(DAY, 1, x)",
    "timestampdiff": "TIMESTAMPDIFF(DAY, x, y)",
    "printf": "PRINTF('%d', x)",
    "strftime": "STRFTIME('%Y', x)",
}
CALLS = {**_ONE, **_TWO, **_NONE, **_OVER, **_OTHER}


def query(name: str) -> str:
    """A SELECT that calls *name*."""
    return f"SELECT {CALLS[name]} FROM accounts"
