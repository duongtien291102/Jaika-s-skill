"""Alpha 3 loopback bindings. The endpoint handle can only come from our reviewed fixture."""
from contextlib import ExitStack, contextmanager
from hashlib import sha256
from http.client import HTTPConnection
import json
from pathlib import Path
import time

from .business import ChildFailure
from .business_spec import bounded_data
from .schema import canonical, need, record
from ..security import minimize, privacy_mode

CLAIMS = ("OBSERVED_API_BEHAVIOR", "SYNTHETIC_DATA_INTEGRITY", "ACTUAL_DATABASE_INTEGRITY_NOT_VERIFIED")
OPERATIONS = {"reserve": ("POST", "/reserve"), "cancel": ("POST", "/cancel"),
              "state": ("GET", "/state"), "ready": ("GET", "/ready")}
VARIANTS = {"correct", "duplicate_debit", "authorization_bypass", "replica_mismatch", "dependency_missing", "disclosure"}


def fixture_digest():
    return sha256(Path(__file__).with_name("integration_fixture.py").read_bytes()).hexdigest()


def validate(manifest, bindings, spec):
    record(manifest, "version fixture variant implementation_sha256")
    need(manifest["version"] == 1 and manifest["fixture"] == "rattel-dms"
         and isinstance(manifest["variant"], str) and manifest["variant"] in VARIANTS
         and manifest["implementation_sha256"] == fixture_digest(), "INTEGRATION_FIXTURE_UNAPPROVED")
    record(bindings, "actions min_cases")
    operations = bindings["actions"]
    need(isinstance(operations, dict) and set(operations) == set(spec["actions"]), "INTEGRATION_BINDING_INVALID")
    need(type(bindings["min_cases"]) is int and 1 <= bindings["min_cases"] <= 16, "INTEGRATION_COVERAGE_INVALID")
    for binding in operations.values():
        record(binding, "operation actor" + (" verify_status" if isinstance(binding, dict) and "verify_status" in binding else ""))
        need(type(binding.get("verify_status", False)) is bool, "INTEGRATION_STATUS_BINDING_INVALID")
        need(binding["operation"] in ("reserve", "cancel")
             and binding["actor"] in ("operator", "tenant-b"), "BLOCKED_ENDPOINT")
    return manifest


def project_state(body):
    if (set(body) != {"available", "reservations"} or type(body["available"]) is not int
            or not isinstance(body["reservations"], dict)):
        raise ChildFailure("ERROR", "INCOMPLETE_API_PROJECTION")
    for key, value in body["reservations"].items():
        if (not isinstance(key, str) or not isinstance(value, dict) or set(value) != {"quantity", "active"}
                or type(value["quantity"]) is not int or type(value["active"]) is not bool):
            raise ChildFailure("ERROR", "INCOMPLETE_API_PROJECTION")
    return body


def project_result(body):
    if (set(body) != {"accepted", "reservation"} or type(body["accepted"]) is not bool
            or not (body["reservation"] is None or isinstance(body["reservation"], str))):
        raise ChildFailure("ERROR", "INCOMPLETE_API_PROJECTION")
    return body


