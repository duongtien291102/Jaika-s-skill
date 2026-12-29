"""Validate the operator-owned v1 registry and the obligations that refer to it."""
from hashlib import sha256
import heapq
import json
import os
from pathlib import Path
import re

ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}\Z")
BUSINESS = {"pbt", "stateful", "discovery"}
CAPABILITIES = {"ast", "contract", "smt", "unittest", "fuzz", *BUSINESS}
MAX_INPUT = 2 * 1024 * 1024


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def digest(value):
    return sha256(canonical(value)).hexdigest()


def need(condition, message):
    if not condition:
        raise ValueError(message)


def record(obj, names):
    need(isinstance(obj, dict) and set(obj) == set(names.split()), "Invalid object fields")


def read_input(root, rel):
    need(isinstance(rel, str) and len(rel) <= 240, "Invalid input path")
    path = Path(rel)
    need(not path.anchor and bool(path.parts) and not any(
        part == ".." or ":" in part or part.endswith((".", " "))
        or (os.name == "nt" and (os.path.isreserved(part) if hasattr(os.path, "isreserved")
                                 else Path(part).is_reserved()))
        for part in path.parts), "Unsafe input path")
    current = root
    for part in path.parts:
        current = current / part
        need(not current.is_symlink() and not getattr(current, "is_junction", lambda: False)(), "Linked input")
    from ..security import is_sensitive_path
    need(not is_sensitive_path(rel), "Sensitive input")
    with current.open("rb") as stream:
        data = stream.read(MAX_INPUT + 1)
    need(len(data) <= MAX_INPUT, "Input exceeds size limit")
    return data


def revision(rule):
    need(isinstance(rule, dict), "Expected rule object")
    payload = dict(rule)
    payload.pop("revision_hash", None)
    return digest(payload)


def identifier(value):
    return isinstance(value, str) and ID.fullmatch(value) is not None


def approval(obj):
    record(obj, "state by")
    need(isinstance(obj["state"], str) and obj["state"] in ("APPROVED", "PENDING"), "Invalid approval")
    need(isinstance(obj["by"], str) and len(obj["by"]) <= 120, "Invalid approver")
    need(obj["state"] != "APPROVED" or bool(obj["by"].strip()), "Missing approver")


def mapping_valid(rule, obligation, oracle, specification, fixture_hash):
    """A derived oracle must map to an explicit statement in the approved file."""
    if not (rule["provenance"] in ("USER_CONFIRMED", "SPEC_DERIVED")
            and rule["approval"] == oracle["approval"]
            and rule["approval"]["state"] == "APPROVED"
            and not rule["assumptions"] and not rule["exceptions"]):
        return False
    mapping = {"fixture": obligation["fixture"], "target": oracle["target"],
               "requires": oracle["requires"], "ensures": oracle["ensures"]}
    if obligation["capability"] in ("unittest", "fuzz"):
        mapping["executable_sha256"] = fixture_hash
    try:
        return (type(specification["version"]) is int and specification["version"] == 1
                and specification["rules"][rule["id"]][str(rule["version"])] == mapping)
    except (KeyError, TypeError):
        return False


def validate(document):
    record(document, "schema_version rules obligations")
    need(type(document["schema_version"]) is int and document["schema_version"] in (1, 2), "Unsupported schema")
    version = document["schema_version"]
    rules = {}
    obligations = {}
    for key in ("rules", "obligations"):
        need(isinstance(document[key], list) and len(document[key]) <= 64, "Too many records")
    for rule in document["rules"]:
        record(rule, "id version revision_hash provenance approval spec spec_hash scope assumptions exceptions")
        need(identifier(rule["id"]) and type(rule["version"]) is int and 0 < rule["version"] <= 100000,
             "Invalid rule version")
        need(rule["revision_hash"] == revision(rule), "Invalid rule revision hash")
        need(rule["provenance"] in ("USER_CONFIRMED", "SPEC_DERIVED", "AI_PROPOSED", "CODE_INFERRED", *(("UNCONFIRMED",) if version == 2 else ())),
             "Invalid provenance")
        approval(rule["approval"])
        need(isinstance(rule["spec"], str) and 1 <= len(rule["spec"]) <= 240, "Invalid spec reference")
        need(isinstance(rule["spec_hash"], str) and re.fullmatch("[a-f0-9]{64}", rule["spec_hash"]),
             "Invalid spec hash")
        need(isinstance(rule["scope"], str) and bool(rule["scope"].strip()), "Missing rule scope")
        for group in ("assumptions", "exceptions"):
            need(isinstance(rule[group], list) and all(isinstance(s, str) and s.strip() for s in rule[group]),
                 "Invalid rule context")
        key = (rule["id"], rule["version"])
        need(key not in rules, "Duplicate or conflicting rule revision")
        rules[key] = rule
    for ob in document["obligations"]:
        record(ob, "id rule version rule_revision required applicable reason capability fixture oracle dependencies budget")
        need(identifier(ob["id"]) and ob["id"] not in obligations, "Invalid or duplicate obligation")
        need(all(isinstance(ob[k], str) and 1 <= len(ob[k]) <= 240 for k in ("fixture", "oracle")),
             "Invalid fixture or oracle")
        need(identifier(ob["rule"]) and type(ob["version"]) is int
             and (ob["rule"], ob["version"]) in rules, "Missing rule revision")
        need(ob["rule_revision"] == rules[(ob["rule"], ob["version"])]["revision_hash"],
             "Obligation rule revision mismatch")
        need(type(ob["required"]) is bool and type(ob["applicable"]) is bool, "Invalid obligation policy")
        need(isinstance(ob["reason"], str) and bool(ob["reason"].strip()), "Missing applicability reason")
        need(isinstance(ob["capability"], str) and identifier(ob["capability"]), "Invalid capability")
        need(version == 2 or ob["capability"] not in BUSINESS, "Business capabilities require registry version 2")
        need(isinstance(ob["dependencies"], list) and all(identifier(k) for k in ob["dependencies"])
             and len(set(ob["dependencies"])) == len(ob["dependencies"]), "Invalid dependencies")
        record(ob["budget"], "seconds")
        need(type(ob["budget"]["seconds"]) is int and 1 <= ob["budget"]["seconds"] <= 120, "Invalid budget")
        obligations[ob["id"]] = ob
    waiting = {}
    dependents = {key: [] for key in obligations}
    ready = []
    for key, ob in obligations.items():
        refs = ob["dependencies"]
        need(all(ref in obligations for ref in refs), "Unknown dependency")
        waiting[key] = len(refs)
        for ref in refs:
            dependents[ref].append(key)
        if not refs:
            heapq.heappush(ready, key)
    order = []
    while ready:
        key = heapq.heappop(ready)
        order.append(obligations[key])
        for other in dependents[key]:
            waiting[other] -= 1
            if waiting[other] == 0:
                heapq.heappush(ready, other)
    need(len(order) == len(obligations), "Dependency cycle")
    return rules, order
