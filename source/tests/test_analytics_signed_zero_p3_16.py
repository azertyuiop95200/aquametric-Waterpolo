# P3-34 : écart écrit à la française (« +0,4 », « ±0,0 ») ; mêmes cas, même exigence qu’avant.
from analytics.report import signed1


def test_signed_one_decimal_never_prints_minus_zero_p3_16():
    assert signed1(-0.04) == '±0,0' and signed1(0.03) == '±0,0' and signed1(0) == '±0,0'
    assert signed1(0.4) == '+0,4' and signed1(-1.26) == '-1,3'