def request_json(port, operation, token, budget, payload=None):
    if operation not in OPERATIONS or type(port) is not int or not 1 <= port <= 65535:
        raise ChildFailure("BLOCKED", "BLOCKED_ENDPOINT")
    deadline, left = budget
    now = time.monotonic()
    if now >= deadline:
        raise ChildFailure("TIMEOUT", "HTTP_DEADLINE")
    if left <= 0:
        raise ChildFailure("RESOURCE_LIMIT", "HTTP_REQUEST_QUOTA")
    budget[1] -= 1
    method, path = OPERATIONS[operation]
    wire = canonical(payload) if payload is not None else None
    if wire is not None and (len(wire) > 16384 or minimize(payload) != payload):
        raise ChildFailure("BLOCKED", "REQUEST_PRIVACY_POLICY")
    read_deadline = min(deadline, now + 2)
    conn = HTTPConnection("127.0.0.1", port, timeout=max(.01, read_deadline - now))
    try:
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = token
        conn.request(method, path, body=wire, headers=headers)
        response = conn.getresponse()
        if 300 <= response.status < 400:
            raise ChildFailure("BLOCKED", "BLOCKED_REDIRECT")
        if response.getheader("Content-Type") != "application/json":
            raise ChildFailure("ERROR", "HTTP_SCHEMA")
        size = response.getheader("Content-Length")
        if size is None or not size.isascii() or not size.isdecimal():
            raise ChildFailure("ERROR", "HTTP_LENGTH_REQUIRED")
        if int(size) > 65536:
            raise ChildFailure("RESOURCE_LIMIT", "HTTP_RESPONSE_LIMIT")
        data = bytearray()
        while len(data) < int(size):
            if time.monotonic() >= read_deadline:
                raise ChildFailure("TIMEOUT", "HTTP_DEADLINE")
            chunk = response.read1(min(4096, int(size) - len(data)))
            if not chunk:
                raise ChildFailure("ERROR", "HTTP_SCHEMA")
            data.extend(chunk)
        body = bounded_data(json.loads(data))
        if not isinstance(body, dict):
            raise ChildFailure("ERROR", "HTTP_SCHEMA")
        try:
            safe = minimize(body)
        except Exception as exc:
            raise ChildFailure("BLOCKED", "PRIVACY_GUARD_UNAVAILABLE") from exc
        if safe != body:
            raise ChildFailure("BLOCKED", "RESPONSE_DISCLOSURE")
        return response.status, body
    except TimeoutError as exc:
        raise ChildFailure("TIMEOUT", "HTTP_DEADLINE") from exc
    except (ValueError, OSError) as exc:
        raise ChildFailure("ERROR", "HTTP_RESPONSE_INVALID") from exc
    finally:
        conn.close()


@contextmanager
def target(request, spec, manifest, budget):
    if privacy_mode(request.get("privacy_mode")) != "SYNTHETIC_TEST":
        raise ChildFailure("BLOCKED", "PRIVACY_MODE_BLOCKED")
    from .integration_fixture import service, fresh_state
    from .synthetic_data import checked_state
    bindings = spec["bindings"]["actions"]
    capability = request["capability"]

    def invoke(initial, case):
        state = fresh_state(project_state(initial))
        with ExitStack() as stack:
            port, identities = stack.enter_context(service(state, manifest["variant"]))
            if request_json(port, "ready", None, budget) != (200, {"ready": True}):
                raise ChildFailure("BLOCKED", "REQUIRED_SERVICE_UNAVAILABLE")
            if capability == "cross_service":
                if manifest["variant"] == "dependency_missing":
                    raise ChildFailure("BLOCKED", "REQUIRED_SERVICE_UNAVAILABLE")
                other, other_identities = stack.enter_context(
                    service({}, manifest["variant"], upstream=(port, identities["observer"], budget)))
                if request_json(other, "ready", None, budget) != (200, {"ready": True}):
                    raise ChildFailure("BLOCKED", "REQUIRED_SERVICE_UNAVAILABLE")
            observations = []
            before_status, before = request_json(port, "state", identities["observer"], budget)
            if before_status != 200 or project_state(before) != initial:
                raise ChildFailure("ERROR", "PRE_STATE_UNAVAILABLE")
            for step in case:
                binding = bindings[step["action"]]
                status, body = request_json(port, binding["operation"], identities[binding["actor"]], budget, step["args"])
                if status not in (200, 400, 403):
                    raise ChildFailure("ERROR", "HTTP_UNEXPECTED_STATUS")
                state_status, post = request_json(port, "state", identities["observer"], budget)
                if state_status != 200:
                    raise ChildFailure("ERROR", "POST_STATE_UNAVAILABLE")
                projected = project_state(post)
                if len(canonical(projected)) > 8192:
                    raise ChildFailure("RESOURCE_LIMIT", "PROJECTION_LIMIT")
                result = project_result(body)
                if capability == "authorization" or binding.get("verify_status", False):
                    result = dict(result, status=status)
                if capability == "data_integrity":
                    projected = checked_state(projected)
                if capability == "cross_service":
                    second_status, projection = request_json(other, "state", other_identities["observer"], budget)
                    if second_status == 503:
                        raise ChildFailure("BLOCKED", "REQUIRED_SERVICE_UNAVAILABLE")
                    keys = projection.get("reservation_keys")
                    if (second_status != 200 or set(projection) != {"reservation_keys"}
                            or not isinstance(keys, list) or not all(isinstance(k, str) for k in keys)):
                        raise ChildFailure("ERROR", "CROSS_SERVICE_PROJECTION_INCOMPLETE")
                    result = dict(result, reservation_keys=keys)
                observations.append({"post": projected, "result": result})
            return observations
    yield invoke
