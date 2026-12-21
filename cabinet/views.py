from copy import deepcopy
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path

from django.conf import settings
from django.core.paginator import Paginator
from django.http import FileResponse, Http404, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from .data_access import get_order, load_order_data
from .scenarios import (
    DEFAULT_SCENARIO,
    PROCESS_STEPS,
    SCENARIO_ALIASES,
    SCENARIO_CHOICES,
    SCENARIOS,
)
from .services.workflow import (
    choose_partial_order,
    choose_wait_for_full_order,
    get_next_update_label,
    get_workflow_state,
    reset_workflow,
)

ITEMS_PER_PAGE = 10
REQUESTS_PER_PAGE = 10
DOCUMENTS_PER_PAGE = 10

DOCUMENT_TYPE_OPTIONS = (
    ("", "Все типы документов"),
    ("invoice", "Счета на оплату"),
    ("supplementary_request", "Дополнительные заявки"),
)
DOCUMENT_SORT_OPTIONS = (
    ("date_desc", "Сначала новые документы"),
    ("date_asc", "Сначала старые документы"),
    ("amount_desc", "Сначала большая сумма"),
    ("amount_asc", "Сначала маленькая сумма"),
    ("number_asc", "Номер документа: по возрастанию"),
    ("number_desc", "Номер документа: по убыванию"),
)

REQUEST_STATUS_OPTIONS = (
    ("", "Все этапы обработки"),
    ("submitted", "Заявка получена"),
    ("checking", "Проверка заявки"),
    ("matching", "Подбор товаров"),
    ("decision_required", "Требуется ваше решение"),
    ("agreed", "Заказ согласован"),
    ("invoice_issued", "Счёт выставлен"),
)
PAYMENT_STATUS_OPTIONS = (
    ("", "Любой статус оплаты"),
    ("not_issued", "Счёт не выставлен"),
    ("pending", "Ожидает оплаты"),
    ("paid", "Оплачена"),
)
REQUEST_TYPE_OPTIONS = (
    ("", "Все типы заявок"),
    ("main", "Основные заявки"),
    ("supplementary", "Дополнительные заявки"),
)
REQUEST_SORT_OPTIONS = (
    ("activity_desc", "Последняя активность · сначала новые"),
    ("activity_asc", "Последняя активность · сначала старые"),
    ("amount_desc", "Сначала дорогие"),
    ("amount_asc", "Сначала недорогие"),
)


def _build_event_history(order, workflow_state, invoice_available, show_matches):
    events = [
        {
            "title": "Заявка получена",
            "description": f"В исходной заявке №{order['number']} указано {order['totalCount']} товарных позиций.",
            "timestamp": "Дата в учебных данных не указана",
            "kind": "done",
        },
    ]

    if show_matches:
        events.append(
            {
                "title": "Подобрано 9 из 10 позиций",
                "description": "По девяти позициям найдены товары поставщиков. Одна позиция продолжает ожидать подбора.",
                "timestamp": "Текущий результат обработки",
                "kind": "done",
            }
        )

    events.extend(workflow_state.get("events", []))

    if invoice_available and workflow_state.get("choice") != "partial":
        events.append(
            {
                "title": f"Счёт {order['invoice']['number']} выставлен",
                "description": "В учебный счёт включены только девять подобранных позиций.",
                "timestamp": "Документ из учебных материалов",
                "kind": "success",
            }
        )

    return events


