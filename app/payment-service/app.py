import time
from flask import Flask, jsonify

app = Flask(__name__)

@app.get("/")
def health():
    return jsonify(service="payment-service", status="ok")

@app.get("/charge")
def charge():
    # Small delay makes the payment span easier to notice in the trace.
    time.sleep(0.15)
    return jsonify(service="payment-service", payment_id="pay-9001", status="approved")

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
