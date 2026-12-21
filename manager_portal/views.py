from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from manager_portal.models import (
    ManagedItem,
    Manager,
    ManagerDocument,
    ManagerEvent,
    ManagedRequest,
)
from manager_portal.services.assignments import (
    begin_offer_revision,
    change_stage,
    claim_request,
    update_request_item,
)
from manager_portal.services.demo_data import ensure_demo_data

REQUESTS_PER_PAGE = 10

STAGE_FILTERS = [("", "Все этапы"), *ManagedRequest.Stage.choices]
PAYMENT_FILTERS = [("", "Любой статус оплаты"), *ManagedRequest.PaymentStatus.choices]
SORT_OPTIONS = (
    ("activity_desc", "Последняя активность · новые сначала"),
    ("activity_asc", "Последняя активность · старые сначала"),
    ("amount_desc", "Сначала дорогие"),
    ("amount_asc", "Сначала недорогие"),
    ("created_desc", "Сначала новые заявки"),
    ("created_asc", "Сначала старые заявки"),
)

ACTION_LABELS = {
    "created": "Заявка зарегистрирована",
    "claimed": "Заявка взята в работу",
    "item_matched": "Подбор товара",
    "stage_changed": "Изменение этапа",
    "offer_revision_started": "Новая редакция предложения",
    "payment_received": "Получена оплата",
    "invoice_issued": "Выставлен счёт",
    "shipment_updated": "Обновлена отгрузка",
}


def _get_current_manager(request):
    slug = request.session.get("demo_manager_slug")
    if not slug:
        return None
    return Manager.objects.filter(slug=slug, is_active=True).first()


def _require_manager(request):
    ensure_demo_data()
    manager = _get_current_manager(request)
    if manager is None:
        return None
    return manager


def _manager_context(manager, active_page, **extra):
    return {
        "current_manager": manager,
        "active_page": active_page,
        "free_request_count": ManagedRequest.objects.filter(responsible_manager__isnull=True).count(),
        **extra,
    }


def _money(kopecks):
    if kopecks is None:
        return None
    rubles = Decimal(kopecks) / Decimal(100)
    return f"{rubles:,.2f}".replace(",", " ").replace(".", ",") + " ₽"


def _parse_amount(raw):
    if not raw:
        return None
    try:
        return int((Decimal(raw.replace(" ", "").replace(",", ".")) * 100).quantize(Decimal("1")))
    except (InvalidOperation, AttributeError):
        return None


