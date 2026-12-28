@contract(forbids=('subprocess',))
def bad_dunder():
    return __import__('subprocess').run(['echo', 'hi'])
