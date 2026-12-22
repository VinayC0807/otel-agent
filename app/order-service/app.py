import os
import time
import requests
from flask import Flask, jsonify

app = Flask(__name__)
PAYMENT_URL = os.getenv("PAYMENT_URL", "http://payment-service:8080/charge")

@app.get("/")
def health():
    return jsonify(service="order-service", status="ok")

@app.get("/order")
def create_order():
    started = time.time()
    try:
        response = requests.get(PAYMENT_URL, timeout=4)
        response.raise_for_status()
        payment = response.json()
        return jsonify(
            service="order-service",
            order_id="order-1001",
            payment=payment,
            elapsed_ms=round((time.time() - started) * 1000, 2),
        )
    except requests.RequestException as exc:
        return jsonify(service="order-service", error=str(exc)), 502

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
