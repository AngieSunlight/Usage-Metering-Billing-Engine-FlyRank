import hashlib
import hmac
import json
import time

import httpx

from database import settings

URL = "http://localhost:8000/webhooks/stripe"
event = {"id": "evt_replay_test_1", "type": "customer.created", "data": {"object": {}}}
payload = json.dumps(event).encode()

# Sign it the way Stripe does: HMAC-SHA256 over "timestamp.payload"
ts = str(int(time.time()))
sig = hmac.new(settings.stripe_webhook_secret.encode(), f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
headers = {"Stripe-Signature": f"t={ts},v1={sig}", "Content-Type": "application/json"}

for attempt in (1, 2):
    r = httpx.post(URL, content=payload, headers=headers)
    print(attempt, r.status_code, r.json())