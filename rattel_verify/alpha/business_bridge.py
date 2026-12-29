"""Project-side bridge. Its output is data, never a Rattel verdict."""
import contextlib
import hashlib
import os
import json
from pathlib import Path
import sys

from .schema import canonical
from .business_spec import bounded_data


def serve(filename, checksum):
    with os.fdopen(os.dup(sys.stdout.fileno()), "wb") as wire:
        os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
        return serve_fixture(filename, checksum, wire)


def serve_fixture(filename, checksum, wire):
    from ..trust import reviewed_callable
    if not reviewed_callable(checksum):
        return 87
    with contextlib.redirect_stdout(sys.stderr):
        path = Path(filename)
        source = path.read_bytes()
        if hashlib.sha256(source).hexdigest() != checksum:
            return 87
        scope = {"__name__": "__rattel_fixture__", "__file__": str(path)}
        # This file is explicitly approved by the operator. STS stays data-only.
        code = compile(source, str(path), "exec")
        exec(code, scope)
        transition = scope["transition"]
        for raw in iter(lambda: sys.stdin.buffer.readline(32769), b""):
            if len(raw) > 32768:
                return 88
            request = json.loads(raw)
            state = request["state"]
            observations = []
            for step in request["trace"]:
                observation = transition(state, step["action"], step["args"])
                bounded_data(observation)
                if not isinstance(observation, dict) or set(observation) != {"post", "result"}:
                    return 88
                observations.append(observation)
                # Prevent later mutations from rewriting already observed states.
                observation = json.loads(canonical(observation))
                observations[-1] = observation
                state = observation["post"]
            output = canonical(observations)
            if len(output) > 32768:
                return 88
            wire.write(output + b"\n")
            wire.flush()
    return 0


def main():
    try:
        return serve(*sys.argv[2:])
    except MemoryError:
        return 86
    except Exception:
        return 88
