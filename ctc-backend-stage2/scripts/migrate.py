import pathlib
from app.db import connect
with connect() as db:
    db.execute("CREATE TABLE IF NOT EXISTS schema_migrations(name text PRIMARY KEY)")
    for f in sorted(pathlib.Path("db").glob("*.sql")):
        if not db.execute("SELECT 1 FROM schema_migrations WHERE name=%s", (f.name,)).fetchone():
            with db.transaction():
                db.execute(f.read_text(encoding="utf-8"))
                db.execute("INSERT INTO schema_migrations VALUES(%s)", (f.name,))
            print("applied", f.name)
