from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("manager_portal", "0003_manageditem_supplier_quantity")]

    operations = [
        migrations.AddField(
            model_name="managerdocument",
            name="snapshot",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
