from os import system
@contract(forbids=('subprocess',))
def bad_sub():
    return system('echo pwn')
