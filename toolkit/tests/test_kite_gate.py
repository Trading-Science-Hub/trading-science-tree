"""gate.yaml broker.kite_connect and the Kite Connect client name the same read-only paths (ADR-0015).

The client checks its own copy because gate.yaml stays here: the group is exported to
data-platform without it. This test is what keeps the two equal.
"""

from trading_india.portfolio import kite_connect as kc
from tst import gate


def test_the_client_reads_exactly_what_the_gate_allows():
    pol = gate.broker_policy()["kite_connect"]
    assert list(kc.READ_ONLY) == pol["read_only"]
    assert kc.SESSION == pol["session"] and kc.BASE_URL == pol["base_url"]
    assert set(kc.FILES) <= set(kc.READ_ONLY), "every pulled endpoint is on the list"


def test_no_listed_path_can_trade():
    for path in kc.READ_ONLY:
        assert not any(w in path for w in ("place", "modify", "cancel", "regular", "amo", "alerts")), path
