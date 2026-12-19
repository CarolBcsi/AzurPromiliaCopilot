import pytest


@pytest.fixture(autouse=True)
def single_claim(request, monkeypatch):
    """
    Tests of the stages before the claim count one claim attempt. stronghold.claim_cleared retries a claim up to
    CLAIM_TRIES times (12-19 PL20320): tests of the retries are marked claim_retries and keep them.
    """
    if request.node.get_closest_marker('claim_retries') is None:
        from tasks.explore.minigames import stronghold

        monkeypatch.setattr(stronghold, 'CLAIM_TRIES', 1)
