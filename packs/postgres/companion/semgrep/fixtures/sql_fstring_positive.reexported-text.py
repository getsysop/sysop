# `text` imported from somewhere semgrep does not resolve to sqlalchemy.text —
# sqlmodel re-exports it — is still caught by the bare `text(...)` arms.
from sqlmodel import text

# ruleid: sql-fstring
stmt = text(f"SELECT * FROM {t}")

# ruleid: sql-fstring
stmt = text("SELECT * FROM %s" % t)

# ruleid: sql-fstring
stmt = text("SELECT * FROM {}".format(t))


def multiline(t):
    # ruleid: sql-fstring-multiline
    return f"""
        SELECT * FROM {t}
    """
