from decimal import Decimal

from django.db.models import Case, Count, DecimalField, ExpressionWrapper, F, FloatField, Max, Min, OuterRef, Prefetch, Subquery, Value, When
from django.contrib.postgres.aggregates import BoolOr
from django.db.models.functions import Cast, Greatest, NullIf

from apps.listings.models import Listing, ListingPriceHistory
from .filters import offer_constraint, ordering_expression
from .models import Property


def matching_offers(params):
    history = ListingPriceHistory.objects.filter(listing_id=OuterRef("pk"))
    money = DecimalField(max_digits=18, decimal_places=2)
    return Listing.objects.filter(offer_constraint(params)).select_related("source").annotate(
        previous_price=Subquery(history.order_by("-captured_at", "-id").values("price")[1:2]),
        initial_price=Subquery(history.order_by("captured_at", "id").values("price")[:1]),
        lowest_price=Subquery(history.order_by("price").values("price")[:1]),
        highest_price=Subquery(history.order_by("-price").values("price")[:1]),
        price_per_m2=ExpressionWrapper(F("price") / NullIf(F("area"), Value(Decimal("0"))), output_field=money),
    ).annotate(
        price_drop_percent=Case(
            When(initial_price__gt=0, price__isnull=False, then=Greatest(Value(0.0), (Cast(F("initial_price"), FloatField()) - Cast(F("price"), FloatField())) * 100.0 / NullIf(Cast(F("initial_price"), FloatField()), Value(0.0)))),
            default=None,
            output_field=FloatField(),
        ),
    )


def property_search(params, include_offers=False):
    offers = matching_offers(params)
    # Aggregate the matching listings in one join rather than repeating the
    # same correlated offer scan for each summary field. All constraints use
    # the same join alias, so different offers cannot satisfy different filters.
    grouped = offers.filter(property_id=OuterRef("pk")).order_by().values("property_id")
    drop = grouped.annotate(drop=Max("price_drop_percent")).values("drop")[:1]
    money = DecimalField(max_digits=18, decimal_places=2)
    unit_price = ExpressionWrapper(
        F("listings__price") / NullIf(F("listings__area"), Value(Decimal("0"))),
        output_field=money,
    )
    queryset = Property.objects.filter(offer_constraint(params, prefix="listings__")).annotate(
        listing_count=Count("listings"),
        min_price=Min("listings__price"),
        matching_area=Max("listings__area"),
        price_per_m2=Min(unit_price),
        price_drop_percent=Subquery(drop),
        last_seen=Max("listings__last_seen_at"),
        has_demo_offers=BoolOr("listings__source__is_demo"),
        has_special_sale=BoolOr(Case(When(listings__sale_method="", then=Value(False)), default=Value(True))),
    ).order_by(ordering_expression(params.get("ordering", "-updated_at")), "id")
    if include_offers:
        queryset = queryset.prefetch_related(Prefetch("listings", queryset=offers.order_by(F("price").asc(nulls_last=True), "id").prefetch_related("price_history"), to_attr="matching_listings"))
    return queryset
