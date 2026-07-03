#!/usr/bin/env python3
"""Seed the two product logins. Run once on deploy.

  FPNA_OWNER_USER / FPNA_OWNER_PW       -> owner account (full access)
  FPNA_ANALYST_USER / FPNA_ANALYST_PW   -> analyst account (full read access)

If a password env var is missing, a strong one is generated and printed ONCE.
Re-running updates passwords for the named users; it does not wipe others.
"""
import os, secrets, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.auth import load_users, save_users, hash_password

def ensure(users, env_user, env_pw, default_user, role):
    username = os.environ.get(env_user, default_user)
    pw = os.environ.get(env_pw) or secrets.token_urlsafe(12)
    generated = env_pw not in os.environ
    users[username] = {"password": hash_password(pw), "role": role}
    return username, pw, generated

users = load_users()
o_user, o_pw, o_gen = ensure(users, "FPNA_OWNER_USER", "FPNA_OWNER_PW", "owner", "owner")
a_user, a_pw, a_gen = ensure(users, "FPNA_ANALYST_USER", "FPNA_ANALYST_PW", "analyst", "analyst")
save_users(users)

print("Seeded users:")
print(f"  owner   : {o_user}" + (f"  (generated pw: {o_pw})" if o_gen else "  (pw from env)"))
print(f"  analyst : {a_user}" + (f"  (generated pw: {a_pw})" if a_gen else "  (pw from env)"))
if o_gen or a_gen:
    print("\nSave the generated password(s) now — they are not stored in plaintext.")
