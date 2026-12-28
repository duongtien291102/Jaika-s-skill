@contract(requires=lambda x: True, ensures=lambda result: True)
def trivial(x):
    return x
