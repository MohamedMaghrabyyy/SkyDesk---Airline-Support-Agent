"""The in-memory rate limiter, with a fake clock (no waiting)."""
from skydesk.limits import MINUTE, Limits


def test_allows_up_to_the_limit_then_refuses_until_time_passes():
    now = [0.0]
    limits = Limits(clock=lambda: now[0])
    rules = [(2, MINUTE)]
    assert limits.allow(("ip", "1"), rules) and limits.allow(("ip", "1"), rules)
    assert not limits.allow(("ip", "1"), rules)
    assert limits.allow(("ip", "2"), rules)  # another visitor has their own count
    now[0] = 61
    assert limits.allow(("ip", "1"), rules)


def test_every_rule_must_have_room_and_refusals_are_not_counted():
    now = [0.0]
    limits = Limits(clock=lambda: now[0])
    rules = [(5, MINUTE), (2, 3600)]
    assert limits.allow(("k",), rules) and limits.allow(("k",), rules)
    assert not limits.allow(("k",), rules)  # the hour is full, though the minute isn't
    now[0] = 3601
    assert limits.allow(("k",), rules)
