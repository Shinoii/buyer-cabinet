import json
from functools import lru_cache

from django.conf import settings
from django.http import Http404

ORDER_FILE = settings.BASE_DIR / "cabinet" / "data" / "order.json"


@lru_cache(maxsize=1)
def load_order_data():
    try:
        return json.loads(ORDER_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Не удалось загрузить учебную заявку: {error}") from error


def get_order(request_number: str):
    order = load_order_data()
    if str(order.get("number")) != str(request_number):
        raise Http404("Заявка не найдена")
    return order
