from app.models import Listing


def amount(quantity: int, listing: Listing) -> str:
    title = listing.title[0].lower() + listing.title[1:]
    if listing.unit == "pieces":
        return f"{quantity} {title}"
    return f"{quantity} {listing.unit} {title}"