def _queryset_with_filters(request, current_manager, scope="all"):
    queryset = ManagedRequest.objects.select_related("responsible_manager").all()
    if scope == "mine":
        queryset = queryset.filter(responsible_manager=current_manager)
    elif scope == "free":
        queryset = queryset.filter(responsible_manager__isnull=True)
    elif scope == "others":
        queryset = queryset.exclude(responsible_manager__isnull=True).exclude(
            responsible_manager=current_manager
        )

    params = request.GET
    search = params.get("q", "").strip()
    stage = params.get("stage", "").strip()
    payment = params.get("payment", "").strip()
    manager_slug = params.get("manager", "").strip()
    amount_min = _parse_amount(params.get("amount_min", ""))
    amount_max = _parse_amount(params.get("amount_max", ""))
    date_from = params.get("date_from", "").strip()
    date_to = params.get("date_to", "").strip()

    if search:
        queryset = queryset.filter(
            Q(number__icontains=search)
            | Q(customer_name__icontains=search)
            | Q(parent_number__icontains=search)
        )
    if stage in dict(ManagedRequest.Stage.choices):
        queryset = queryset.filter(stage=stage)
    if payment in dict(ManagedRequest.PaymentStatus.choices):
        queryset = queryset.filter(payment_status=payment)
    if manager_slug == "free":
        queryset = queryset.filter(responsible_manager__isnull=True)
    elif manager_slug:
        queryset = queryset.filter(responsible_manager__slug=manager_slug)
    if amount_min is not None:
        queryset = queryset.filter(amount_kopecks__gte=amount_min)
    if amount_max is not None:
        queryset = queryset.filter(amount_kopecks__lte=amount_max)
    try:
        valid_date_from = date.fromisoformat(date_from) if date_from else None
    except ValueError:
        valid_date_from = None
    try:
        valid_date_to = date.fromisoformat(date_to) if date_to else None
    except ValueError:
        valid_date_to = None
    if valid_date_from:
        queryset = queryset.filter(created_at__date__gte=valid_date_from)
    if valid_date_to:
        queryset = queryset.filter(created_at__date__lte=valid_date_to)

    sort = params.get("sort", "activity_desc")
    sort_fields = {
        "activity_desc": ("-updated_at", "-created_at"),
        "activity_asc": ("updated_at", "created_at"),
        "amount_desc": ("-amount_kopecks", "-updated_at"),
        "amount_asc": ("amount_kopecks", "-updated_at"),
        "created_desc": ("-created_at",),
        "created_asc": ("created_at",),
    }
    if sort not in sort_fields:
        sort = "activity_desc"

    # Requests needing an immediate action are prioritized before the chosen sort.
    prioritize = params.get("prioritize", "1") == "1"
    if prioritize:
        rows = list(queryset)
        attention_stages = {
            ManagedRequest.Stage.DECISION_REQUIRED,
            ManagedRequest.Stage.WAITING_CUSTOMER,
        }
        rows.sort(
            key=lambda row: (
                0 if row.stage in attention_stages or row.payment_status == ManagedRequest.PaymentStatus.PENDING else 1,
                _sort_value(row, sort),
            )
        )
    else:
        rows = list(queryset.order_by(*sort_fields[sort]))

    for row in rows:
        row.amount_label = _money(row.amount_kopecks)
        row.is_free = row.responsible_manager_id is None
        row.can_edit_for_current_manager = row.responsible_manager_id == current_manager.id
        row.needs_attention = row.requires_attention
    return rows, sort, prioritize


def _sort_value(row, sort):
    if sort == "amount_desc":
        return -(row.amount_kopecks if row.amount_kopecks is not None else -1)
    if sort == "amount_asc":
        return row.amount_kopecks if row.amount_kopecks is not None else 10**30
    if sort == "activity_asc":
        return row.updated_at
    if sort == "created_desc":
        return -row.created_at.timestamp()
    if sort == "created_asc":
        return row.created_at.timestamp()
    return -row.updated_at.timestamp()


@require_GET
def manager_entry(request):
    ensure_demo_data()
    managers = Manager.objects.filter(is_active=True)
    current_manager = _get_current_manager(request)
    return render(
        request,
        "manager/entry.html",
        {
            "managers": managers,
            "current_manager": current_manager,
            "active_page": "entry",
        },
    )


@require_POST
def select_manager(request):
    ensure_demo_data()
    slug = request.POST.get("manager", "").strip()
    manager = get_object_or_404(Manager, slug=slug, is_active=True)
    request.session["demo_manager_slug"] = manager.slug
    request.session.modified = True
    messages.success(request, f"Вы вошли в демо-режим: {manager.full_name}.")
    return redirect("manager_portal:dashboard")


@require_POST
def change_manager(request):
    request.session.pop("demo_manager_slug", None)
    request.session.modified = True
    return redirect("manager_portal:entry")


