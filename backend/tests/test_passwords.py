from app.auth import check_password, hash_password

PASSWORD = "harbour-lantern-42"


def test_the_right_password_matches_its_hash():
    assert check_password(PASSWORD, hash_password(PASSWORD))


def test_a_wrong_password_does_not_match():
    assert not check_password("wrong-password", hash_password(PASSWORD))


def test_the_hash_does_not_contain_the_password():
    password_hash = hash_password(PASSWORD)

    assert password_hash.startswith("$2b$")
    assert PASSWORD not in password_hash


def test_the_same_password_gets_a_different_hash_each_time():
    assert hash_password(PASSWORD) != hash_password(PASSWORD)


def test_a_password_longer_than_72_bytes_never_matches():
    assert not check_password("é" * 37, hash_password(PASSWORD))
