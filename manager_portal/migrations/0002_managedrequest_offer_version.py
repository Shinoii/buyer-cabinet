from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("manager_portal", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="managedrequest",
            name="offer_version",
            field=models.PositiveIntegerField(default=0),
        ),
    ]
