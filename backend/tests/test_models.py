import pytest
from sqlalchemy.exc import IntegrityError

from app.models import Business


def cafe():
    return Business(
        email="aine@cafe.example",
        password_hash="not-a-real-hash",
        name="Áine's Café",
        kind="business",
        area="Stoneybatter",
    )


def test_a_saved_business_gets_an_id_and_a_created_time(session):
    business = cafe()
    session.add(business)
    session.commit()

    assert len(business.id) == 36
    assert business.created_at is not None


def test_two_businesses_cannot_share_an_email(session):
    session.add(cafe())
    session.commit()
    session.add(cafe())

    with pytest.raises(IntegrityError):
        session.commit()
