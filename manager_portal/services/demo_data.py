"""Seeded demo data for the manager workspace.

The extra requests and employees are explicitly fictional examples. The source
request 853933 uses the user's supplied study JSON and PDF metadata.
"""

from datetime import datetime
from decimal import Decimal

from django.utils import timezone

from cabinet.data_access import load_order_data

from manager_portal.models import (
    ManagedItem,
    Manager,
    ManagerDocument,
    ManagerEvent,
    ManagedRequest,
)

MANAGERS = (
    {
        "slug": "ivanov",
        "full_name": "Иванов Иван Иванович",
        "initials": "ИИ",
        "position": "Менеджер по продажам",
    },
    {
        "slug": "petrov",
        "full_name": "Петров Алексей Андреевич",
        "initials": "ПА",
        "position": "Менеджер по продажам",
    },
    {
        "slug": "smirnova",
        "full_name": "Смирнова Анна Сергеевна",
        "initials": "АС",
        "position": "Менеджер по продажам",
    },
)

DEMO_REQUESTS = (
    {
        "number": "853934",
        "customer_name": "ООО «СтройКомплект»",
        "customer_inn": "7701000001",
        "customer_kpp": "770101001",
        "customer_email": "supply@stroy.example",
        "customer_address": "Москва, учебный адрес, дом 12",
        "stage": ManagedRequest.Stage.MATCHING,
        "payment_status": ManagedRequest.PaymentStatus.NOT_ISSUED,
        "amount_kopecks": 8_450_000,
        "matched_items": 5,
        "total_items": 5,
        "assigned": None,
        "created": "2026-12-19T11:10:00+03:00",
        "item_prefix": "Материалы для объекта",
    },
    {
        "number": "853935",
        "customer_name": "ООО «ТехСнаб»",
        "customer_inn": "7701000002",
        "customer_kpp": "770102001",
        "customer_email": "orders@tehsnab.example",
        "customer_address": "Москва, учебный адрес, дом 24",
        "stage": ManagedRequest.Stage.DECISION_REQUIRED,
        "payment_status": ManagedRequest.PaymentStatus.NOT_ISSUED,
        "amount_kopecks": 24_600_000,
        "matched_items": 12,
        "total_items": 12,
        "assigned": "petrov",
        "created": "2026-12-18T09:00:00+03:00",
        "item_prefix": "Комплектующие для монтажа",
    },
    {
        "number": "853936",
        "customer_name": "ООО «МонтажСервис»",
        "customer_inn": "7701000003",
        "customer_kpp": "770103001",
        "customer_email": "info@montage.example",
        "customer_address": "Тула, учебный адрес, дом 8",
        "stage": ManagedRequest.Stage.PREPARING_SHIPMENT,
        "payment_status": ManagedRequest.PaymentStatus.PAID,
        "amount_kopecks": 11_850_000,
        "matched_items": 7,
        "total_items": 7,
        "assigned": "ivanov",
        "created": "2026-12-17T14:20:00+03:00",
        "item_prefix": "Инженерное оборудование",
    },
    {
        "number": "853937",
        "customer_name": "ООО «ИнжСистемы»",
        "customer_inn": "7701000004",
        "customer_kpp": "770104001",
        "customer_email": "buy@engineering.example",
        "customer_address": "Калуга, учебный адрес, дом 5",
        "stage": ManagedRequest.Stage.MATCHING,
        "payment_status": ManagedRequest.PaymentStatus.NOT_ISSUED,
        "amount_kopecks": 7_640_000,
        "matched_items": 6,
        "total_items": 8,
        "assigned": "smirnova",
        "created": "2026-12-16T10:00:00+03:00",
        "item_prefix": "Трубопроводная арматура",
    },
    {
        "number": "853938",
        "customer_name": "ООО «ГородСтрой»",
        "customer_inn": "7701000005",
        "customer_kpp": "770105001",
        "customer_email": "procurement@gorod.example",
        "customer_address": "Рязань, учебный адрес, дом 3",
        "stage": ManagedRequest.Stage.SUBMITTED,
        "payment_status": ManagedRequest.PaymentStatus.NOT_ISSUED,
        "amount_kopecks": None,
        "matched_items": 0,
        "total_items": 4,
        "assigned": None,
        "created": "2026-12-21T08:30:00+03:00",
        "item_prefix": "Товары для благоустройства",
    },
    {
        "number": "853939",
        "customer_name": "ООО «ПромКомплект»",
        "customer_inn": "7701000006",
        "customer_kpp": "770106001",
        "customer_email": "office@prom.example",
        "customer_address": "Владимир, учебный адрес, дом 16",
        "stage": ManagedRequest.Stage.SHIPPED,
        "payment_status": ManagedRequest.PaymentStatus.PAID,
        "amount_kopecks": 9_200_000,
        "matched_items": 8,
        "total_items": 8,
        "assigned": "petrov",
        "created": "2026-12-15T12:00:00+03:00",
        "item_prefix": "Строительные материалы",
    },
    {
        "number": "853940",
        "customer_name": "ООО «АртСтрой»",
        "customer_inn": "7701000007",
        "customer_kpp": "770107001",
        "customer_email": "zakupki@artstroy.example",
        "customer_address": "Ярославль, учебный адрес, дом 21",
        "stage": ManagedRequest.Stage.MATCHING,
        "payment_status": ManagedRequest.PaymentStatus.NOT_ISSUED,
        "amount_kopecks": 4_800_000,
        "matched_items": 4,
        "total_items": 6,
        "assigned": "ivanov",
        "created": "2026-12-20T15:40:00+03:00",
        "item_prefix": "Материалы для реконструкции",
    },
)

