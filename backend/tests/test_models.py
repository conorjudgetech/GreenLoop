import pytest
from sqlalchemy.exc import IntegrityError

from app.models import Business, Listing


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


def test_a_listing_starts_as_a_draft_with_its_seller_and_a_utc_time(session):
    listing = Listing(
        seller=cafe(), title="Keep cups", category="packaging_containers", quantity=12
    )
    session.add(listing)
    session.commit()
    session.expire_all()

    assert (listing.status, listing.seller.name) == ("draft", "Áine's Café")
    assert listing.created_at.utcoffset().total_seconds() == 0
