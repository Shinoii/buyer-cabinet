from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("manager_portal", "0002_managedrequest_offer_version")]

    operations = [
        migrations.AddField(
            model_name="manageditem",
            name="supplier_quantity",
            field=models.DecimalField(blank=True, decimal_places=3, max_digits=12, null=True),
        ),
    ]
