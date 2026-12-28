from rattel_verify import contract


@contract(ensures=lambda result, x: result == x + 1)
def add(x: int):
    return x + 1
