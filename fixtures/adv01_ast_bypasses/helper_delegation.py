import socket
def _helper():
    return socket.socket()
@contract(forbids=('network',))
def bad_delegate():
    return _helper()
