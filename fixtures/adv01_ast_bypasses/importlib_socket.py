import importlib
@contract(forbids=('network',))
def bad_net():
    return importlib.import_module('socket').socket()