@require_GET
def dashboard(request):
    manager = _require_manager(request)
    if manager is None:
        return redirect("manager_portal:entry")

    all_requests = ManagedRequest.objects.all()
    my_requests = all_requests.filter(responsible_manager=manager)
    free_requests = all_requests.filter(responsible_manager__isnull=True)
    attention_requests = my_requests.filter(
        Q(
            stage__in=[
                ManagedRequest.Stage.MATCHING,
                ManagedRequest.Stage.DECISION_REQUIRED,
                ManagedRequest.Stage.WAITING_CUSTOMER,
                ManagedRequest.Stage.PREPARING_SHIPMENT,
            ]
        )
        | Q(payment_status=ManagedRequest.PaymentStatus.PENDING)
    )
    payment_requests = my_requests.filter(payment_status=ManagedRequest.PaymentStatus.PENDING)
    tasks = my_requests.filter(
        Q(
            stage__in=[
                ManagedRequest.Stage.MATCHING,
                ManagedRequest.Stage.DECISION_REQUIRED,
                ManagedRequest.Stage.WAITING_CUSTOMER,
                ManagedRequest.Stage.PREPARING_SHIPMENT,
                ManagedRequest.Stage.SHIPPED,
            ]
        )
        | Q(payment_status=ManagedRequest.PaymentStatus.PENDING)
    ).select_related("responsible_manager").order_by("updated_at")[:6]
    recent_events = ManagerEvent.objects.select_related(
        "actor", "request"
    ).order_by("-created_at")[:8]
    latest_requests = ManagedRequest.objects.select_related(
        "responsible_manager"
    ).order_by("-created_at")[:6]

    return render(
        request,
        "manager/dashboard.html",
        _manager_context(
            manager,
            "dashboard",
            total_request_count=all_requests.count(),
            free_request_count=free_requests.count(),
            my_request_count=my_requests.count(),
            attention_count=attention_requests.count(),
            payment_count=payment_requests.count(),
            tasks=tasks,
            recent_events=recent_events,
            latest_requests=latest_requests,
        ),
    )


@require_GET
def request_list(request):
    manager = _require_manager(request)
    if manager is None:
        return redirect("manager_portal:entry")
    scope = request.GET.get("scope", "all")
    if scope not in {"all", "mine", "free", "others"}:
        scope = "all"
    rows, sort, prioritize = _queryset_with_filters(request, manager, scope)
    paginator = Paginator(rows, REQUESTS_PER_PAGE)
    page_obj = paginator.get_page(request.GET.get("page"))
    page_links = []
    for page_number in paginator.page_range:
        page_params = request.GET.copy()
        page_params["page"] = str(page_number)
        page_links.append({"number": page_number, "query": page_params.urlencode()})
    managers = Manager.objects.filter(is_active=True)
    context = _manager_context(
        manager,
        "requests" if scope != "mine" else "my_requests",
        page_obj=page_obj,
        page_links=page_links,
        requests=page_obj.object_list,
        managers=managers,
        stage_filters=STAGE_FILTERS,
        payment_filters=PAYMENT_FILTERS,
        sort_options=SORT_OPTIONS,
        scope=scope,
        current_sort=sort,
        prioritize=prioritize,
        query_params=request.GET.copy(),
    )
    return render(request, "manager/request_list.html", context)


@require_GET
def my_requests(request):
    params = request.GET.copy()
    params["scope"] = "mine"
    query = params.urlencode()
    return redirect(f"{reverse('manager_portal:request_list')}?{query}")


@require_GET
def request_detail(request, request_number):
    manager = _require_manager(request)
    if manager is None:
        return redirect("manager_portal:entry")
    request_record = get_object_or_404(
        ManagedRequest.objects.select_related("responsible_manager").prefetch_related(
            "items", "events__actor", "documents"
        ),
        number=request_number,
    )
    items = list(request_record.items.all())
    for item in items:
        item.unit_price_label = _money(item.unit_price_kopecks)
        item.line_total_label = _money(item.line_total_kopecks)
        item.supplier_quantity_display = item.supplier_quantity or item.quantity
    documents = list(request_record.documents.all())
    for doc in documents:
        doc.amount_label = _money(doc.amount_kopecks)
    can_edit = request_record.responsible_manager_id == manager.id
    can_claim = request_record.responsible_manager_id is None
    events = request_record.events.all()[:30]
    return render(
        request,
        "manager/request_detail.html",
        _manager_context(
            manager,
            "requests",
            managed_request=request_record,
            items=items,
            can_edit=can_edit,
            can_claim=can_claim,
            is_read_only=not can_edit and not can_claim,
            events=events,
            documents=documents,
            total_amount_label=_money(request_record.amount_kopecks),
        ),
    )


