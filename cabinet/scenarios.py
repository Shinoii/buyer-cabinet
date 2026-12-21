PROCESS_STEPS = [
    {
        "key": "received",
        "label": "Заявка",
        "title": "Заявка получена",
        "description": "Заявка зарегистрирована и передана ответственному специалисту. Мы зафиксировали состав заказа и проверяем, что все исходные данные получены.",
    },
    {
        "key": "checking",
        "label": "Проверка",
        "title": "Проверка заявки",
        "description": "Сверяем наименования, характеристики, количество и единицы измерения. Если данных недостаточно или есть противоречия, менеджер уточняет информацию до начала подбора.",
    },
    {
        "key": "matching",
        "label": "Подбор",
        "title": "Подбор товаров",
        "description": "Ищем подходящие товары у поставщиков, проверяем характеристики, наличие, цены и сроки отгрузки. Если эквивалент пока не найден, позиция остаётся в дополнительном подборе.",
    },
    {
        "key": "decision_required",
        "label": "Ваше решение",
        "title": "Предложение подготовлено — требуется ваше решение",
        "description": "Мы подготовили предложение по найденным товарам. Вы можете оформить подобранные позиции сейчас и вынести остальные в дополнительную заявку либо дождаться полного подбора и получить единый счёт.",
    },
    {
        "key": "order_confirmed",
        "label": "Согласование",
        "title": "Заказ согласован",
        "description": "Вы выбрали вариант оформления и подтвердили состав заказа. Менеджер формирует документы по согласованным позициям. Дополнительные позиции оформляются отдельно только после вашего согласия.",
    },
    {
        "key": "invoice_issued",
        "label": "Счёт",
        "title": "Счёт выставлен",
        "description": "Счёт сформирован по согласованным позициям и доступен для скачивания. Статус оплаты отображается отдельно от обработки заявки.",
    },
]

SCENARIOS = {
    "received": {
        "label": "Заявка получена",
        "title": "Заявка получена",
        "description": "Заявка зарегистрирована. Специалист проверит состав и количество товаров.",
        "step": 0,
        "show_matches": False,
        "invoice_available": False,
        "payment_label": "Счёт ещё не выставлен",
        "payment_key": "not-issued",
        "next_action": "Сейчас от вас ничего не требуется. Мы проверяем заявку.",
    },
    "checking": {
        "label": "Проверка заявки",
        "title": "Проверяем заявку",
        "description": "Сверяем исходные позиции, характеристики и количество перед подбором у поставщиков.",
        "step": 1,
        "show_matches": False,
        "invoice_available": False,
        "payment_label": "Счёт ещё не выставлен",
        "payment_key": "not-issued",
        "next_action": "После проверки начнём подбирать подходящие товары.",
    },
    "matching": {
        "label": "Подбор товаров",
        "title": "Подбираем товары",
        "description": "Для девяти позиций найдены подходящие товары. Десятая позиция ещё в работе.",
        "step": 2,
        "show_matches": True,
        "invoice_available": False,
        "payment_label": "Счёт ещё не выставлен",
        "payment_key": "not-issued",
        "next_action": "Мы продолжаем поиск по оставшейся позиции. Когда будет результат, вы сможете выбрать удобный способ оформления.",
    },
    "decision_required": {
        "label": "Требуется ваше решение",
        "title": "Предложение подготовлено",
        "description": "Девять позиций подобраны, одна ожидает подбора. Выберите, оформить готовые товары сейчас или дождаться полного комплекта.",
        "step": 3,
        "show_matches": True,
        "invoice_available": False,
        "buyer_decision_required": True,
        "payment_label": "Счёт ещё не выставлен",
        "payment_key": "not-issued",
        "next_action": "Выберите удобный вариант оформления. До вашего решения счёт не выставляется.",
    },
    "order_confirmed": {
        "label": "Заказ согласован",
        "title": "Заказ согласован",
        "description": "Вы подтвердили вариант оформления. Менеджер готовит документы по согласованным позициям.",
        "step": 4,
        "show_matches": True,
        "invoice_available": False,
        "payment_label": "Счёт ещё не выставлен",
        "payment_key": "not-issued",
        "next_action": "Сейчас от вас ничего не требуется — менеджер оформляет документы.",
    },
    "invoice_issued": {
        "label": "Счёт выставлен",
        "title": "Счёт выставлен",
        "description": "Учебный счёт подготовлен на девять подобранных позиций. Десятая позиция не включена в документ.",
        "step": 5,
        "show_matches": True,
        "invoice_available": True,
        "payment_label": "Ожидает оплаты",
        "payment_key": "unpaid",
        "next_action": "Скачайте счёт и оплатите его по реквизитам. Сроки отгрузки отсчитываются после оплаты.",
    },
    "waiting_full": {
        "label": "Ожидаем полный подбор",
        "title": "Продолжаем подбор всей заявки",
        "description": "Вы решили дождаться всех десяти позиций. Мы продолжаем поиск и сообщим о результате не позднее следующего рабочего дня.",
        "step": 2,
        "show_matches": True,
        "invoice_available": False,
        "waiting_full": True,
        "payment_label": "Счёт ещё не выставлен",
        "payment_key": "not-issued",
        "next_action": "Заявка остаётся единой. До подготовки полного предложения оплачивать ничего не нужно.",
    },
    "partial_order_created": {
        "label": "Частично оформлена",
        "title": "Основной заказ оформлен",
        "description": "Девять подобранных позиций оформлены в основной заказ. По оставшейся позиции создан отдельный процесс дополнительного подбора.",
        "step": 5,
        "show_matches": True,
        "invoice_available": True,
        "partial_order_created": True,
        "payment_label": "Ожидает оплаты",
        "payment_key": "unpaid",
        "next_action": "Скачайте счёт основного заказа. Дополнительную позицию можно будет согласовать отдельно после получения предложения.",
    },
}

# Backward-compatible query-string aliases for previous project versions.
SCENARIO_ALIASES = {
    "offer_ready": "decision_required",
    "awaiting_confirmation": "decision_required",
    "offer_confirmed": "order_confirmed",
}

SCENARIO_CHOICES = [
    (key, SCENARIOS[key]["label"])
    for key in ("received", "checking", "matching", "decision_required", "order_confirmed", "invoice_issued")
]
DEFAULT_SCENARIO = "invoice_issued"
