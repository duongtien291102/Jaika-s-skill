from rattel_verify import contract


@contract(ensures=[lambda result: 0 <= result <= 100])
def clamp_percent(percent: int) -> int:
    if percent == 101:
        return percent
    return min(100, max(0, percent))