@require_POST
def claim(request, request_number):
    manager = _require_manager(request)
    if manager is None:
        return redirect("manager_portal:entry")
    get_object_or_404(ManagedRequest, number=request_number)
    success, updated_record = claim_request(request_number, manager)
    if success:
        messages.success(request, f"Заявка №{request_number} закреплена за вами.")
    elif updated_record.responsible_manager_id == manager.id:
        messages.info(request, "Эта заявка уже закреплена за вами.")
    else:
        owner = updated_record.responsible_manager.full_name if updated_record.responsible_manager else "другим менеджером"
        messages.warning(request, f"Заявку уже забрал {owner}. Изменения не сохранены.")
    return redirect("manager_portal:request_detail", request_number=request_number)


@require_POST
def save_item(request, request_number, item_id):
    manager = _require_manager(request)
    if manager is None:
        return redirect("manager_portal:entry")
    request_record = get_object_or_404(ManagedRequest, number=request_number)
    item = get_object_or_404(ManagedItem, pk=item_id, request=request_record)
    if request_record.responsible_manager_id != manager.id:
        return HttpResponseForbidden("Изменять заявку может только ответственный менеджер.")

    supplier_name = request.POST.get("supplier_name", "").strip()
    supplier_sku = request.POST.get("supplier_sku", "").strip()
    supplier_quantity = request.POST.get("supplier_quantity", "").strip()
    unit_price = request.POST.get("unit_price", "").strip()
    shipping_eta = request.POST.get("shipping_eta", "").strip()
    try:
        quantity_value = Decimal(supplier_quantity.replace(",", "."))
        price_value = Decimal(unit_price.replace(" ", "").replace(",", "."))
        if (
            not quantity_value.is_finite()
            or not price_value.is_finite()
            or quantity_value <= 0
            or quantity_value > Decimal("1000000")
            or quantity_value.as_tuple().exponent < -3
            or price_value < 0
            or price_value > Decimal("100000000")
            or price_value.as_tuple().exponent < -2
        ):
            raise InvalidOperation
        if (
            not supplier_name
            or len(supplier_name) > 255
            or len(supplier_sku) > 100
            or len(shipping_eta) > 160
        ):
            raise ValueError
    except (InvalidOperation, ValueError):
        messages.error(request, "Проверьте наименование, количество, цену и срок отгрузки.")
        return redirect("manager_portal:request_detail", request_number=request_number)

    try:
        update_request_item(
            request_record,
            item,
            manager,
            {
                "supplier_name": supplier_name,
                "supplier_sku": supplier_sku,
                "supplier_quantity": str(quantity_value),
                "unit_price": str(price_value),
                "shipping_eta": shipping_eta,
            },
        )
    except (PermissionError, ValueError) as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"Позиция №{item.position_number} сохранена.")
    return redirect("manager_portal:request_detail", request_number=request_number)


