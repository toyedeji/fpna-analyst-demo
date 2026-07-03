"""Two-user (extensible) auth using stdlib hashlib.scrypt. No external crypto deps.
Users live in app/users.json (gitignored; see app/users.example.json for shape); passwords are set via scripts/seed_users.py
so real credentials never live in the repo."""
import hashlib, hmac, json, os, secrets

USERS_PATH = os.environ.get("FPNA_USERS", os.path.join(os.path.dirname(__file__), "users.json"))
_N, _R, _P = 2**14, 8, 1

def hash_password(pw: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.scrypt(pw.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${salt.hex()}${dk.hex()}"

def verify_password(pw: str, stored: str) -> bool:
    try:
        _, salt_hex, dk_hex = stored.split("$")
        dk = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt_hex), n=_N, r=_R, p=_P, dklen=32)
        return hmac.compare_digest(dk.hex(), dk_hex)
    except Exception:
        return False

def load_users() -> dict:
    if not os.path.exists(USERS_PATH):
        return {}
    return json.load(open(USERS_PATH))

def save_users(users: dict):
    json.dump(users, open(USERS_PATH, "w"), indent=2)

def authenticate(username: str, password: str):
    u = load_users().get(username)
    if u and verify_password(password, u["password"]):
        return {"username": username, "role": u.get("role", "analyst")}
    return None
