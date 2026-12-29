"""Synthetic single-SKU inventory, with state supplied explicitly for each scenario."""


def transition(state, action, args):
    key = args["key"]
    reservations = dict(state["reservations"])
    available = state["available"]
    existing = reservations.get(key)
    accepted = False
    if action == "reserve":
        quantity = args["quantity"]
        if existing:
            accepted = existing["quantity"] == quantity
        elif 0 < quantity <= available:
            reservations[key] = {"quantity": quantity, "active": True}
            available -= quantity
            accepted = True
    elif action == "cancel":
        if existing and existing["active"]:
            available += existing["quantity"]
            reservations[key] = {"quantity": existing["quantity"], "active": False}
            accepted = True
    else:
        raise ValueError("Unknown action")
    return {"post": {"available": available, "reservations": reservations},
            "result": {"accepted": accepted, "reservation": key if accepted else None}}