@require_POST
def change_request_stage(request, request_number):
    manager = _require_manager(request)
    if manager is None:
        return redirect("manager_portal:entry")
    request_record = get_object_or_404(ManagedRequest, number=request_number)
    if request_record.responsible_manager_id != manager.id:
        return HttpResponseForbidden("Изменять заявку может только ответственный менеджер.")

    action = request.POST.get("action", "")
    actions = {
        "start_check": (
            ManagedRequest.Stage.CHECKING,
            "Начата проверка заявки",
            "Менеджер приступил к проверке исходных данных.",
        ),
        "start_matching": (
            ManagedRequest.Stage.MATCHING,
            "Начат подбор товаров",
            "Менеджер приступил к подбору товаров поставщиков.",
        ),
        "prepare_offer": (
            ManagedRequest.Stage.DECISION_REQUIRED,
            "Предложение подготовлено",
            "Покупателю доступно предложение по подобранным позициям.",
        ),
        "simulate_approval": (
            ManagedRequest.Stage.AGREED,
            "Покупатель подтвердил предложение (демо)",
            "Демонстрационное действие для просмотра следующего этапа.",
        ),
        "start_shipment": (
            ManagedRequest.Stage.PREPARING_SHIPMENT,
            "Начата комплектация заказа",
            "Заказ передан на комплектацию.",
        ),
        "mark_shipped": (
            ManagedRequest.Stage.SHIPPED,
            "Заказ отгружен",
            "Менеджер отметил отгрузку заказа.",
        ),
        "mark_delivered": (
            ManagedRequest.Stage.DELIVERED,
            "Заказ доставлен",
            "Менеджер отметил доставку заказа.",
        ),
    }
    allowed_from = {
        "start_check": {ManagedRequest.Stage.SUBMITTED},
        "start_matching": {ManagedRequest.Stage.CHECKING, ManagedRequest.Stage.SUBMITTED},
        "prepare_offer": {ManagedRequest.Stage.MATCHING},
        "simulate_approval": {ManagedRequest.Stage.DECISION_REQUIRED},
        "start_shipment": {ManagedRequest.Stage.INVOICE_ISSUED},
        "mark_shipped": {ManagedRequest.Stage.PREPARING_SHIPMENT},
        "mark_delivered": {ManagedRequest.Stage.SHIPPED},
        "start_offer_revision": {
            ManagedRequest.Stage.DECISION_REQUIRED,
            ManagedRequest.Stage.AGREED,
        },
    }
    if action == "start_offer_revision":
        action_data = (ManagedRequest.Stage.MATCHING, "Начата новая редакция предложения", "")
    else:
        action_data = actions.get(action)
    if not action_data:
        messages.error(request, "Неизвестное действие.")
        return redirect("manager_portal:request_detail", request_number=request_number)
    if request_record.stage not in allowed_from.get(action, set()):
        messages.error(request, "Это действие недоступно на текущем этапе заявки.")
        return redirect("manager_portal:request_detail", request_number=request_number)
    if action == "prepare_offer" and request_record.matched_items == 0:
        messages.error(request, "Нельзя подготовить предложение без подобранных позиций.")
        return redirect("manager_portal:request_detail", request_number=request_number)
    if action == "start_shipment" and request_record.payment_status != ManagedRequest.PaymentStatus.PAID:
        messages.error(request, "Комплектация доступна только после подтверждения оплаты.")
        return redirect("manager_portal:request_detail", request_number=request_number)
    if action in {"mark_shipped", "mark_delivered"} and request_record.payment_status != ManagedRequest.PaymentStatus.PAID:
        messages.error(request, "Отгрузка недоступна до подтверждения оплаты.")
        return redirect("manager_portal:request_detail", request_number=request_number)
    try:
        if action == "start_offer_revision":
            begin_offer_revision(request_record, manager)
        else:
            require_paid = action in {"start_shipment", "mark_shipped", "mark_delivered"}
            with transaction.atomic():
                locked_request = change_stage(
                    request_record,
                    manager,
                    *action_data,
                    allowed_from=allowed_from.get(action, set()),
                    require_paid=require_paid,
                )
                if action == "prepare_offer":
                    locked_request.offer_version += 1
                    locked_request.save(update_fields=("offer_version",))
                    document_number = f"KP-{locked_request.number}-{locked_request.offer_version}"
                    matched_items = locked_request.items.filter(
                        status=ManagedItem.Status.MATCHED
                    ).order_by("position_number")
                    offer_snapshot = {
                        "items": [
                            {
                                "position_number": item.position_number,
                                "customer_name": item.customer_name,
                                "supplier_name": item.supplier_name,
                                "supplier_sku": item.supplier_sku,
                                "quantity": str(item.quantity),
                                "supplier_quantity_display": str(item.supplier_quantity or item.quantity),
                                "unit": item.unit,
                                "unit_price_kopecks": item.unit_price_kopecks,
                                "line_total_kopecks": item.line_total_kopecks,
                                "shipping_eta": item.shipping_eta,
                            }
                            for item in matched_items
                        ]
                    }
                    ManagerDocument.objects.get_or_create(
                        document_type=ManagerDocument.DocumentType.OFFER,
                        number=document_number,
                        defaults={
                            "request": locked_request,
                            "title": (
                                f"Коммерческое предложение по заявке №{locked_request.number} "
                                f"(редакция {locked_request.offer_version})"
                            ),
                            "amount_kopecks": locked_request.amount_kopecks,
                            "snapshot": offer_snapshot,
                        },
                    )
    except PermissionError as error:
        return HttpResponseForbidden(str(error))
    except ValueError as error:
        messages.error(request, str(error))
        return redirect("manager_portal:request_detail", request_number=request_number)
    messages.success(request, "Состояние заявки обновлено.")
    return redirect("manager_portal:request_detail", request_number=request_number)


