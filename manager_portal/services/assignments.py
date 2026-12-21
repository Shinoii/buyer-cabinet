from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.utils import timezone

from manager_portal.models import ManagedItem, ManagedRequest, Manager, ManagerEvent


@transaction.atomic
def claim_request(request_number: str, manager: Manager) -> tuple[bool, ManagedRequest]:
    """Atomically claim an unassigned request.

    The conditional UPDATE is the concurrency guard: only one transaction can
    change an empty responsible_manager field. The event is written in the same
    transaction, so assignment and audit record cannot diverge.
    """
    request_record = ManagedRequest.objects.select_for_update().get(number=request_number)
    changed = ManagedRequest.objects.filter(
        pk=request_record.pk,
        responsible_manager__isnull=True,
    ).update(responsible_manager=manager, updated_at=timezone.now())

    request_record.refresh_from_db()
    if changed != 1:
        return False, request_record

    ManagerEvent.objects.create(
        request=request_record,
        actor=manager,
        action="claimed",
        title=f"Заявка закреплена за {manager.full_name}",
        description="Менеджер самостоятельно взял свободную заявку в работу.",
    )
    return True, request_record


@transaction.atomic
def update_request_item(request_record, item, manager, cleaned_data):
    """Save one supplier match, recalculate the request and write an audit event."""
    request_record = ManagedRequest.objects.select_for_update().get(pk=request_record.pk)
    item = ManagedItem.objects.select_for_update().get(pk=item.pk, request=request_record)
    if request_record.responsible_manager_id != manager.id:
        raise PermissionError("Изменять заявку может только ответственный менеджер.")
    if request_record.stage not in {
        ManagedRequest.Stage.SUBMITTED,
        ManagedRequest.Stage.CHECKING,
        ManagedRequest.Stage.MATCHING,
    }:
        raise ValueError("После отправки предложения подбор заблокирован.")

    item.supplier_name = cleaned_data["supplier_name"]
    item.supplier_sku = cleaned_data["supplier_sku"]
    item.supplier_quantity = Decimal(cleaned_data["supplier_quantity"])
    item.unit_price_kopecks = int(
        (Decimal(cleaned_data["unit_price"]) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    )
    item.line_total_kopecks = int(
        (item.supplier_quantity * item.unit_price_kopecks).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    )
    item.shipping_eta = cleaned_data["shipping_eta"]
    item.status = ManagedItem.Status.MATCHED
    item.updated_at = timezone.now()
    item.save()

    request_record.matched_items = request_record.items.filter(status=ManagedItem.Status.MATCHED).count()
    known_totals = list(
        request_record.items.filter(
            status=ManagedItem.Status.MATCHED, line_total_kopecks__isnull=False
        ).values_list("line_total_kopecks", flat=True)
    )
    request_record.amount_kopecks = sum(known_totals) if known_totals else None
    request_record.stage = ManagedRequest.Stage.MATCHING
    request_record.updated_at = timezone.now()
    request_record.save(
        update_fields=("matched_items", "amount_kopecks", "stage", "updated_at")
    )
    ManagerEvent.objects.create(
        request=request_record,
        actor=manager,
        action="item_matched",
        title=f"Подобрана позиция №{item.position_number}",
        description=f"{item.customer_name} → {item.supplier_name}. Стоимость позиции обновлена.",
    )
    return request_record


@transaction.atomic
def change_stage(
    request_record,
    manager,
    stage,
    title,
    description="",
    *,
    allowed_from=None,
    require_paid=False,
):
    """Apply a state transition while holding the request row lock."""
    locked_request = ManagedRequest.objects.select_for_update().get(pk=request_record.pk)
    if locked_request.responsible_manager_id != manager.id:
        raise PermissionError("Изменять заявку может только ответственный менеджер.")
    if allowed_from is not None and locked_request.stage not in set(allowed_from):
        raise ValueError("Состояние заявки уже изменилось. Обновите страницу.")
    if require_paid and locked_request.payment_status != ManagedRequest.PaymentStatus.PAID:
        raise ValueError("Это действие доступно только после подтверждения оплаты.")

    locked_request.stage = stage
    locked_request.updated_at = timezone.now()
    update_fields = ["stage", "updated_at"]
    if stage == ManagedRequest.Stage.INVOICE_ISSUED:
        locked_request.payment_status = ManagedRequest.PaymentStatus.PENDING
        update_fields.append("payment_status")
    locked_request.save(update_fields=update_fields)
    ManagerEvent.objects.create(
        request=locked_request,
        actor=manager,
        action="stage_changed",
        title=title,
        description=description,
    )
    return locked_request


@transaction.atomic
def begin_offer_revision(request_record, manager):
    """Reopen editing after an offer was sent, before an invoice is issued."""
    locked_request = ManagedRequest.objects.select_for_update().get(pk=request_record.pk)
    if locked_request.responsible_manager_id != manager.id:
        raise PermissionError("Изменять заявку может только ответственный менеджер.")
    if locked_request.stage not in {
        ManagedRequest.Stage.DECISION_REQUIRED,
        ManagedRequest.Stage.AGREED,
    }:
        raise ValueError("Новая редакция доступна только до выставления счёта.")
    locked_request.stage = ManagedRequest.Stage.MATCHING
    locked_request.updated_at = timezone.now()
    locked_request.save(update_fields=("stage", "updated_at"))
    ManagerEvent.objects.create(
        request=locked_request,
        actor=manager,
        action="offer_revision_started",
        title="Начата новая редакция предложения",
        description=(
            f"Предыдущая редакция предложения №{locked_request.offer_version} сохранена. "
            "После изменения позиций покупателю потребуется повторно согласовать предложение."
        ),
    )
    return locked_request
