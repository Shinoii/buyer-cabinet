"""Session-backed demo workflow for splitting or keeping a buyer request whole.

The prototype deliberately stores decisions in the Django session. Once the
workflow is connected to PostgreSQL, these values can be moved into dedicated
CustomerOrder, SupplementaryRequest and RequestEvent models without changing
the buyer-facing flow.
"""

from copy import deepcopy
from datetime import timedelta

from django.utils import timezone

_RUSSIAN_MONTHS = (
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
)


def get_next_update_label() -> str:
    """Return the next business day as an explicit buyer-facing date."""
    deadline = timezone.localdate() + timedelta(days=1)
    while deadline.weekday() >= 5:
        deadline += timedelta(days=1)
    return f"Не позднее {deadline.day} {_RUSSIAN_MONTHS[deadline.month - 1]} {deadline.year} года"


def _session_key(request_number: str) -> str:
    return f"buyer_workflow_{request_number}"


def get_workflow_state(request, request_number: str) -> dict:
    return deepcopy(request.session.get(_session_key(request_number), {}))


def _event(title: str, description: str, kind: str = "info") -> dict:
    now = timezone.localtime()
    return {
        "title": title,
        "description": description,
        "timestamp": now.strftime("%d.%m.%Y, %H:%M"),
        "created_at_iso": now.isoformat(),
        "kind": kind,
    }


def _save_state(request, request_number: str, state: dict) -> dict:
    request.session[_session_key(request_number)] = state
    request.session.modified = True
    return deepcopy(state)


def choose_partial_order(request, order: dict) -> dict:
    """Create a demo main order for matched items and a supplementary request."""
    request_number = str(order["number"])
    state = get_workflow_state(request, request_number)
    next_update_label = state.get("next_update_label") or get_next_update_label()
    now_iso = timezone.localtime().isoformat()

    if state.get("choice") == "partial":
        return state

    if state.get("choice") == "wait_full":
        events = state.get("events", [])
        events.append(
            _event(
                "Вы изменили решение",
                "Вместо ожидания полного подбора вы выбрали оформление девяти готовых позиций.",
                "action",
            )
        )
    else:
        events = []

    main_order_number = f"{request_number}-1"
    supplementary_number = f"{request_number}-2"
    events.extend(
        [
            _event(
                "Вы выбрали частичное оформление",
                "Девять подобранных позиций будут оформлены отдельным заказом.",
                "action",
            ),
            _event(
                f"Создан основной заказ № {main_order_number}",
                "В заказ включены девять подобранных позиций на сумму 131 786 ₽. Счёт доступен в разделе документов.",
                "success",
            ),
            _event(
                f"Счёт {order['invoice']['number']} доступен",
                "Учебный счёт основного заказа можно скачать в карточке заказа.",
                "success",
            ),
            _event(
                f"Создана дополнительная заявка № {supplementary_number}",
                "Одна неподобранная позиция передана в отдельный процесс. Покупать её необязательно: решение можно принять после получения предложения.",
                "info",
            ),
        ]
    )

    return _save_state(
        request,
        request_number,
        {
            "choice": "partial",
            "main_order_number": main_order_number,
            "supplementary_number": supplementary_number,
            "next_update_label": next_update_label,
            "created_at_iso": state.get("created_at_iso") or now_iso,
            "updated_at_iso": now_iso,
            "supplementary_created_at_iso": now_iso,
            "events": events,
        },
    )


def choose_wait_for_full_order(request, order: dict) -> dict:
    """Keep the source request whole and record a buyer-facing update commitment."""
    request_number = str(order["number"])
    state = get_workflow_state(request, request_number)
    next_update_label = state.get("next_update_label") or get_next_update_label()
    now_iso = timezone.localtime().isoformat()

    # A created order and supplementary request are not silently merged back.
    if state.get("choice") == "partial":
        return state

    if state.get("choice") == "wait_full":
        return state

    events = [
        _event(
            "Вы выбрали дождаться полного подбора",
            "Заявка остаётся единой. Счёт не выставляется, пока не будет подготовлено предложение по всем позициям.",
            "action",
        ),
        _event(
            "Запланировано следующее обновление",
            f"Менеджер сообщит о результатах поиска {next_update_label.lower()}, даже если подходящий товар ещё не найден.",
            "info",
        ),
    ]

    return _save_state(
        request,
        request_number,
        {
            "choice": "wait_full",
            "next_update_label": next_update_label,
            "created_at_iso": state.get("created_at_iso") or now_iso,
            "updated_at_iso": now_iso,
            "events": events,
        },
    )


def reset_workflow(request, request_number: str) -> None:
    request.session.pop(_session_key(request_number), None)
    request.session.modified = True
