import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [
        migrations.CreateModel(
            name="Manager",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("slug", models.SlugField(max_length=40, unique=True)),
                ("full_name", models.CharField(max_length=160)),
                ("initials", models.CharField(max_length=8)),
                ("position", models.CharField(default="Менеджер", max_length=80)),
                ("role", models.CharField(choices=[("manager", "Менеджер"), ("chief_manager", "Главный менеджер")], default="manager", max_length=20)),
                ("is_active", models.BooleanField(default=True)),
            ],
            options={"ordering": ("full_name",)},
        ),
        migrations.CreateModel(
            name="ManagedRequest",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("number", models.CharField(max_length=40, unique=True)),
                ("parent_number", models.CharField(blank=True, max_length=40)),
                ("request_type", models.CharField(choices=[("main", "Основная"), ("supplementary", "Дополнительная")], default="main", max_length=20)),
                ("customer_name", models.CharField(max_length=180)),
                ("customer_inn", models.CharField(blank=True, max_length=20)),
                ("customer_kpp", models.CharField(blank=True, max_length=20)),
                ("customer_email", models.EmailField(blank=True, max_length=254)),
                ("customer_address", models.CharField(blank=True, max_length=255)),
                ("stage", models.CharField(choices=[("submitted", "Заявка получена"), ("checking", "Проверка заявки"), ("matching", "Подбор товаров"), ("decision_required", "Требуется решение покупателя"), ("waiting_customer", "Ожидается ответ покупателя"), ("agreed", "Заказ согласован"), ("invoice_issued", "Счёт выставлен"), ("preparing_shipment", "Комплектация"), ("shipped", "Отгружено"), ("delivered", "Доставлено"), ("closed", "Закрыта")], default="submitted", max_length=32)),
                ("payment_status", models.CharField(choices=[("not_issued", "Счёт не выставлен"), ("pending", "Ожидает оплаты"), ("paid", "Оплачено")], default="not_issued", max_length=20)),
                ("amount_kopecks", models.BigIntegerField(blank=True, null=True)),
                ("matched_items", models.PositiveIntegerField(default=0)),
                ("total_items", models.PositiveIntegerField(default=0)),
                ("next_update_at", models.DateTimeField(blank=True, null=True)),
                ("shipment_eta", models.CharField(blank=True, max_length=120)),
                ("shipment_reference", models.CharField(blank=True, max_length=120)),
                ("created_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("updated_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("is_demo", models.BooleanField(default=True)),
                ("responsible_manager", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="assigned_requests", to="manager_portal.manager")),
            ],
            options={"ordering": ("-updated_at", "-created_at")},
        ),
        migrations.AddIndex(model_name="managedrequest", index=models.Index(fields=["stage", "payment_status"], name="manager_por_stage_84d1d8_idx")),
        migrations.AddIndex(model_name="managedrequest", index=models.Index(fields=["responsible_manager", "updated_at"], name="manager_por_respons_0a5d44_idx")),
        migrations.AddIndex(model_name="managedrequest", index=models.Index(fields=["request_type", "created_at"], name="manager_por_request_2c8307_idx")),
        migrations.CreateModel(
            name="ManagedItem",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("position_number", models.PositiveIntegerField()),
                ("customer_name", models.CharField(max_length=255)),
                ("supplier_name", models.CharField(blank=True, max_length=255)),
                ("supplier_sku", models.CharField(blank=True, max_length=100)),
                ("quantity", models.DecimalField(decimal_places=3, default=1, max_digits=12)),
                ("unit", models.CharField(default="шт.", max_length=30)),
                ("unit_price_kopecks", models.BigIntegerField(blank=True, null=True)),
                ("line_total_kopecks", models.BigIntegerField(blank=True, null=True)),
                ("shipping_eta", models.CharField(blank=True, max_length=160)),
                ("status", models.CharField(choices=[("pending", "Ожидает подбора"), ("matched", "Подобран")], default="pending", max_length=12)),
                ("updated_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("request", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="items", to="manager_portal.managedrequest")),
            ],
            options={"ordering": ("position_number",)},
        ),
        migrations.AddConstraint(model_name="manageditem", constraint=models.UniqueConstraint(fields=("request", "position_number"), name="unique_request_position")),
        migrations.CreateModel(
            name="ManagerEvent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("action", models.CharField(default="note", max_length=40)),
                ("title", models.CharField(max_length=180)),
                ("description", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(db_index=True, default=django.utils.timezone.now)),
                ("actor", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="events", to="manager_portal.manager")),
                ("request", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="events", to="manager_portal.managedrequest")),
            ],
            options={"ordering": ("-created_at", "-id")},
        ),
        migrations.CreateModel(
            name="ManagerDocument",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("document_type", models.CharField(choices=[("offer", "Коммерческое предложение"), ("invoice", "Счёт"), ("supplementary", "Дополнительная заявка"), ("shipping", "Документ об отгрузке"), ("other", "Другой документ")], max_length=20)),
                ("number", models.CharField(max_length=60)),
                ("title", models.CharField(max_length=180)),
                ("file", models.FileField(blank=True, upload_to="manager-documents/%Y/%m/")),
                ("amount_kopecks", models.BigIntegerField(blank=True, null=True)),
                ("created_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("request", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="documents", to="manager_portal.managedrequest")),
            ],
            options={"ordering": ("-created_at", "-id")},
        ),
        migrations.AddConstraint(model_name="managerdocument", constraint=models.UniqueConstraint(fields=("document_type", "number"), name="unique_manager_document_number")),
    ]
