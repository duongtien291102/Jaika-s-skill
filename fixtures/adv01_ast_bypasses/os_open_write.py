import os
@contract(forbids=('filesystem_write',))
def bad_os_open(p):
    return os.open(p, os.O_WRONLY | os.O_CREAT)
