"""Reviewed in-process synthetic service. No project code, filesystem, or outbound client."""
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from copy import deepcopy
from secrets import token_urlsafe
from threading import Thread
from contextlib import contextmanager
import json


def transition(state, action, args, variant):
    key = args["key"]
    reservations = state["reservations"]
    old = reservations.get(key)
    accepted = False
    if action == "reserve":
        quantity = args["quantity"]
        if old:
            accepted = old["quantity"] == quantity
            if accepted and variant == "duplicate_debit":
                state["available"] -= quantity
        elif 0 < quantity <= state["available"]:
            reservations[key] = {"quantity": quantity, "active": True}
            state["available"] -= quantity
            accepted = True
    elif old and old["active"]:
        state["available"] += old["quantity"]
        old["active"] = False
        accepted = True
    return {"accepted": accepted, "reservation": key if accepted else None}


class Handler(BaseHTTPRequestHandler):
    def __init__(self, *args, fixture, **kwargs):
        self.fixture = fixture
        super().__init__(*args, **kwargs)

    def log_message(self, *_):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(1)

    def send_json(self, status, payload):
        wire = json.dumps(payload, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(wire)))
        self.end_headers()
        self.wfile.write(wire)

    def actor(self):
        return self.fixture["tokens"].get(self.headers.get("Authorization"))

    def do_GET(self):
        if self.path == "/ready":
            self.send_json(200, {"ready": True})
        elif self.path != "/state" or self.actor() != "observer":
            self.send_json(403, {"denied": True})
        elif self.fixture["upstream"] is not None:
            from .business import ChildFailure
            from .integration import request_json

            port, token, budget = self.fixture["upstream"]
            try:
                status, state = request_json(port, "state", token, budget)
                if status != 200:
                    raise ChildFailure("BLOCKED", "REQUIRED_SERVICE_UNAVAILABLE")
            except ChildFailure:
                self.send_json(503, {"dependency": "unavailable"})
                return
            reservations = list(state["reservations"])
            if self.fixture["variant"] == "replica_mismatch":
                reservations = []
            self.send_json(200, {"reservation_keys": sorted(reservations)})
        else:
            self.send_json(200, self.fixture["state"])

    def do_POST(self):
        if self.path not in ("/reserve", "/cancel") or self.fixture["upstream"] is not None:
            self.send_json(404, {"denied": True})
            return
        actor = self.actor()
        if actor != "operator" and self.fixture["variant"] != "authorization_bypass":
            self.send_json(403, {"accepted": False, "reservation": None})
            return
        try:
            n = int(self.headers.get("Content-Length", ""))
            if not 0 < n <= 16384 or self.headers.get("Content-Type") != "application/json":
                raise ValueError
            args = json.loads(self.rfile.read(n))
            action = self.path[1:]
            expected = {"key", "quantity"} if action == "reserve" else {"key"}
            if (not isinstance(args, dict) or set(args) != expected or not isinstance(args["key"], str)
                    or action == "reserve" and type(args["quantity"]) is not int):
                raise ValueError
        except (ValueError, OSError):
            self.send_json(400, {"accepted": False, "reservation": None})
            return
        result = transition(self.fixture["state"], action, args, self.fixture["variant"])
        if self.fixture["variant"] == "disclosure":
            result["token"] = "CANARY_TOK_11"
        self.send_json(200, result)


@contextmanager
def service(initial, variant, upstream=None):
    tokens = {"Bearer " + token_urlsafe(24): actor for actor in ("observer", "operator", "tenant-b")}
    fixture = {"state": initial, "variant": variant, "upstream": upstream, "tokens": tokens}
    constructor = partial(Handler, fixture=fixture)
    with ThreadingHTTPServer(("127.0.0.1", 0), constructor) as httpd:
        thread = Thread(target=httpd.serve_forever, kwargs={"poll_interval": .02}, daemon=True)
        thread.start()
        try:
            yield httpd.server_port, {actor: token for token, actor in tokens.items()}
        finally:
            httpd.shutdown()
            thread.join(timeout=1)


def fresh_state(initial):
    return deepcopy(initial)
