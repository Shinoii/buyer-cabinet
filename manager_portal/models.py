from django.db import models
from django.utils import timezone


class Manager(models.Model):
    """Demo employee profile; this is not an authenticated user account."""

    class Role(models.TextChoices):
        MANAGER = "manager", "Менеджер"
        CHIEF_MANAGER = "chief_manager", "Главный менеджер"

    slug = models.SlugField(max_length=40, unique=True)
    full_name = models.CharField(max_length=160)
    initials = models.CharField(max_length=8)
    position = models.CharField(max_length=80, default="Менеджер")
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.MANAGER)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("full_name",)

    def __str__(self):
        return self.full_name


class ManagedRequest(models.Model):
    class RequestType(models.TextChoices):
        MAIN = "main", "Основная"
        SUPPLEMENTARY = "supplementary", "Дополнительная"

    class Stage(models.TextChoices):
        SUBMITTED = "submitted", "Заявка получена"
        CHECKING = "checking", "Проверка заявки"
        MATCHING = "matching", "Подбор товаров"
        DECISION_REQUIRED = "decision_required", "Требуется решение покупателя"
        WAITING_CUSTOMER = "waiting_customer", "Ожидается ответ покупателя"
        AGREED = "agreed", "Заказ согласован"
        INVOICE_ISSUED = "invoice_issued", "Счёт выставлен"
        PREPARING_SHIPMENT = "preparing_shipment", "Комплектация"
        SHIPPED = "shipped", "Отгружено"
        DELIVERED = "delivered", "Доставлено"
        CLOSED = "closed", "Закрыта"

    class PaymentStatus(models.TextChoices):
        NOT_ISSUED = "not_issued", "Счёт не выставлен"
        PENDING = "pending", "Ожидает оплаты"
        PAID = "paid", "Оплачено"

    number = models.CharField(max_length=40, unique=True)
    parent_number = models.CharField(max_length=40, blank=True)
    request_type = models.CharField(max_length=20, choices=RequestType.choices, default=RequestType.MAIN)
    customer_name = models.CharField(max_length=180)
    customer_inn = models.CharField(max_length=20, blank=True)
    customer_kpp = models.CharField(max_length=20, blank=True)
    customer_email = models.EmailField(blank=True)
    customer_address = models.CharField(max_length=255, blank=True)
    stage = models.CharField(max_length=32, choices=Stage.choices, default=Stage.SUBMITTED)
    payment_status = models.CharField(
        max_length=20, choices=PaymentStatus.choices, default=PaymentStatus.NOT_ISSUED
    )
    amount_kopecks = models.BigIntegerField(null=True, blank=True)
    matched_items = models.PositiveIntegerField(default=0)
    total_items = models.PositiveIntegerField(default=0)
    offer_version = models.PositiveIntegerField(default=0)
    responsible_manager = models.ForeignKey(
        Manager,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="assigned_requests",
    )
    next_update_at = models.DateTimeField(null=True, blank=True)
    shipment_eta = models.CharField(max_length=120, blank=True)
    shipment_reference = models.CharField(max_length=120, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)
    is_demo = models.BooleanField(default=True)

    class Meta:
        ordering = ("-updated_at", "-created_at")
        indexes = [
            models.Index(fields=("stage", "payment_status"), name="manager_por_stage_84d1d8_idx"),
            models.Index(fields=("responsible_manager", "updated_at"), name="manager_por_respons_0a5d44_idx"),
            models.Index(fields=("request_type", "created_at"), name="manager_por_request_2c8307_idx"),
        ]

    def __str__(self):
        return f"Заявка №{self.number}"

    @property
    def requires_attention(self):
        return self.stage in {
            self.Stage.DECISION_REQUIRED,
            self.Stage.WAITING_CUSTOMER,
        } or self.payment_status == self.PaymentStatus.PENDING

    @property
    def progress_percent(self):
        if not self.total_items:
            return 0
        return round(self.matched_items / self.total_items * 100)


class ManagedItem(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Ожидает подбора"
        MATCHED = "matched", "Подобран"

    request = models.ForeignKey(ManagedRequest, on_delete=models.CASCADE, related_name="items")
    position_number = models.PositiveIntegerField()
    customer_name = models.CharField(max_length=255)
    supplier_name = models.CharField(max_length=255, blank=True)
    supplier_sku = models.CharField(max_length=100, blank=True)
    quantity = models.DecimalField(max_digits=12, decimal_places=3, default=1)
    supplier_quantity = models.DecimalField(
        max_digits=12, decimal_places=3, null=True, blank=True
    )
    unit = models.CharField(max_length=30, default="шт.")
    unit_price_kopecks = models.BigIntegerField(null=True, blank=True)
    line_total_kopecks = models.BigIntegerField(null=True, blank=True)
    shipping_eta = models.CharField(max_length=160, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ("position_number",)
        constraints = [
            models.UniqueConstraint(
                fields=("request", "position_number"), name="unique_request_position"
            )
        ]

    def __str__(self):
        return f"{self.request.number} · позиция {self.position_number}"


class ManagerEvent(models.Model):
    request = models.ForeignKey(
        ManagedRequest, on_delete=models.CASCADE, related_name="events"
    )
    actor = models.ForeignKey(
        Manager, null=True, blank=True, on_delete=models.SET_NULL, related_name="events"
    )
    action = models.CharField(max_length=40, default="note")
    title = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ("-created_at", "-id")


class ManagerDocument(models.Model):
    class DocumentType(models.TextChoices):
        OFFER = "offer", "Коммерческое предложение"
        INVOICE = "invoice", "Счёт"
        SUPPLEMENTARY = "supplementary", "Дополнительная заявка"
        SHIPPING = "shipping", "Документ об отгрузке"
        OTHER = "other", "Другой документ"

    request = models.ForeignKey(
        ManagedRequest, on_delete=models.CASCADE, related_name="documents"
    )
    document_type = models.CharField(max_length=20, choices=DocumentType.choices)
    number = models.CharField(max_length=60)
    title = models.CharField(max_length=180)
    snapshot = models.JSONField(default=dict, blank=True)
    file = models.FileField(upload_to="manager-documents/%Y/%m/", blank=True)
    amount_kopecks = models.BigIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ("-created_at", "-id")
        constraints = [
            models.UniqueConstraint(
                fields=("document_type", "number"), name="unique_manager_document_number"
            )
        ]
