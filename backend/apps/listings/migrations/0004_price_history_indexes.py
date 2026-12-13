from django.db import migrations, models
from django.contrib.postgres.operations import AddIndexConcurrently


class Migration(migrations.Migration):
    atomic = False
    dependencies = [
        ("listings", "0003_listing_source_inventory_date"),
    ]
    operations = [
        AddIndexConcurrently(
            model_name="listingpricehistory",
            index=models.Index(fields=["listing", "captured_at", "id"], name="listing_history_capture_idx"),
        ),
        AddIndexConcurrently(
            model_name="listingpricehistory",
            index=models.Index(fields=["listing", "price"], name="listing_history_price_idx"),
        ),
    ]
