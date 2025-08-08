from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from fastapi import Request, Response

SECRET_KEY = "change_me_long_random"
COOKIE_NAME = "limbo_session"
serializer = URLSafeTimedSerializer(SECRET_KEY, salt="limbo-cookie")
MAX_AGE = 60 * 60 * 24 * 30

def set_session(resp: Response, user_id: int):
    token = serializer.dumps({"uid": user_id})
    resp.set_cookie(COOKIE_NAME, token, httponly=True, samesite="lax", max_age=MAX_AGE, path="/")

def clear_session(resp: Response):
    resp.delete_cookie(COOKIE_NAME, path="/")

def get_user_id(req: Request) -> int | None:
    token = req.cookies.get(COOKIE_NAME)
    if not token:
        return None
    try:
        data = serializer.loads(token, max_age=MAX_AGE)
        return int(data.get("uid"))
    except (BadSignature, SignatureExpired):
        return None
