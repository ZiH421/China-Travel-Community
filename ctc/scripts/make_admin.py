import sys
from app.db import connect
with connect() as db:
    n = db.execute("""INSERT INTO user_roles(user_id,role) SELECT id,'super_admin' FROM users
        WHERE email=%s OR phone=%s ON CONFLICT DO NOTHING""", (sys.argv[1].lower(),) * 2).rowcount
    print("granted" if n else "no change")
