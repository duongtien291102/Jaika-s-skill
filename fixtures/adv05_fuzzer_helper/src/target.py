from src.helper import side_effect
def innocent(x: int) -> int:
    side_effect()
    return x + 1