def _build_view_data(order, scenario_key, workflow_state=None):
    workflow_state = workflow_state or {}
    scenario = deepcopy(SCENARIOS[scenario_key])
    items = deepcopy(order["items"])
    show_matches = scenario["show_matches"]
    supplementary_number = workflow_state.get("supplementary_number")

    matched_items = [item for item in items if item["status"] == "matched"]
    matched_count = len(matched_items) if show_matches else 0

    for item in items:
        item["is_matched"] = bool(show_matches and item["status"] == "matched")
        if not item["is_matched"]:
            if scenario_key in {"received", "checking"}:
                item["pending_title"] = "Ожидает подбора"
                item["pending_note"] = "Подбор начнётся после проверки заявки"
            elif workflow_state.get("choice") == "partial":
                item["pending_title"] = "В дополнительной заявке"
                item["pending_note"] = f"Продолжаем подбор отдельно · №{supplementary_number}"
            elif scenario_key == "waiting_full":
                item["pending_title"] = "Подбор продолжается"
                item["pending_note"] = f"Следующее обновление — {workflow_state.get('next_update_label') or get_next_update_label()}"
            else:
                item["pending_title"] = "Подбор продолжается"
                item["pending_note"] = "Поставщик ещё не определён"
            item["display_supplier_name"] = None
            item["display_supplier_sku"] = None
            item["display_unit_price_kopecks"] = None
            item["display_line_total_kopecks"] = None
            item["display_shipping_eta"] = None
        else:
            item["display_supplier_name"] = item["supplierName"]
            item["display_supplier_sku"] = item["supplierSku"]
            item["display_unit_price_kopecks"] = item["unitPriceKopecks"]
            item["display_line_total_kopecks"] = item["lineTotalKopecks"]
            item["display_shipping_eta"] = item["shippingEta"]

    process_steps = [dict(step) for step in PROCESS_STEPS]
    current_step = process_steps[scenario["step"]]
    invoice_available = scenario["invoice_available"]

    return {
        "order": order,
        "items": items,
        "scenario": scenario,
        "scenario_key": scenario_key,
        "scenario_choices": SCENARIO_CHOICES + (
            [(scenario_key, scenario["label"])]
            if scenario_key in {"waiting_full", "partial_order_created"}
            else []
        ),
        "process_steps": process_steps,
        "current_process_step": current_step,
        "progress_percent": round(scenario["step"] / (len(PROCESS_STEPS) - 1) * 100),
        "matched_count": matched_count,
        "total_count": order["totalCount"],
        "pending_count": order["totalCount"] - matched_count,
        "total_kopecks": order["totalKopecks"] if show_matches else None,
        "invoice_available": invoice_available,
        "buyer_decision_required": scenario.get("buyer_decision_required", False)
        and workflow_state.get("choice") != "partial",
        "waiting_full": scenario.get("waiting_full", False),
        "partial_order_created": scenario.get("partial_order_created", False),
        "workflow_choice": workflow_state.get("choice"),
        "request_count": 2 if workflow_state.get("choice") == "partial" else 1,
        "main_order_number": workflow_state.get("main_order_number"),
        "supplementary_number": supplementary_number,
        "next_update_label": workflow_state.get("next_update_label") or get_next_update_label(),
        "event_history": _build_event_history(order, workflow_state, invoice_available, show_matches),
        "is_fictional": order["payer"].get("isFictional", False),
    }


def _parse_iso_datetime(raw_value):
    if not raw_value:
        return None
    try:
        value = datetime.fromisoformat(str(raw_value))
    except (TypeError, ValueError):
        return None
    if timezone.is_naive(value):
        value = timezone.make_aware(value, timezone.get_current_timezone())
    return timezone.localtime(value)


def _request_datetime_fields(created_raw, activity_raw):
    created_at = _parse_iso_datetime(created_raw)
    last_activity_at = _parse_iso_datetime(activity_raw) or created_at
    return {
        "created_date": created_at.date() if created_at else None,
        "created_at_label": created_at.strftime("%d.%m.%Y") if created_at else "Дата не указана",
        "last_activity_sort": last_activity_at.timestamp() if last_activity_at else None,
        "last_activity_label": (
            last_activity_at.strftime("%d.%m.%Y, %H:%M") if last_activity_at else "Нет данных"
        ),
    }


