"""A small shop: Python's own web server in front of PostgreSQL. It knows nothing about Pelquin."""
import json
import os
import queue
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import psycopg

DATABASE = os.environ.get("DATABASE", "host=/run/postgresql dbname=shop user=postgres")
connections = queue.Queue()


def checkout(db, customer, product):
    discount = db.execute("SELECT discount FROM customers WHERE id = %s", (customer,)).fetchone()[0]
    price = db.execute("SELECT price FROM products WHERE id = %s", (product,)).fetchone()[0]
    total = price * (1 - discount)
    order = db.execute(
        "INSERT INTO orders (customer, product, total) VALUES (%s, %s, %s) RETURNING id",
        (customer, product, total),
    ).fetchone()[0]
    return {"order": order, "total": str(total.quantize(Decimal("0.01")))}


class Shop(BaseHTTPRequestHandler):
    def do_POST(self):
        asked = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
        db = connections.get()
        try:
            with db.transaction():
                status, answer = 200, checkout(db, asked["customer"], asked["product"])
        except Exception as error:
            status, answer = 500, {"error": type(error).__name__}
        finally:
            connections.put(db)
        self.reply(status, answer)

    def do_GET(self):
        self.reply(200, {"shop": "open"})

    def reply(self, status, answer):
        body = json.dumps(answer).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


class Server(ThreadingHTTPServer):
    request_queue_size = 256


if __name__ == "__main__":
    for _ in range(8):
        connections.put(psycopg.connect(DATABASE, autocommit=True))
    Server(("", 8000), Shop).serve_forever()
