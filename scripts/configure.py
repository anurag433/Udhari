"""Create local configuration once. Run from any directory after installing requirements."""
from pathlib import Path
from secrets import token_urlsafe
from cryptography.fernet import Fernet

root=Path(__file__).resolve().parent.parent
text=(root/".env.example").read_text()
text=text.replace("DJANGO_SECRET_KEY=","DJANGO_SECRET_KEY="+token_urlsafe(64))
text=text.replace("INVITE_KEY=","INVITE_KEY="+Fernet.generate_key().decode())
with (root/".env").open("x",encoding="utf-8") as env:
    env.write(text)
print("Created .env. Set DATABASE_PASSWORD to the password of your local PostgreSQL role.")