def _build_request_list_rows(order, workflow_state):
    """Build buyer-facing rows for the current demo request and its child request."""
    choice = workflow_state.get("choice")
    main_number = workflow_state.get("main_order_number") or str(order["number"])
    supplementary_number = workflow_state.get("supplementary_number")
    demo_metadata = order.get("demoMetadata", {})
    created_at = demo_metadata.get("createdAt")
    activity_at = workflow_state.get("updated_at_iso") or demo_metadata.get("updatedAt") or created_at

    if choice == "wait_full":
        main_status = "matching"
        main_status_label = "Подбор товаров"
        main_status_note = (
            f"Следующее обновление — {workflow_state.get('next_update_label') or get_next_update_label()}"
        )
        payment_status = "not_issued"
        payment_label = "Счёт не выставлен"
        amount_note = "Предварительно · 9 позиций"
    else:
        # The supplied study PDF is already an issued invoice for the nine matched items.
        main_status = "invoice_issued"
        main_status_label = "Счёт выставлен"
        main_status_note = (
            f"Основной заказ · дополнительная заявка №{supplementary_number}"
            if choice == "partial"
            else "Подбор завершён частично"
        )
        payment_status = "pending"
        payment_label = "Ожидает оплаты"
        amount_note = "За 9 подобранных позиций"

    main_row = {
        "number": str(main_number),
        "parent_number": str(order["number"]),
        "customer_name": order["payer"]["name"],
        "status": main_status,
        "status_label": main_status_label,
        "status_note": main_status_note,
        "status_color": "blue" if main_status == "invoice_issued" else "amber",
        "matched_count": order["processedCount"],
        "total_count": order["totalCount"],
        "progress_percent": round(order["processedCount"] / max(order["totalCount"], 1) * 100),
        "amount_kopecks": order["totalKopecks"],
        "amount_available": True,
        "amount_note": amount_note,
        "payment_status": payment_status,
        "payment_label": payment_label,
        "href": reverse("cabinet:request_detail", args=[order["number"]]),
        "is_supplementary": False,
        "requires_action": payment_status == "pending" or main_status == "decision_required",
        "action_label": "Требуется оплата" if payment_status == "pending" else "Требуется подтверждение",
    }
    main_row.update(_request_datetime_fields(created_at, activity_at))
    rows = [main_row]

    if choice == "partial" and supplementary_number:
        supplementary_created_at = (
            workflow_state.get("supplementary_created_at_iso")
            or workflow_state.get("created_at_iso")
            or activity_at
        )
        supplementary_activity_at = workflow_state.get("updated_at_iso") or supplementary_created_at
        supplementary_row = {
            "number": str(supplementary_number),
            "parent_number": str(order["number"]),
            "customer_name": f"На основании заявки №{order['number']}",
            "status": "matching",
            "status_label": "Подбор товаров",
            "status_note": f"Следующее обновление — {workflow_state.get('next_update_label') or get_next_update_label()}",
            "status_color": "amber",
            "matched_count": 0,
            "total_count": 1,
            "progress_percent": 0,
            "amount_kopecks": None,
            "amount_available": False,
            "amount_note": "Предложение ещё не подготовлено",
            "payment_status": "not_issued",
            "payment_label": "Счёт не выставлен",
            "href": reverse("cabinet:supplementary_request_detail", args=[order["number"]]),
            "is_supplementary": True,
            "requires_action": False,
            "action_label": "",
        }
        supplementary_row.update(
            _request_datetime_fields(supplementary_created_at, supplementary_activity_at)
        )
        rows.append(supplementary_row)

    return rows


@require_GET
def request_list(request):
    order = load_order_data()
    workflow_state = get_workflow_state(request, order["number"])
    rows = _build_request_list_rows(order, workflow_state)

    filtered_rows, filter_values = _filter_request_list_rows(rows, request.GET)
    sort_value = filter_values["sort"]
    priority_first = filter_values["priority"]

    def request_sort_key(row):
        # Buyer actions always take precedence; the chosen sort applies within each group.
        attention_group = 0 if priority_first and row.get("requires_action") else 1
        amount = row.get("amount_kopecks")
        activity = row.get("last_activity_sort")
        if sort_value == "amount_desc":
            return (attention_group, amount is None, -(amount or 0))
        if sort_value == "amount_asc":
            return (attention_group, amount is None, amount or 0)
        if sort_value == "activity_asc":
            return (attention_group, activity is None, activity or 0)
        return (attention_group, activity is None, -(activity or 0))

    filtered_rows.sort(key=request_sort_key)

    paginator = Paginator(filtered_rows, REQUESTS_PER_PAGE)
    page_obj = paginator.get_page(request.GET.get("page", 1))
    pagination_params = request.GET.copy()
    pagination_params.pop("page", None)

    workflow_choice = workflow_state.get("choice")
    if workflow_choice == "partial":
        list_scenario = SCENARIOS["partial_order_created"]
    elif workflow_choice == "wait_full":
        list_scenario = SCENARIOS["waiting_full"]
    else:
        list_scenario = SCENARIOS[DEFAULT_SCENARIO]

    context = {
        "page_title": "Заявки",
        "active_page": "requests",
        "order": order,
        "scenario": list_scenario,
        "workflow_choice": workflow_choice,
        "request_count": len(rows),
        "total_request_count": len(rows),
        "filtered_request_count": paginator.count,
        "request_rows": page_obj.object_list,
        "page_obj": page_obj,
        "paginator": paginator,
        "filter_values": filter_values,
        "pagination_query": pagination_params.urlencode(),
        "status_options": REQUEST_STATUS_OPTIONS,
        "payment_options": PAYMENT_STATUS_OPTIONS,
        "type_options": REQUEST_TYPE_OPTIONS,
        "sort_options": REQUEST_SORT_OPTIONS,
        "has_active_filters": any(
            filter_values[key]
            for key in (
                "q", "type", "status", "payment", "amount_min", "amount_max", "date_from", "date_to"
            )
        ) or filter_values["sort"] != "activity_desc" or not filter_values["priority"],
        "page_start": page_obj.start_index() if paginator.count else 0,
        "page_end": page_obj.end_index() if paginator.count else 0,
        "matched_count": order["processedCount"],
        "total_count": order["totalCount"],
        "total_known_amount_kopecks": sum(
            row["amount_kopecks"]
            for row in rows
            if row.get("amount_available") and row.get("amount_kopecks") is not None
        ),
        "main_order_number": workflow_state.get("main_order_number"),
        "supplementary_number": workflow_state.get("supplementary_number"),
        "next_update_label": workflow_state.get("next_update_label") or get_next_update_label(),
        "priority_count": sum(1 for row in filtered_rows if row.get("requires_action")),
    }
    return render(request, "cabinet/request_list.html", context)


