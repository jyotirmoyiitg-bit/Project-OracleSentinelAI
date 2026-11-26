import pytest

from acbs_sentinel.license_keys import ACBS_SENTINEL, ALL, LicenseSource, LicenseState

ACBS_LICENSE = LicenseState(
    "valid", "Licensed for ACBS Sentinel, with no end date.", license_id="test", edition="Test",
    products={ACBS_SENTINEL: frozenset({ALL})},
)


@pytest.fixture(autouse=True)
def acbs_license(request, monkeypatch):
    """Every test runs with an ACBS Sentinel license, except tests marked real_license, which check keys themselves."""
    if request.node.get_closest_marker("real_license"):
        return
    monkeypatch.setattr(LicenseSource, "state", lambda self, today=None: ACBS_LICENSE)


def pytest_configure(config):
    config.addinivalue_line("markers", "real_license: read the license key instead of the test license")