@require_POST
def mark_paid(request, request_number):
    manager = _require_manager(request)
    if manager is None:
        return redirect("manager_portal:entry")
    request_record = get_object_or_404(ManagedRequest, number=request_number)
    if request_record.responsible_manager_id != manager.id:
        return HttpResponseForbidden("Изменять заявку может только ответственный менеджер.")
    try:
        with transaction.atomic():
            locked_request = ManagedRequest.objects.select_for_update().get(pk=request_record.pk)
            if locked_request.responsible_manager_id != manager.id:
                raise PermissionError("Отмечать оплату может только ответственный менеджер.")
            if locked_request.payment_status != ManagedRequest.PaymentStatus.PENDING:
                messages.info(request, "Для этой заявки нет счёта, ожидающего оплаты.")
                return redirect("manager_portal:request_detail", request_number=request_number)
            locked_request.payment_status = ManagedRequest.PaymentStatus.PAID
            locked_request.updated_at = timezone.now()
            locked_request.save(update_fields=("payment_status", "updated_at"))
            ManagerEvent.objects.create(
                request=locked_request,
                actor=manager,
                action="payment_received",
                title="Оплата отмечена как полученная",
                description="Демонстрационное изменение статуса оплаты.",
            )
    except PermissionError as error:
        return HttpResponseForbidden(str(error))
    messages.success(request, "Статус оплаты обновлён.")
    return redirect("manager_portal:request_detail", request_number=request_number)


@require_POST
def upload_invoice(request, request_number):
    manager = _require_manager(request)
    if manager is None:
        return redirect("manager_portal:entry")
    request_record = get_object_or_404(ManagedRequest, number=request_number)

    uploaded = request.FILES.get("invoice_file")
    invoice_number = request.POST.get("invoice_number", "").strip()[:60]
    if uploaded is None or not invoice_number:
        messages.error(request, "Укажите номер счёта и выберите PDF-файл.")
        return redirect("manager_portal:request_detail", request_number=request_number)
    if uploaded.size > 10 * 1024 * 1024:
        messages.error(request, "Размер PDF не должен превышать 10 МБ.")
        return redirect("manager_portal:request_detail", request_number=request_number)
    if not uploaded.name.lower().endswith(".pdf"):
        messages.error(request, "Разрешены только PDF-документы.")
        return redirect("manager_portal:request_detail", request_number=request_number)
    header = uploaded.read(5)
    uploaded.seek(0)
    if header != b"%PDF-":
        messages.error(request, "Файл не похож на PDF-документ.")
        return redirect("manager_portal:request_detail", request_number=request_number)

    try:
        with transaction.atomic():
            locked_request = ManagedRequest.objects.select_for_update().get(pk=request_record.pk)
            if locked_request.responsible_manager_id != manager.id:
                raise PermissionError("Выставлять счёт может только ответственный менеджер.")
            if locked_request.stage != ManagedRequest.Stage.AGREED:
                raise ValueError("Счёт можно выставить после согласования заказа покупателем.")
            if ManagerDocument.objects.filter(
                document_type=ManagerDocument.DocumentType.INVOICE,
                number=invoice_number,
            ).exists():
                raise ValueError("Документ с таким номером уже зарегистрирован.")

            ManagerDocument.objects.create(
                request=locked_request,
                document_type=ManagerDocument.DocumentType.INVOICE,
                number=invoice_number,
                title=f"Счёт №{invoice_number}",
                amount_kopecks=locked_request.amount_kopecks,
                file=uploaded,
            )
            locked_request.stage = ManagedRequest.Stage.INVOICE_ISSUED
            locked_request.payment_status = ManagedRequest.PaymentStatus.PENDING
            locked_request.updated_at = timezone.now()
            locked_request.save(update_fields=("stage", "payment_status", "updated_at"))
            ManagerEvent.objects.create(
                request=locked_request,
                actor=manager,
                action="invoice_issued",
                title=f"Выставлен счёт №{invoice_number}",
                description="PDF-счёт загружен и доступен в документах заявки.",
            )
    except PermissionError as error:
        return HttpResponseForbidden(str(error))
    except ValueError as error:
        messages.error(request, str(error))
        return redirect("manager_portal:request_detail", request_number=request_number)
    messages.success(request, f"Счёт №{invoice_number} сохранён.")
    return redirect("manager_portal:request_detail", request_number=request_number)


