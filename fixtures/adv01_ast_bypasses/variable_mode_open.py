@contract(forbids=('filesystem_write',))
def bad_write(p):
    m = 'w'
    return open(p, m)
