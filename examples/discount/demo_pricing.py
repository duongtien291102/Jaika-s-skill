def safe_discount(price: float, pct: float) -> float:
    if price < 0:
        raise ValueError("price must be non-negative")
    if pct < 0:
        raise ValueError("discount must be between 0 and 100")
    return price * (1 - pct / 100)