@require_POST
def update_shipment(request, request_number):
    manager = _require_manager(request)
    if manager is None:
        return redirect("manager_portal:entry")
    request_record = get_object_or_404(ManagedRequest, number=request_number)
    if request_record.responsible_manager_id != manager.id:
        return HttpResponseForbidden("Изменять заявку может только ответственный менеджер.")
    if request_record.payment_status != ManagedRequest.PaymentStatus.PAID:
        messages.error(request, "Нельзя передать заказ в отгрузку до подтверждения оплаты.")
        return redirect("manager_portal:request_detail", request_number=request_number)
    if request_record.stage not in {
        ManagedRequest.Stage.INVOICE_ISSUED,
        ManagedRequest.Stage.PREPARING_SHIPMENT,
        ManagedRequest.Stage.SHIPPED,
    }:
        messages.error(request, "Сведения об отгрузке нельзя менять на текущем этапе.")
        return redirect("manager_portal:request_detail", request_number=request_number)
    with transaction.atomic():
        locked_request = ManagedRequest.objects.select_for_update().get(pk=request_record.pk)
        if locked_request.responsible_manager_id != manager.id:
            return HttpResponseForbidden("Изменять заявку может только ответственный менеджер.")
        if locked_request.payment_status != ManagedRequest.PaymentStatus.PAID:
            messages.error(request, "Оплата ещё не подтверждена.")
            return redirect("manager_portal:request_detail", request_number=request_number)
        if locked_request.stage not in {
            ManagedRequest.Stage.INVOICE_ISSUED,
            ManagedRequest.Stage.PREPARING_SHIPMENT,
            ManagedRequest.Stage.SHIPPED,
        }:
            messages.error(request, "Сведения об отгрузке нельзя менять на текущем этапе.")
            return redirect("manager_portal:request_detail", request_number=request_number)
        locked_request.shipment_eta = request.POST.get("shipment_eta", "").strip()[:120]
        locked_request.shipment_reference = request.POST.get("shipment_reference", "").strip()[:120]
        locked_request.updated_at = timezone.now()
        locked_request.save(update_fields=("shipment_eta", "shipment_reference", "updated_at"))
        ManagerEvent.objects.create(
            request=locked_request,
            actor=manager,
            action="shipment_updated",
            title="Обновлена информация об отгрузке",
            description=(
                f"Срок: {locked_request.shipment_eta or 'не указан'}. "
                f"Номер отправления: {locked_request.shipment_reference or 'не указан'}."
            ),
        )
    messages.success(request, "Информация об отгрузке сохранена.")
    return redirect("manager_portal:request_detail", request_number=request_number)


@require_GET
def document_list(request):
    manager = _require_manager(request)
    if manager is None:
        return redirect("manager_portal:entry")
    documents = ManagerDocument.objects.select_related("request", "request__responsible_manager")
    query = request.GET.get("q", "").strip()
    doc_type = request.GET.get("type", "").strip()
    request_number = request.GET.get("request", "").strip()
    if query:
        documents = documents.filter(
            Q(number__icontains=query)
            | Q(title__icontains=query)
            | Q(request__number__icontains=query)
            | Q(request__customer_name__icontains=query)
        )
    if doc_type in dict(ManagerDocument.DocumentType.choices):
        documents = documents.filter(document_type=doc_type)
    if request_number:
        documents = documents.filter(request__number__icontains=request_number)
    sort = request.GET.get("sort", "date_desc")
    sort_fields = {
        "date_desc": "-created_at",
        "date_asc": "created_at",
        "amount_desc": "-amount_kopecks",
        "amount_asc": "amount_kopecks",
        "number_asc": "number",
    }
    if sort not in sort_fields:
        sort = "date_desc"
    documents = documents.order_by(sort_fields[sort], "-id")
    paginator = Paginator(documents, 10)
    page_obj = paginator.get_page(request.GET.get("page"))
    page_links = []
    for page_number in paginator.page_range:
        page_params = request.GET.copy()
        page_params["page"] = str(page_number)
        page_links.append({"number": page_number, "query": page_params.urlencode()})
    for document in page_obj.object_list:
        document.amount_label = _money(document.amount_kopecks)
    return render(
        request,
        "manager/document_list.html",
        _manager_context(
            manager,
            "documents",
            page_obj=page_obj,
            page_links=page_links,
            documents=page_obj.object_list,
            doc_types=ManagerDocument.DocumentType.choices,
            current_sort=sort,
        ),
    )


