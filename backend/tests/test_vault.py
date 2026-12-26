import pytest

from app import vault
from app.config import get_settings
from app.vault import VaultError, seal, unseal

SECRET = "123456:ABC-DEF بوت 🤖"


def use_key(monkeypatch, key):
    settings = get_settings().model_copy(update={"encryption_key": key})
    monkeypatch.setattr(vault, "get_settings", lambda: settings)


def test_opens_what_it_sealed():
    one, two = seal(SECRET), seal(SECRET)
    assert one != two
    assert unseal(one) == unseal(two) == SECRET
    assert SECRET.encode() not in one


@pytest.mark.parametrize("place", [0, 5, 20, -1])
def test_notices_changes(place):
    sealed = bytearray(seal(SECRET))
    sealed[place] ^= 1
    with pytest.raises(VaultError):
        unseal(bytes(sealed))


def test_needs_the_same_key(monkeypatch):
    sealed = seal(SECRET)
    use_key(monkeypatch, "another key that is long enough, 0123456789")
    with pytest.raises(VaultError) as caught:
        unseal(sealed)
    assert SECRET not in str(caught.value)
    assert "another key" not in str(caught.value)


@pytest.mark.parametrize("key", ["", "short"])
def test_a_missing_key_says_what_to_do(monkeypatch, key):
    use_key(monkeypatch, key)
    with pytest.raises(VaultError, match="make setup"):
        seal(SECRET)
