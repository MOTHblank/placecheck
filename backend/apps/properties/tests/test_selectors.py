from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.listings.models import ListingPriceHistory
from apps.listings.tests.factories import ListingFactory
from apps.properties.selectors import property_search
from apps.properties.tests.factories import PropertyFactory
from apps.sources.tests.factories import SourceFactory


@pytest.mark.django_db
def test_summary_aggregates_only_matching_offers_and_preserves_history():
    property_ = PropertyFactory.create()
    first = ListingFactory.create(property=property_, price="80", area="10")
    second = ListingFactory.create(
        property=property_, price="90", area="30",
        source=SourceFactory.create(is_demo=True), sale_method="auction",
    )
    excluded = [
        ListingFactory.create(property=property_, price="1", area="100", transaction_type="rent"),
        ListingFactory.create(property=property_, price="2", area="200", is_active=False),
        ListingFactory.create(property=property_, price="3", area="300", source=SourceFactory.create(is_published=False)),
    ]
    for listing, price in [(first, "100"), (second, "180"), *[(item, "1000") for item in excluded]]:
        history = ListingPriceHistory.objects.create(listing=listing, price=price)
        ListingPriceHistory.objects.filter(pk=history.pk).update(captured_at=timezone.now() - timedelta(days=1))
        ListingPriceHistory.objects.create(listing=listing, price=listing.price)

    row = property_search({"transaction_type": "sale"}, include_offers=True).get(pk=property_.pk)
    assert row.listing_count == 2
    assert row.min_price == Decimal("80")
    assert row.matching_area == Decimal("30")
    assert row.price_per_m2 == Decimal("3")
    assert row.price_drop_percent == pytest.approx(50)
    assert row.has_demo_offers is True
    assert row.has_special_sale is True
    assert row.last_seen == max(first.last_seen_at, second.last_seen_at)
    assert [offer.pk for offer in row.matching_listings] == [first.pk, second.pk]

    row = property_search({"transaction_type": "sale", "max_price": Decimal("85")}).get(pk=property_.pk)
    assert row.listing_count == 1
    assert row.has_demo_offers is False
    assert row.has_special_sale is False
    assert row.price_drop_percent == pytest.approx(20)


@pytest.mark.django_db
def test_summary_handles_missing_history_and_zero_area():
    listing = ListingFactory.create(price=None, area="0")
    row = property_search({}).get(pk=listing.property_id)
    assert row.listing_count == 1
    assert row.min_price is None
    assert row.price_per_m2 is None
    assert row.price_drop_percent is None
    assert row.has_demo_offers is False
    assert row.has_special_sale is False


@pytest.mark.django_db
def test_history_ties_and_price_drop_ordering():
    first = ListingFactory.create(price="50")
    second = ListingFactory.create(price="80")
    for listing in (first, second):
        earliest = ListingPriceHistory.objects.create(listing=listing, price="100")
        latest = ListingPriceHistory.objects.create(listing=listing, price="200")
        ListingPriceHistory.objects.filter(pk__in=[earliest.pk, latest.pk]).update(captured_at=timezone.now())
    rows = list(property_search({"ordering": "-price_drop"}, include_offers=True))
    assert [row.pk for row in rows] == [first.property_id, second.property_id]
    assert rows[0].price_drop_percent == pytest.approx(50)
    assert rows[0].matching_listings[0].initial_price == Decimal("100")
    assert rows[0].matching_listings[0].previous_price == Decimal("100")
