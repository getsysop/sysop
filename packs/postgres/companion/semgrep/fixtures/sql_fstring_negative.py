import sqlalchemy

# ok: sql-fstring — parameterized
conn.execute(sqlalchemy.text("SELECT * FROM observations WHERE id = :id"), {"id": val})

# ok: sql-fstring — static string
conn.execute(sqlalchemy.text("SELECT COUNT(*) FROM observations"))

# ok: sql-fstring — f-string but not conn.execute
query = f"SELECT {col} FROM t"


# ── Q-244 negative controls: none of these may match sql-fstring-multiline ──

def prose_not_sql(n):
    # An English sentence that merely starts with a DML-looking word.
    return f"""
        Deleted {n} rows from the cache.
    """


def plain_docstring():
    """
    SELECT this is a docstring, not an f-string — no f prefix.
    """
    return 1


def keyword_not_first_token(t):
    # `SELECT` is present but the line does not start with it.
    return f"""
        -- SELECT is mentioned in this comment
        VACUUM {t}
    """


def same_line_is_the_grep_check_s_job(t):
    # Already covered by the line-oriented `sql-fstring` grep check; this rule
    # deliberately does not double-report it.
    return f"SELECT * FROM {t}"


# ── near misses for the widened sql-fstring arms ──
import streamlit as st
from sqlalchemy import text

# ok: sql-fstring — another library's .text() is not sqlalchemy's
st.text(f"Loaded {n} rows")

# ok: sql-fstring — a method named text on some object
self.text(f"hello {name}")

# ok: sql-fstring — DBAPI parameters passed separately
cursor.execute("SELECT * FROM t WHERE id = %s", (val,))

# ok: sql-fstring — parameterized text()
conn.execute(text("SELECT * FROM t WHERE id = :id"), {"id": val})

# ok: sql-fstring — static string to exec_driver_sql
conn.exec_driver_sql("SELECT 1")

# ok: sql-fstring — %-formatting that never reaches SQL
print("rows: %s" % n)


def prose_opening_with_with(n):
    # `WITH` opens prose too; only a CTE's shape may match.
    return f"""
        With the following context, answer question {n}.
    """


def lowercase_prose_with(n):
    return f"""
        with {n} rows loaded, continue
    """


def prose_with_as_but_no_paren(n):
    return f"""
        With this as the main point, continue {n}.
    """


def prose_with_two_words_then_as(n):
    return f"""
        With great power as (they say) comes {n}.
    """