@require_GET
def open_document(request, document_id):
    manager = _require_manager(request)
    if manager is None:
        return redirect("manager_portal:entry")
    document = get_object_or_404(ManagerDocument.objects.select_related("request"), pk=document_id)
    if document.file:
        try:
            return FileResponse(
                document.file.open("rb"),
                as_attachment=False,
                filename=Path(document.file.name).name,
            )
        except OSError as error:
            raise Http404("Файл документа недоступен") from error
    if document.document_type == ManagerDocument.DocumentType.OFFER:
        if document.snapshot.get("items"):
            items = document.snapshot["items"]
        else:
            items = list(
                document.request.items.filter(status=ManagedItem.Status.MATCHED).order_by("position_number")
            )
        for item in items:
            if isinstance(item, dict):
                item["unit_price_label"] = _money(item.get("unit_price_kopecks"))
                item["line_total_label"] = _money(item.get("line_total_kopecks"))
            else:
                item.unit_price_label = _money(item.unit_price_kopecks)
                item.line_total_label = _money(item.line_total_kopecks)
                item.supplier_quantity_display = item.supplier_quantity or item.quantity
        offer_revision = document.number.rsplit("-", 1)[-1]
        return render(
            request,
            "manager/offer_print.html",
            {
                "document": document,
                "managed_request": document.request,
                "items": items,
                "offer_revision": offer_revision,
                "amount_label": _money(document.amount_kopecks),
            },
        )
    if document.number == "DEMO-853933":
        pdf_path = settings.BASE_DIR / "materials" / "invoice-demo.pdf"
        try:
            return FileResponse(pdf_path.open("rb"), as_attachment=False, filename=pdf_path.name)
        except OSError as error:
            raise Http404("Учебный PDF не найден") from error
    raise Http404("Файл для этого документа ещё не добавлен")


@require_GET
def history(request):
    manager = _require_manager(request)
    if manager is None:
        return redirect("manager_portal:entry")
    events = ManagerEvent.objects.select_related("actor", "request").all()
    request_number = request.GET.get("request", "").strip()
    actor_slug = request.GET.get("manager", "").strip()
    action = request.GET.get("action", "").strip()
    if request_number:
        events = events.filter(request__number__icontains=request_number)
    if actor_slug:
        events = events.filter(actor__slug=actor_slug)
    if action:
        events = events.filter(action=action)
    action_values = ManagerEvent.objects.order_by().values_list("action", flat=True).distinct()
    action_options = [
        (action_value, ACTION_LABELS.get(action_value, action_value.replace("_", " ").capitalize()))
        for action_value in action_values
    ]
    paginator = Paginator(events, 20)
    page_obj = paginator.get_page(request.GET.get("page"))
    page_links = []
    for page_number in paginator.page_range:
        page_params = request.GET.copy()
        page_params["page"] = str(page_number)
        page_links.append({"number": page_number, "query": page_params.urlencode()})
    return render(
        request,
        "manager/history.html",
        _manager_context(
            manager,
            "history",
            page_obj=page_obj,
            page_links=page_links,
            events=page_obj.object_list,
            managers=Manager.objects.filter(is_active=True),
            action_options=action_options,
        ),
    )
