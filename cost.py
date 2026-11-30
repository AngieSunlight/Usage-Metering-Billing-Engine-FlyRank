from pricing import MICRO, MILLION, TOKEN_RATES


def token_cost_micro(breakdown: dict) -> int:
    numerator = sum(breakdown.get(field, 0) * rate for field, rate in TOKEN_RATES.items())
    return (numerator + MILLION // 2) // MILLION  # integer round-half-up


def format_micro(micro: int) -> str:
    return f"{micro // MICRO}.{micro % MICRO:06d}"