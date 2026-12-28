import base64
import hashlib
import hmac
import secrets
import struct
import time
from cryptography.fernet import Fernet
from django.conf import settings
from django.contrib.auth.hashers import make_password, check_password

def keyed(purpose, value):
    return hmac.new(settings.SECRET_KEY.encode(), (purpose+'\0'+value).encode(), hashlib.sha256).hexdigest()

def vault():
    return Fernet(base64.urlsafe_b64encode(bytes.fromhex(keyed('operations', 'totp-encryption-v1'))))

def new_seed():
    return base64.b32encode(secrets.token_bytes(20)).decode()

def totp(seed, step):
    mac = hmac.digest(base64.b32decode(seed), struct.pack('>Q',step), 'sha1')
    offset = mac[-1] & 15
    number = struct.unpack('>I',mac[offset:offset+4])[0] & 0x7fffffff
    return f'{number % 1000000:06d}'

def valid_step(seed, code, last=-1):
    if len(code)!=6 or not code.isascii() or not code.isdecimal():
        return None
    now = int(time.time()) // 30
    for step in (now, now-1, now+1):
        if step > last and hmac.compare_digest(totp(seed,step),code):
            return step
    return None

PREFIX = 'answer-v2:'

def hash_answer(answer):
    return PREFIX + make_password(keyed('question-answer',answer))

def matches_answer(answer, encoded):
    if encoded.startswith(PREFIX):
        return check_password(keyed('question-answer',answer),encoded[len(PREFIX):])
    return check_password(answer,encoded)