def _parse_decimal_filter(raw_value):
    """Return a non-negative Decimal filter value, or None for empty/invalid input."""
    if not raw_value:
        return None

    try:
        value = Decimal(str(raw_value).replace(",", "."))
    except (InvalidOperation, TypeError, ValueError):
        return None

    if not value.is_finite() or value < 0 or value > Decimal("1000000000000"):
        return None
    return value


def _within_range(value, minimum, maximum):
    if value is None:
        return minimum is None and maximum is None
    if minimum is not None and value < minimum:
        return False
    if maximum is not None and value > maximum:
        return False
    return True


def _parse_date_filter(raw_value):
    if not raw_value:
        return None
    try:
        return date.fromisoformat(str(raw_value))
    except (TypeError, ValueError):
        return None


def _filter_request_list_rows(rows, query_params):
    """Filter request cards by number, type, status, amount and creation date."""
    request_type = query_params.get("type", "")
    if request_type not in {value for value, _ in REQUEST_TYPE_OPTIONS}:
        request_type = ""

    status = query_params.get("status", "")
    valid_statuses = {value for value, _ in REQUEST_STATUS_OPTIONS if value}
    if status not in valid_statuses:
        status = ""

    payment = query_params.get("payment", "")
    valid_payments = {value for value, _ in PAYMENT_STATUS_OPTIONS if value}
    if payment not in valid_payments:
        payment = ""

    sort_value = query_params.get("sort", "activity_desc")
    if sort_value == "default":  # Backward compatibility with links from v6.
        sort_value = "activity_desc"
    if sort_value not in {value for value, _ in REQUEST_SORT_OPTIONS}:
        sort_value = "activity_desc"

    raw_priority = query_params.get("priority")
    priority = raw_priority != "0" if raw_priority is not None else True

    query = query_params.get("q", "").strip()[:80]
    amount_min = _parse_decimal_filter(query_params.get("amount_min"))
    amount_max = _parse_decimal_filter(query_params.get("amount_max"))
    amount_min_kopecks = (
        int((amount_min * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        if amount_min is not None
        else None
    )
    amount_max_kopecks = (
        int((amount_max * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        if amount_max is not None
        else None
    )
    amount_range_invalid = (
        amount_min is not None and amount_max is not None and amount_min > amount_max
    )

    raw_date_from = query_params.get("date_from", "")
    raw_date_to = query_params.get("date_to", "")
    date_from = _parse_date_filter(raw_date_from)
    date_to = _parse_date_filter(raw_date_to)
    date_range_invalid = (
        (bool(raw_date_from) and date_from is None)
        or (bool(raw_date_to) and date_to is None)
        or (date_from is not None and date_to is not None and date_from > date_to)
    )

    filtered = []
    for row in rows:
        if amount_range_invalid or date_range_invalid:
            break
        if query:
            searchable = " ".join((row["number"], row["parent_number"])).casefold()
            if query.casefold() not in searchable:
                continue
        if request_type == "main" and row.get("is_supplementary"):
            continue
        if request_type == "supplementary" and not row.get("is_supplementary"):
            continue
        if status and row["status"] != status:
            continue
        if payment and row["payment_status"] != payment:
            continue
        if not _within_range(row["amount_kopecks"], amount_min_kopecks, amount_max_kopecks):
            continue

        created_date = row.get("created_date")
        if isinstance(created_date, str):
            created_date = _parse_date_filter(created_date)
        if date_from and (created_date is None or created_date < date_from):
            continue
        if date_to and (created_date is None or created_date > date_to):
            continue
        filtered.append(row)

    values = {
        "q": query,
        "type": request_type,
        "status": status,
        "payment": payment,
        "amount_min": query_params.get("amount_min", ""),
        "amount_max": query_params.get("amount_max", ""),
        "amount_range_invalid": amount_range_invalid,
        "date_from": raw_date_from,
        "date_to": raw_date_to,
        "date_range_invalid": date_range_invalid,
        "sort": sort_value,
        "priority": priority,
    }
    return filtered, values


def _filter_request_items(items, query_params):
    """Apply buyer-facing filters to the items visible in the selected scenario."""
    status = query_params.get("status", "all")
    if status not in {"all", "matched", "pending"}:
        status = "all"

    shipping = query_params.get("shipping", "all")
    if shipping not in {"all", "2-3", "5-7", "pending"}:
        shipping = "all"

    quantity_min = _parse_decimal_filter(query_params.get("quantity_min"))
    quantity_max = _parse_decimal_filter(query_params.get("quantity_max"))
    price_min = _parse_decimal_filter(query_params.get("price_min"))
    price_max = _parse_decimal_filter(query_params.get("price_max"))
    sum_min = _parse_decimal_filter(query_params.get("sum_min"))
    sum_max = _parse_decimal_filter(query_params.get("sum_max"))

    # Price inputs are entered in rubles, while source data stores kopecks.
    price_min_kopecks = (
        int((price_min * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        if price_min is not None
        else None
    )
    price_max_kopecks = (
        int((price_max * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        if price_max is not None
        else None
    )
    sum_min_kopecks = (
        int((sum_min * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        if sum_min is not None
        else None
    )
    sum_max_kopecks = (
        int((sum_max * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        if sum_max is not None
        else None
    )

    filtered_items = []
    for item in items:
        if status == "matched" and not item["is_matched"]:
            continue
        if status == "pending" and item["is_matched"]:
            continue

        quantity = Decimal(str(item["quantity"]))
        if not _within_range(quantity, quantity_min, quantity_max):
            continue

        unit_price = item["display_unit_price_kopecks"]
        if not _within_range(unit_price, price_min_kopecks, price_max_kopecks):
            continue

        line_total = item["display_line_total_kopecks"]
        if not _within_range(line_total, sum_min_kopecks, sum_max_kopecks):
            continue

        shipping_eta = item["display_shipping_eta"] or ""
        if shipping == "2-3" and not shipping_eta.startswith("2-3"):
            continue
        if shipping == "5-7" and not shipping_eta.startswith("5-7"):
            continue
        if shipping == "pending" and shipping_eta:
            continue

        filtered_items.append(item)

    filter_values = {
        "status": status,
        "shipping": shipping,
        "quantity_min": query_params.get("quantity_min", ""),
        "quantity_max": query_params.get("quantity_max", ""),
        "price_min": query_params.get("price_min", ""),
        "price_max": query_params.get("price_max", ""),
        "sum_min": query_params.get("sum_min", ""),
        "sum_max": query_params.get("sum_max", ""),
    }
    return filtered_items, filter_values


@require_GET
def request_detail(request, request_number):
    order = get_order(request_number)
    workflow_state = get_workflow_state(request, request_number)

    # A committed buyer choice takes precedence over the demo scenario selector.
    # This prevents switching the preview back to an invoice stage after choosing
    # to wait for the full selection or after the request has been split.
    if workflow_state.get("choice") == "partial":
        requested_scenario = "partial_order_created"
    elif workflow_state.get("choice") == "wait_full":
        requested_scenario = "waiting_full"
    else:
        requested_scenario = request.GET.get("scenario", DEFAULT_SCENARIO)

    scenario_key = SCENARIO_ALIASES.get(requested_scenario, requested_scenario)
    if scenario_key not in SCENARIOS:
        scenario_key = DEFAULT_SCENARIO
    if scenario_key == "partial_order_created" and workflow_state.get("choice") != "partial":
        scenario_key = DEFAULT_SCENARIO
    if scenario_key == "waiting_full" and workflow_state.get("choice") != "wait_full":
        scenario_key = "matching"

    context = _build_view_data(order, scenario_key, workflow_state)
    filtered_items, filter_values = _filter_request_items(context["items"], request.GET)
    paginator = Paginator(filtered_items, ITEMS_PER_PAGE)
    page_obj = paginator.get_page(request.GET.get("page", 1))

    pagination_params = request.GET.copy()
    pagination_params.pop("page", None)

    context.update(
        {
            "items": page_obj.object_list,
            "page_obj": page_obj,
            "paginator": paginator,
            "filter_values": filter_values,
            "filtered_count": paginator.count,
            "pagination_query": pagination_params.urlencode(),
        }
    )
    context["page_title"] = f"Заявка № {order['number']}"
    context["active_page"] = "requests"
    return render(request, "cabinet/request_detail.html", context)


@require_POST
def choose_order_path(request, request_number):
    order = get_order(request_number)
    choice = request.POST.get("choice")
    source_scenario = SCENARIO_ALIASES.get(
        request.POST.get("from_scenario", ""), request.POST.get("from_scenario", "")
    )
    workflow_state = get_workflow_state(request, request_number)

    if workflow_state.get("choice") == "partial":
        return redirect(reverse("cabinet:request_detail", args=[request_number]))

    if choice == "partial" and source_scenario in {"decision_required", "waiting_full"}:
        choose_partial_order(request, order)
    elif choice == "wait_full" and source_scenario == "decision_required":
        choose_wait_for_full_order(request, order)
    else:
        return HttpResponseBadRequest("Этот вариант оформления недоступен на текущем этапе")

    return redirect(reverse("cabinet:request_detail", args=[request_number]))


@require_POST
def reset_demo(request, request_number):
    get_order(request_number)
    reset_workflow(request, request_number)
    return redirect(reverse("cabinet:request_detail", args=[request_number]))


@require_GET
def supplementary_request_detail(request, request_number):
    order = get_order(request_number)
    workflow_state = get_workflow_state(request, request_number)
    if workflow_state.get("choice") != "partial":
        raise Http404("Дополнительная заявка ещё не создана")

    pending_item = next(
        (item for item in order["items"] if item.get("status") == "pending"),
        None,
    )
    if pending_item is None:
        raise Http404("Неподобранные позиции не найдены")

    context = {
        "page_title": f"Дополнительная заявка № {workflow_state['supplementary_number']}",
        "active_page": "requests",
        "request_count": 2,
        "order": order,
        "pending_item": pending_item,
        "main_order_number": workflow_state["main_order_number"],
        "supplementary_number": workflow_state["supplementary_number"],
        "next_update_label": workflow_state.get("next_update_label") or get_next_update_label(),
        "event_history": workflow_state.get("events", []),
        "event_history_count": len(workflow_state.get("events", [])),
    }
    return render(request, "cabinet/supplementary_request_detail.html", context)


def _build_document_rows(order, workflow_state):
    """Return only documents that are currently available to the buyer."""
    choice = workflow_state.get("choice")
    rows = []
    demo_metadata = order.get("demoMetadata", {})

    invoice_available = choice != "wait_full"
    if invoice_available:
        invoice_date_raw = (
            order.get("invoice", {}).get("issuedAt")
            or demo_metadata.get("invoiceIssuedAt")
        )
        invoice_date = _parse_iso_datetime(invoice_date_raw)
        main_number = workflow_state.get("main_order_number") or str(order["number"])
        rows.append(
            {
                "id": f"invoice-{order['number']}",
                "kind": "invoice",
                "kind_label": "Счёт на оплату",
                "number": str(order["invoice"]["number"]),
                "order_number": str(main_number),
                "parent_number": str(order["number"]),
                "date": invoice_date.date() if invoice_date else None,
                "date_sort": invoice_date.timestamp() if invoice_date else None,
                "date_label": invoice_date.strftime("%d.%m.%Y") if invoice_date else "Дата не указана",
                "date_note": "Демонстрационная дата" if invoice_date and demo_metadata.get("invoiceIssuedAt") else "Дата из данных документа",
                "amount_kopecks": order["totalKopecks"],
                "amount_available": True,
                "amount_label": order["totalKopecks"],
                "format_label": "PDF",
                "description": "9 подобранных товарных позиций. Учебный документ.",
                "view_url": reverse("cabinet:document_detail", args=[f"invoice-{order['number']}"]),
                "download_url": reverse("cabinet:download_invoice", args=[order["number"]]),
            }
        )

    supplementary_number = workflow_state.get("supplementary_number")
    if choice == "partial" and supplementary_number:
        created_raw = (
            workflow_state.get("supplementary_created_at_iso")
            or workflow_state.get("created_at_iso")
        )
        created_at = _parse_iso_datetime(created_raw)
        rows.append(
            {
                "id": f"supplementary-{supplementary_number}",
                "kind": "supplementary_request",
                "kind_label": "Дополнительная заявка",
                "number": str(supplementary_number),
                "order_number": str(supplementary_number),
                "parent_number": str(order["number"]),
                "date": created_at.date() if created_at else None,
                "date_sort": created_at.timestamp() if created_at else None,
                "date_label": created_at.strftime("%d.%m.%Y") if created_at else "Дата не указана",
                "date_note": "Дата создания дополнительной заявки",
                "amount_kopecks": None,
                "amount_available": False,
                "amount_label": None,
                "format_label": "Карточка",
                "description": f"Дополнительный подбор по исходной заявке №{order['number']}.",
                "view_url": reverse("cabinet:document_detail", args=[f"supplementary-{supplementary_number}"]),
                "download_url": "",
            }
        )

    return rows


def _filter_document_rows(rows, query_params):
    """Filter document registry rows by type, document/order number and date."""
    document_type = query_params.get("type", "")
    valid_types = {value for value, _ in DOCUMENT_TYPE_OPTIONS if value}
    if document_type not in valid_types:
        document_type = ""

    query = query_params.get("q", "").strip()[:100]
    order_number = query_params.get("order_number", "").strip()[:80]
    document_number = query_params.get("document_number", "").strip()[:80]

    raw_date_from = query_params.get("date_from", "")
    raw_date_to = query_params.get("date_to", "")
    date_from = _parse_date_filter(raw_date_from)
    date_to = _parse_date_filter(raw_date_to)
    date_range_invalid = (
        (bool(raw_date_from) and date_from is None)
        or (bool(raw_date_to) and date_to is None)
        or (date_from is not None and date_to is not None and date_from > date_to)
    )

    amount_min = _parse_decimal_filter(query_params.get("amount_min"))
    amount_max = _parse_decimal_filter(query_params.get("amount_max"))
    amount_min_kopecks = (
        int((amount_min * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        if amount_min is not None else None
    )
    amount_max_kopecks = (
        int((amount_max * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        if amount_max is not None else None
    )
    amount_range_invalid = amount_min is not None and amount_max is not None and amount_min > amount_max

    sort_value = query_params.get("sort", "date_desc")
    valid_sorts = {value for value, _ in DOCUMENT_SORT_OPTIONS}
    if sort_value not in valid_sorts:
        sort_value = "date_desc"

    filtered = []
    for row in rows:
        if date_range_invalid or amount_range_invalid:
            break
        if document_type and row["kind"] != document_type:
            continue
        if query:
            searchable = " ".join((row["number"], row["order_number"], row["parent_number"], row["kind_label"])).casefold()
            if query.casefold() not in searchable:
                continue
        if order_number and order_number.casefold() not in " ".join((row["order_number"], row["parent_number"])).casefold():
            continue
        if document_number and document_number.casefold() not in row["number"].casefold():
            continue
        doc_date = row.get("date")
        if date_from and (doc_date is None or doc_date < date_from):
            continue
        if date_to and (doc_date is None or doc_date > date_to):
            continue
        if not _within_range(row.get("amount_kopecks"), amount_min_kopecks, amount_max_kopecks):
            continue
        filtered.append(row)

    values = {
        "type": document_type,
        "q": query,
        "order_number": order_number,
        "document_number": document_number,
        "date_from": raw_date_from,
        "date_to": raw_date_to,
        "date_range_invalid": date_range_invalid,
        "amount_min": query_params.get("amount_min", ""),
        "amount_max": query_params.get("amount_max", ""),
        "amount_range_invalid": amount_range_invalid,
        "sort": sort_value,
    }
    return filtered, values


@require_GET
def document_list(request):
    order = load_order_data()
    workflow_state = get_workflow_state(request, order["number"])
    rows = _build_document_rows(order, workflow_state)
    filtered_rows, filter_values = _filter_document_rows(rows, request.GET)

    def document_sort_key(row):
        date_value = row.get("date_sort")
        amount = row.get("amount_kopecks")
        if filter_values["sort"] == "date_asc":
            return (date_value is None, date_value or 0, row["number"])
        if filter_values["sort"] == "amount_desc":
            return (amount is None, -(amount or 0), row["number"])
        if filter_values["sort"] == "amount_asc":
            return (amount is None, amount or 0, row["number"])
        if filter_values["sort"] == "number_asc":
            return (row["number"].casefold(),)
        if filter_values["sort"] == "number_desc":
            return (row["number"].casefold(),)
        return (date_value is None, -(date_value or 0), row["number"])

    filtered_rows.sort(key=document_sort_key, reverse=filter_values["sort"] == "number_desc")
    paginator = Paginator(filtered_rows, DOCUMENTS_PER_PAGE)
    page_obj = paginator.get_page(request.GET.get("page", 1))
    pagination_params = request.GET.copy()
    pagination_params.pop("page", None)

    has_active_filters = any(
        filter_values[key]
        for key in ("type", "q", "order_number", "document_number", "date_from", "date_to", "amount_min", "amount_max")
    ) or filter_values["sort"] != "date_desc"

    context = {
        "page_title": "Документы",
        "active_page": "documents",
        "document_rows": page_obj.object_list,
        "document_count": len(rows),
        "filtered_document_count": paginator.count,
        "page_obj": page_obj,
        "paginator": paginator,
        "page_start": page_obj.start_index() if paginator.count else 0,
        "page_end": page_obj.end_index() if paginator.count else 0,
        "filter_values": filter_values,
        "pagination_query": pagination_params.urlencode(),
        "document_type_options": DOCUMENT_TYPE_OPTIONS,
        "document_sort_options": DOCUMENT_SORT_OPTIONS,
        "has_active_filters": has_active_filters,
        "date_range_invalid": filter_values["date_range_invalid"],
        "amount_range_invalid": filter_values["amount_range_invalid"],
        "invoice_count": sum(1 for row in rows if row["kind"] == "invoice"),
        "supplementary_document_count": sum(1 for row in rows if row["kind"] == "supplementary_request"),
    }
    return render(request, "cabinet/document_list.html", context)


@require_GET
def document_detail(request, document_id):
    order = load_order_data()
    workflow_state = get_workflow_state(request, order["number"])
    rows = _build_document_rows(order, workflow_state)
    document = next((row for row in rows if row["id"] == document_id), None)
    if document is None:
        raise Http404("Документ не найден или ещё не доступен")

    if document["kind"] == "invoice":
        invoice_path = Path(settings.BASE_DIR) / "materials" / order["invoice"]["filename"]
        if not invoice_path.is_file():
            raise Http404("Файл счёта не найден")
        response = FileResponse(
            invoice_path.open("rb"),
            as_attachment=False,
            filename=f"invoice-{order['invoice']['number']}.pdf",
            content_type="application/pdf",
        )
        response["X-Content-Type-Options"] = "nosniff"
        return response

    pending_item = next((item for item in order["items"] if item.get("status") == "pending"), None)
    context = {
        "page_title": f"Документ № {document['number']}",
        "active_page": "documents",
        "document": document,
        "order": order,
        "pending_item": pending_item,
        "supplementary_number": workflow_state.get("supplementary_number"),
        "created_at_label": document["date_label"],
    }
    return render(request, "cabinet/supplementary_document_preview.html", context)


@require_GET
def download_invoice(request, request_number):
    order = get_order(request_number)
    workflow_state = get_workflow_state(request, request_number)
    scenario_param = SCENARIO_ALIASES.get(
        request.GET.get("scenario", ""), request.GET.get("scenario", "")
    )

    if workflow_state.get("choice") == "wait_full":
        invoice_available = False
    elif workflow_state.get("choice") == "partial":
        invoice_available = True
    elif "scenario" in request.GET:
        invoice_available = scenario_param == "invoice_issued"
    else:
        # The supplied training PDF already represents an issued invoice.
        invoice_available = True

    if not invoice_available:
        raise Http404("Счёт ещё не выставлен")

    invoice_path = Path(settings.BASE_DIR) / "materials" / order["invoice"]["filename"]
    if not invoice_path.is_file():
        raise Http404("Файл счёта не найден")

    return FileResponse(
        invoice_path.open("rb"),
        as_attachment=True,
        filename=f"invoice-{order['invoice']['number']}.pdf",
        content_type="application/pdf",
    )
