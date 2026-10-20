import base64
import hashlib
import hmac
import json
import time
from fastapi import HTTPException

# Only synthetic demo identities. This is not production registration.
USERS = {f"demo{i:02}@alfa-demo.test" for i in range(1, 13)}


def issue_token(username, secret):
    payload = base64.urlsafe_b64encode(json.dumps({"sub": username, "exp": int(time.time()) + 3600}).encode()).decode()
    signature = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return payload + "." + signature


def verify_token(token, secret):
    try:
        payload, signature = token.split(".")
        expected = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError()
        data = json.loads(base64.urlsafe_b64decode(payload))
        if data["exp"] <= time.time() or data["sub"] not in USERS:
            raise ValueError()
        return data["sub"]
    except (ValueError, KeyError, TypeError, UnicodeError):
        raise HTTPException(401, "Invalid or expired token", headers={"WWW-Authenticate": "Bearer"})
