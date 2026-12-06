"""Web Push helpers, imported lazily so the core app still runs without them."""

import base64
import json


def _deps():
    try:
        from cryptography.hazmat.primitives import serialization
        from py_vapid import Vapid02
        from pywebpush import WebPushException, webpush
    except ImportError as error:
        raise RuntimeError(
            "Le notifiche push richiedono pywebpush. Esegui: "
            "pip install -r requirements.txt"
        ) from error
    return Vapid02, serialization, WebPushException, webpush


def generate_vapid():
    Vapid02, serialization, _, _ = _deps()
    vapid = Vapid02()
    vapid.generate_keys()
    private_pem = vapid.private_pem().decode("utf-8")
    public_raw = vapid.public_key.public_bytes(
        serialization.Encoding.X962,
        serialization.PublicFormat.UncompressedPoint,
    )
    public_key = base64.urlsafe_b64encode(public_raw).rstrip(b"=").decode("ascii")
    return public_key, private_pem


def public_key_from_private(private_pem):
    Vapid02, serialization, _, _ = _deps()
    vapid = Vapid02.from_pem(private_pem.encode("utf-8"))
    public_raw = vapid.public_key.public_bytes(
        serialization.Encoding.X962,
        serialization.PublicFormat.UncompressedPoint,
    )
    return base64.urlsafe_b64encode(public_raw).rstrip(b"=").decode("ascii")


def send_push(subscription, payload, private_pem, subject):
    Vapid02, _, WebPushException, webpush = _deps()
    vapid = Vapid02.from_pem(private_pem.encode("utf-8"))
    try:
        webpush(
            subscription_info=subscription,
            data=json.dumps(payload),
            vapid_private_key=vapid,
            vapid_claims={"sub": subject},
            timeout=8,
        )
        return True
    except WebPushException as error:
        status = getattr(getattr(error, "response", None), "status_code", None)
        if status in (404, 410):
            return False
        raise