SAMPLE_PRODUCTS = (
    "Труба стальная электросварная",
    "Кран шаровой латунный",
    "Фланец стальной плоский",
    "Муфта соединительная",
    "Кабель силовой медный",
    "Крепёж оцинкованный",
    "Клапан запорный промышленный",
    "Тройник стальной равнопроходной",
    "Изоляционный материал рулонный",
    "Фитинг резьбовой латунный",
    "Переход стальной концентрический",
    "Задвижка клиновая",
)


def _parse_datetime(value: str):
    parsed = datetime.fromisoformat(value)
    if timezone.is_naive(parsed):
        return timezone.make_aware(parsed, timezone.get_current_timezone())
    return parsed


def ensure_demo_data() -> None:
    """Create stable demo manager/request records without overwriting user actions."""
    managers = {}
    for manager_data in MANAGERS:
        manager, _ = Manager.objects.get_or_create(
            slug=manager_data["slug"], defaults=manager_data
        )
        managers[manager.slug] = manager

    source = load_order_data()
    metadata = source.get("demoMetadata", {})
    created_at = _parse_datetime(metadata.get("createdAt", "2026-12-18T10:30:00+03:00"))
    updated_at = _parse_datetime(metadata.get("updatedAt", "2026-12-21T09:30:00+03:00"))

    main_request, created = ManagedRequest.objects.get_or_create(
        number=str(source["number"]),
        defaults={
            "customer_name": source["payer"]["name"],
            "customer_inn": source["payer"].get("inn", ""),
            "customer_kpp": source["payer"].get("kpp", ""),
            "customer_email": source["payer"].get("email", ""),
            "customer_address": source["payer"].get("address", ""),
            "stage": ManagedRequest.Stage.INVOICE_ISSUED,
            "payment_status": ManagedRequest.PaymentStatus.PENDING,
            "amount_kopecks": source.get("totalKopecks"),
            "matched_items": source.get("processedCount", 0),
            "total_items": source.get("totalCount", 0),
            "created_at": created_at,
            "updated_at": updated_at,
        },
    )

    if created or not main_request.items.exists():
        for item_data in source.get("items", []):
            ManagedItem.objects.get_or_create(
                request=main_request,
                position_number=item_data["id"],
                defaults={
                    "customer_name": item_data["clientName"],
                    "supplier_name": item_data.get("supplierName") or "",
                    "supplier_sku": item_data.get("supplierSku") or "",
                    "quantity": Decimal(str(item_data.get("quantity", 1))),
                    "supplier_quantity": (
                        Decimal(str(item_data.get("quantity", 1)))
                        if item_data.get("status") == "matched"
                        else None
                    ),
                    "unit": item_data.get("unit", "шт."),
                    "unit_price_kopecks": item_data.get("unitPriceKopecks"),
                    "line_total_kopecks": item_data.get("lineTotalKopecks"),
                    "shipping_eta": item_data.get("shippingEta") or "",
                    "status": (
                        ManagedItem.Status.MATCHED
                        if item_data.get("status") == "matched"
                        else ManagedItem.Status.PENDING
                    ),
                },
            )

    if not main_request.events.exists():
        ManagerEvent.objects.create(
            request=main_request,
            actor=None,
            action="created",
            title="Получена исходная учебная заявка",
            description="В заявке 10 позиций: 9 подобраны, одна ожидает подбора. Учебный счёт выставлен на 9 подобранных позиций.",
            created_at=created_at,
        )

    for item in DEMO_REQUESTS:
        manager = managers.get(item["assigned"])
        managed_request, created = ManagedRequest.objects.get_or_create(
            number=item["number"],
            defaults={
                "customer_name": item["customer_name"],
                "customer_inn": item["customer_inn"],
                "customer_kpp": item["customer_kpp"],
                "customer_email": item["customer_email"],
                "customer_address": item["customer_address"],
                "stage": item["stage"],
                "payment_status": item["payment_status"],
                "amount_kopecks": item["amount_kopecks"],
                "matched_items": item["matched_items"],
                "total_items": item["total_items"],
                "responsible_manager": manager,
                "created_at": _parse_datetime(item["created"]),
                "updated_at": _parse_datetime(item["created"]),
            },
        )
        if created or not managed_request.items.exists():
            for position in range(1, item["total_items"] + 1):
                matched = position <= item["matched_items"]
                if matched:
                    matched_positions = max(item["matched_items"], 1)
                    base_line_total, remainder = divmod(item["amount_kopecks"] or 0, matched_positions)
                    line_total = base_line_total + (1 if position <= remainder else 0)
                    quantity = Decimal("1")
                    unit_price = line_total
                else:
                    line_total = None
                    quantity = Decimal("1")
                    unit_price = None
                ManagedItem.objects.get_or_create(
                    request=managed_request,
                    position_number=position,
                    defaults={
                        "customer_name": f"{item['item_prefix']} · {SAMPLE_PRODUCTS[(position - 1) % len(SAMPLE_PRODUCTS)]}",
                        "supplier_name": (
                            f"Поставщик {((position - 1) % 3) + 1} · {SAMPLE_PRODUCTS[(position - 1) % len(SAMPLE_PRODUCTS)]}"
                            if matched
                            else ""
                        ),
                        "supplier_sku": f"DEMO-{item['number'][-3:]}-{position:02d}" if matched else "",
                        "quantity": quantity,
                        "supplier_quantity": quantity if matched else None,
                        "unit": "шт.",
                        "unit_price_kopecks": unit_price,
                        "line_total_kopecks": line_total,
                        "shipping_eta": "2–5 рабочих дней после оплаты" if matched else "",
                        "status": ManagedItem.Status.MATCHED if matched else ManagedItem.Status.PENDING,
                    },
                )

        if not managed_request.events.exists():
            ManagerEvent.objects.create(
                request=managed_request,
                actor=manager,
                action="created",
                title="Заявка зарегистрирована",
                description="Демонстрационная заявка добавлена в рабочий список.",
                created_at=managed_request.created_at,
            )

    ManagerDocument.objects.get_or_create(
        document_type=ManagerDocument.DocumentType.INVOICE,
        number=source["invoice"]["number"],
        defaults={
            "request": main_request,
            "title": "Учебный счёт на 9 подобранных позиций",
            "amount_kopecks": source.get("totalKopecks"),
            "created_at": updated_at,
        },
    )
    # The PDF is served from the original materials directory by the view; the
    # FileField intentionally remains empty to avoid duplicating the source file.
    return None
