import json
from copy import deepcopy
from datetime import date
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.test import TestCase
from django.urls import reverse


class TestBuyerCabinetPages(TestCase):
    def setUp(self):
        self.order = json.loads(
            (Path(settings.BASE_DIR) / "cabinet" / "data" / "order.json").read_text(encoding="utf-8")
        )
        self.detail_url = reverse("cabinet:request_detail", args=[self.order["number"]])
        self.choose_url = reverse("cabinet:choose_order_path", args=[self.order["number"]])
        self.invoice_url = reverse("cabinet:download_invoice", args=[self.order["number"]])
        self.additional_url = reverse(
            "cabinet:supplementary_request_detail", args=[self.order["number"]]
        )

    def test_request_list_is_available(self):
        response = self.client.get(reverse("cabinet:request_list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Заявки")
        self.assertContains(response, "853933")
        self.assertContains(response, "131 786 ₽")

    def test_request_list_renders_dashboard_customizer_and_collapsible_filters(self):
        response = self.client.get(reverse("cabinet:request_list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Настроить вид")
        self.assertContains(response, 'data-dashboard-card="requests"')
        self.assertContains(response, 'data-dashboard-card="matched"')
        self.assertContains(response, 'data-dashboard-card="amount"')
        self.assertContains(response, 'data-dashboard-preference-key="buyer-cabinet-dashboard-cards-v1"')
        self.assertContains(response, "Фильтры и сортировка")
        self.assertContains(response, "app.css?v=11")

    def test_request_list_calculates_total_known_amount_across_request_rows(self):
        self.client.post(self.choose_url, {"choice": "partial", "from_scenario": "decision_required"})
        response = self.client.get(reverse("cabinet:request_list"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_known_amount_kopecks"], self.order["totalKopecks"])

    def test_documents_page_lists_available_invoice(self):
        response = self.client.get(reverse("cabinet:document_list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Реестр документов")
        self.assertContains(response, "DEMO-853933")
        self.assertContains(response, "Счёт на оплату")
        self.assertEqual(response.context["document_count"], 1)

    def test_documents_filters_and_sorting_are_one_collapsible_block(self):
        response = self.client.get(reverse("cabinet:document_list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="request-filter-dropdown documents-filter-dropdown"')
        self.assertContains(response, "Фильтры и сортировка")
        self.assertContains(response, "Номер документа")
        self.assertContains(response, "Дата документа")

    def test_document_filter_block_opens_when_filters_are_applied(self):
        response = self.client.get(reverse("cabinet:document_list"), {"type": "invoice"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="request-filter-dropdown documents-filter-dropdown" open')

    def test_request_detail_has_collapsible_request_history(self):
        response = self.client.get(self.detail_url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="request-history-details"')
        self.assertContains(response, "История заявки")
        self.assertContains(response, "Показать историю")
        self.assertContains(response, "Скрыть историю")
        self.assertNotContains(response, 'class="request-history-details" open')

    def test_documents_page_renders_independent_view_customizer(self):
        response = self.client.get(reverse("cabinet:document_list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Настроить вид")
        self.assertContains(response, 'data-dashboard-preference-key="buyer-cabinet-document-cards-v1"')
        self.assertContains(response, 'data-dashboard-card="documents"')
        self.assertContains(response, 'data-dashboard-card="invoices"')
        self.assertContains(response, 'data-dashboard-card="supplementary"')
        self.assertContains(response, "app.css?v=11")

    def test_documents_page_includes_supplementary_request_after_partial_choice(self):
        self.client.post(self.choose_url, {"choice": "partial", "from_scenario": "decision_required"})
        response = self.client.get(reverse("cabinet:document_list"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["document_count"], 2)
        self.assertContains(response, "Дополнительная заявка")
        self.assertContains(response, "853933-2")

    def test_document_registry_filters_by_type_and_parent_order_number(self):
        self.client.post(self.choose_url, {"choice": "partial", "from_scenario": "decision_required"})
        response = self.client.get(
            reverse("cabinet:document_list"),
            {"type": "supplementary_request", "order_number": "853933"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["filtered_document_count"], 1)
        self.assertEqual(response.context["document_rows"][0]["kind"], "supplementary_request")

    def test_document_registry_filters_by_document_number_and_calendar_date(self):
        response = self.client.get(
            reverse("cabinet:document_list"),
            {
                "document_number": "DEMO-853933",
                "date_from": "2026-12-21",
                "date_to": "2026-12-21",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["filtered_document_count"], 1)
        self.assertEqual(response.context["document_rows"][0]["number"], "DEMO-853933")

    def test_document_registry_filters_by_amount(self):
        response = self.client.get(
            reverse("cabinet:document_list"),
            {"amount_min": "130000", "amount_max": "132000"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["filtered_document_count"], 1)

    def test_documents_are_not_available_while_waiting_for_full_selection(self):
        self.client.post(self.choose_url, {"choice": "wait_full", "from_scenario": "decision_required"})
        response = self.client.get(reverse("cabinet:document_list"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["document_count"], 0)
        self.assertContains(response, "Документы не найдены")
        self.assertEqual(
            self.client.get(reverse("cabinet:document_detail", args=[f"invoice-{self.order['number']}"])).status_code,
            404,
        )

    def test_invoice_document_preview_opens_inline(self):
        response = self.client.get(
            reverse("cabinet:document_detail", args=[f"invoice-{self.order['number']}"])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertNotIn("attachment", response.get("Content-Disposition", ""))

    def test_supplementary_request_document_can_be_previewed(self):
        self.client.post(self.choose_url, {"choice": "partial", "from_scenario": "decision_required"})
        response = self.client.get(
            reverse("cabinet:document_detail", args=["supplementary-853933-2"])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Печать / Сохранить PDF")
        self.assertContains(response, "Тройник DN160/110 45°")

    def test_request_list_has_collapsible_list_filters(self):
        response = self.client.get(reverse("cabinet:request_list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Поиск по номеру заявки")
        self.assertContains(response, "Тип заявки")
        self.assertContains(response, "Этап обработки")
        self.assertContains(response, "Статус оплаты")
        self.assertContains(response, "Дата создания")
        self.assertContains(response, "Сначала требующие действия")
        self.assertContains(response, "Последняя активность")
        self.assertContains(response, "Требуется оплата")

    def test_request_list_searches_by_request_number(self):
        response = self.client.get(reverse("cabinet:request_list"), {"q": "853933"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["filtered_request_count"], 1)
        self.assertContains(response, "853933")

    def test_request_list_filters_by_processing_and_payment_status(self):
        response = self.client.get(
            reverse("cabinet:request_list"),
            {"status": "invoice_issued", "payment": "pending"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["filtered_request_count"], 1)
        self.assertEqual(response.context["request_rows"][0]["status"], "invoice_issued")
        self.assertEqual(response.context["request_rows"][0]["payment_status"], "pending")

    def test_request_list_filters_by_request_type(self):
        self.client.post(self.choose_url, {"choice": "partial", "from_scenario": "decision_required"})
        response = self.client.get(reverse("cabinet:request_list"), {"type": "supplementary"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["filtered_request_count"], 1)
        self.assertTrue(response.context["request_rows"][0]["is_supplementary"])

    def test_request_list_filters_by_created_date(self):
        response = self.client.get(
            reverse("cabinet:request_list"),
            {"date_from": "2026-12-18", "date_to": "2026-12-18"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["filtered_request_count"], 1)
        self.assertEqual(response.context["request_rows"][0]["created_at_label"], "18.12.2026")

    def test_request_list_rejects_reversed_created_date_range(self):
        response = self.client.get(
            reverse("cabinet:request_list"),
            {"date_from": "2026-12-22", "date_to": "2026-12-18"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["filtered_request_count"], 0)
        self.assertTrue(response.context["filter_values"]["date_range_invalid"])

    def test_buyer_action_rows_are_prioritized_before_amount_sort(self):
        rows = [
            {
                "number": "REQ-EXPENSIVE", "parent_number": "REQ-EXPENSIVE", "customer_name": "Test",
                "status": "invoice_issued", "status_label": "Счёт выставлен", "status_note": "Test",
                "status_color": "blue", "matched_count": 1, "total_count": 1, "progress_percent": 100,
                "amount_kopecks": 9000000, "amount_available": True, "amount_note": "Test",
                "payment_status": "pending", "payment_label": "Ожидает оплаты", "href": self.detail_url,
                "is_supplementary": False, "requires_action": False, "last_activity_sort": 100,
            },
            {
                "number": "REQ-ACTION", "parent_number": "REQ-ACTION", "customer_name": "Test",
                "status": "invoice_issued", "status_label": "Счёт выставлен", "status_note": "Test",
                "status_color": "blue", "matched_count": 1, "total_count": 1, "progress_percent": 100,
                "amount_kopecks": 100000, "amount_available": True, "amount_note": "Test",
                "payment_status": "pending", "payment_label": "Ожидает оплаты", "href": self.detail_url,
                "is_supplementary": False, "requires_action": True, "last_activity_sort": 50,
            },
        ]
        with patch("cabinet.views._build_request_list_rows", return_value=rows):
            response = self.client.get(
                reverse("cabinet:request_list"), {"sort": "amount_desc", "priority": "1"}
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["request_rows"][0]["number"], "REQ-ACTION")

    def test_priority_can_be_disabled(self):
        rows = [
            {
                "number": "REQ-EXPENSIVE", "parent_number": "REQ-EXPENSIVE", "customer_name": "Test",
                "status": "invoice_issued", "status_label": "Счёт выставлен", "status_note": "Test",
                "status_color": "blue", "matched_count": 1, "total_count": 1, "progress_percent": 100,
                "amount_kopecks": 9000000, "amount_available": True, "amount_note": "Test",
                "payment_status": "pending", "payment_label": "Ожидает оплаты", "href": self.detail_url,
                "is_supplementary": False, "requires_action": False, "last_activity_sort": 100,
            },
            {
                "number": "REQ-ACTION", "parent_number": "REQ-ACTION", "customer_name": "Test",
                "status": "invoice_issued", "status_label": "Счёт выставлен", "status_note": "Test",
                "status_color": "blue", "matched_count": 1, "total_count": 1, "progress_percent": 100,
                "amount_kopecks": 100000, "amount_available": True, "amount_note": "Test",
                "payment_status": "pending", "payment_label": "Ожидает оплаты", "href": self.detail_url,
                "is_supplementary": False, "requires_action": True, "last_activity_sort": 50,
            },
        ]
        with patch("cabinet.views._build_request_list_rows", return_value=rows):
            response = self.client.get(
                reverse("cabinet:request_list"), {"sort": "amount_desc", "priority": "0"}
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["request_rows"][0]["number"], "REQ-EXPENSIVE")

    def test_request_list_sorts_by_last_activity(self):
        rows = [
            {
                "number": f"REQ-{activity}", "parent_number": f"REQ-{activity}", "customer_name": "Test",
                "status": "matching", "status_label": "Подбор", "status_note": "Test",
                "status_color": "amber", "matched_count": 1, "total_count": 1, "progress_percent": 100,
                "amount_kopecks": 100000, "amount_available": True, "amount_note": "Test",
                "payment_status": "not_issued", "payment_label": "Не выставлен", "href": self.detail_url,
                "is_supplementary": False, "requires_action": False, "last_activity_sort": activity,
            }
            for activity in (100, 200)
        ]
        with patch("cabinet.views._build_request_list_rows", return_value=rows):
            response = self.client.get(
                reverse("cabinet:request_list"), {"sort": "activity_desc", "priority": "0"}
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["request_rows"][0]["number"], "REQ-200")

    def test_request_list_amount_range_excludes_rows_without_amount(self):
        self.client.post(self.choose_url, {"choice": "partial", "from_scenario": "decision_required"})
        response = self.client.get(
            reverse("cabinet:request_list"),
            {"amount_min": "100000", "amount_max": "150000"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["filtered_request_count"], 1)
        self.assertFalse(response.context["request_rows"][0]["is_supplementary"])

    def test_request_list_sorts_by_amount_with_unknown_amounts_last(self):
        self.client.post(self.choose_url, {"choice": "partial", "from_scenario": "decision_required"})
        response = self.client.get(reverse("cabinet:request_list"), {"sort": "amount_asc"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["request_rows"][0]["amount_kopecks"], self.order["totalKopecks"])
        self.assertIsNone(response.context["request_rows"][1]["amount_kopecks"])

    def test_request_list_paginates_ten_rows_and_preserves_filters(self):
        rows = []
        for index in range(12):
            rows.append(
                {
                    "number": f"REQ-{index:03d}",
                    "parent_number": f"REQ-{index:03d}",
                    "customer_name": "ООО Тест",
                    "status": "invoice_issued",
                    "status_label": "Счёт выставлен",
                    "status_note": "Тестовая строка",
                    "status_color": "blue",
                    "matched_count": 1,
                    "total_count": 1,
                    "progress_percent": 100,
                    "amount_kopecks": (index + 1) * 10000,
                    "amount_available": True,
                    "amount_note": "Тест",
                    "payment_status": "pending",
                    "payment_label": "Ожидает оплаты",
                    "href": self.detail_url,
                    "is_supplementary": False,
                    "requires_action": False,
                    "created_date": date(2026, 12, 18),
                    "last_activity_sort": float(index),
                }
            )

        with patch("cabinet.views._build_request_list_rows", return_value=rows):
            response = self.client.get(
                reverse("cabinet:request_list"),
                {
                    "status": "invoice_issued",
                    "type": "main",
                    "date_from": "2026-12-18",
                    "sort": "amount_desc",
                    "priority": "0",
                    "page": "2",
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["request_rows"]), 2)
        self.assertEqual(response.context["page_obj"].number, 2)
        self.assertIn("status=invoice_issued", response.context["pagination_query"])
        self.assertIn("type=main", response.context["pagination_query"])
        self.assertIn("date_from=2026-12-18", response.context["pagination_query"])
        self.assertIn("sort=amount_desc", response.context["pagination_query"])
        self.assertIn("priority=0", response.context["pagination_query"])

    def test_supplementary_request_history_is_collapsible_by_default(self):
        self.client.post(self.choose_url, {"choice": "partial", "from_scenario": "decision_required"})
        response = self.client.get(self.additional_url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            '<details class="request-history-details">'
        )
        self.assertContains(response, "История дополнительной заявки")

    def test_request_detail_shows_nine_matched_positions_and_pending_item(self):
        response = self.client.get(self.detail_url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Тройник DN160/110 45°")
        self.assertContains(response, "Подбор продолжается")
        self.assertContains(response, "131 786 ₽")
        self.assertContains(response, "Счёт выставлен")

    def test_invoice_download_button_is_hidden_before_invoice_is_issued(self):
        response = self.client.get(self.detail_url, {"scenario": "decision_required"})

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Скачать счёт PDF")
        self.assertContains(response, "Счёт ещё не выставлен")
        self.assertEqual(self.client.get(self.invoice_url + "?scenario=decision_required").status_code, 404)

    def test_received_scenario_hides_supplier_offers_and_matched_history(self):
        response = self.client.get(self.detail_url, {"scenario": "received"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Заявка получена")
        self.assertContains(response, "Уточняется")
        self.assertNotContains(response, "Труба ПВХ Sinikon DN110")
        self.assertNotContains(response, "Подобрано 9 из 10 позиций")

    def test_decision_stage_offers_partial_and_full_wait_choices(self):
        response = self.client.get(self.detail_url, {"scenario": "decision_required"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Оформить подобранные товары сейчас")
        self.assertContains(response, "Дождаться полного подбора")
        self.assertContains(response, "131 786 ₽")
        self.assertContains(response, "Следующее обновление")
        self.assertContains(response, "Не позднее")

    def test_partial_choice_creates_main_order_and_supplementary_request(self):
        response = self.client.post(self.choose_url, {"choice": "partial", "from_scenario": "decision_required"})

        self.assertEqual(response.status_code, 302)
        detail = self.client.get(response.url)
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, "Основной заказ оформлен")
        self.assertContains(detail, "853933-1")
        self.assertContains(detail, "853933-2")
        self.assertContains(detail, "Скачать счёт PDF")
        self.assertContains(detail, "Учебный счёт по заявке № 853933")

        additional = self.client.get(self.additional_url)
        self.assertEqual(additional.status_code, 200)
        self.assertContains(additional, "Тройник DN160/110 45°")
        self.assertContains(additional, "Документы по дополнительной заявке")
        self.assertContains(additional, "Счёт на оплату")
        self.assertContains(additional, "только после вашего согласия")

    def test_partial_choice_makes_invoice_download_available(self):
        self.client.post(self.choose_url, {"choice": "partial", "from_scenario": "decision_required"})
        response = self.client.get(self.invoice_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertIn("attachment", response["Content-Disposition"])
        downloaded_file = b"".join(response.streaming_content)
        self.assertTrue(downloaded_file.startswith(b"%PDF"))

    def test_wait_choice_keeps_request_whole_and_hides_invoice(self):
        response = self.client.post(self.choose_url, {"choice": "wait_full", "from_scenario": "decision_required"})

        self.assertEqual(response.status_code, 302)
        detail = self.client.get(response.url)
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, "Вы выбрали дождаться полного подбора")
        self.assertContains(detail, "Не позднее")
        self.assertContains(detail, "Счёт ещё не выставлен")
        self.assertNotContains(detail, "Скачать счёт PDF")
        self.assertEqual(self.client.get(self.invoice_url).status_code, 404)
        # A query-string demo override must not bypass the buyer's committed choice.
        forced_invoice_preview = self.client.get(self.detail_url, {"scenario": "invoice_issued"})
        self.assertContains(forced_invoice_preview, "Вы выбрали дождаться полного подбора")
        self.assertNotContains(forced_invoice_preview, "Скачать счёт PDF")
        self.assertEqual(
            self.client.get(self.invoice_url + "?scenario=invoice_issued").status_code,
            404,
        )

        additional = self.client.get(self.additional_url)
        self.assertEqual(additional.status_code, 404)

    def test_next_update_date_skips_weekend(self):
        with patch("cabinet.services.workflow.timezone.localdate", return_value=date(2026, 12, 25)):
            response = self.client.post(
                self.choose_url,
                {"choice": "wait_full", "from_scenario": "decision_required"},
            )
        self.assertEqual(response.status_code, 302)
        detail = self.client.get(response.url)
        self.assertContains(detail, "Не позднее 28 декабря 2026 года")

    def test_buyer_can_change_wait_choice_to_partial_but_not_reverse_created_order(self):
        self.client.post(self.choose_url, {"choice": "wait_full", "from_scenario": "decision_required"})
        self.client.post(self.choose_url, {"choice": "partial", "from_scenario": "waiting_full"})
        detail = self.client.get(self.detail_url)
        self.assertContains(detail, "Основной заказ оформлен")
        self.assertContains(detail, "853933-2")

        self.client.post(self.choose_url, {"choice": "wait_full", "from_scenario": "partial_order_created"})
        detail_after_second_choice = self.client.get(self.detail_url)
        self.assertContains(detail_after_second_choice, "Основной заказ оформлен")
        self.assertContains(detail_after_second_choice, "Вы выбрали дождаться полного подбора")
        self.assertContains(detail_after_second_choice, "Вы изменили решение")


    def test_request_list_shows_supplementary_request_after_partial_choice(self):
        self.client.post(self.choose_url, {"choice": "partial", "from_scenario": "decision_required"})
        response = self.client.get(reverse("cabinet:request_list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "853933-1")
        self.assertContains(response, "853933-2")
        self.assertContains(response, "2 заявки")
        self.assertContains(response, "ДОПОЛНИТЕЛЬНАЯ")

    def test_buyer_cannot_choose_partial_path_from_invoice_stage(self):
        response = self.client.post(
            self.choose_url,
            {"choice": "partial", "from_scenario": "invoice_issued"},
        )
        self.assertEqual(response.status_code, 400)

    def test_reset_demo_clears_session_choice(self):
        self.client.post(self.choose_url, {"choice": "partial", "from_scenario": "decision_required"})
        reset_url = reverse("cabinet:reset_demo", args=[self.order["number"]])
        self.client.post(reset_url)

        response = self.client.get(self.detail_url)
        self.assertContains(response, "Счёт выставлен")
        self.assertNotContains(response, "Основной заказ оформлен")

    def test_additional_request_is_not_available_before_partial_choice(self):
        response = self.client.get(self.additional_url)
        self.assertEqual(response.status_code, 404)

    def test_unknown_request_returns_404(self):
        response = self.client.get(reverse("cabinet:request_detail", args=["000000"]))
        self.assertEqual(response.status_code, 404)

    def test_invoice_download_returns_the_uploaded_pdf_for_training_invoice(self):
        response = self.client.get(self.invoice_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertIn("attachment", response["Content-Disposition"])
        downloaded_file = b"".join(response.streaming_content)
        self.assertTrue(downloaded_file.startswith(b"%PDF"))

    def test_item_status_filter_shows_only_matched_positions(self):
        response = self.client.get(self.detail_url, {"status": "matched"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["filtered_count"], 9)
        self.assertTrue(all(item["is_matched"] for item in response.context["page_obj"]))

    def test_item_status_filter_shows_only_pending_positions(self):
        response = self.client.get(self.detail_url, {"status": "pending"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["filtered_count"], 1)
        self.assertFalse(response.context["page_obj"][0]["is_matched"])

    def test_numeric_and_shipping_filters_can_be_combined(self):
        response = self.client.get(
            self.detail_url,
            {
                "status": "matched",
                "quantity_min": "10",
                "quantity_max": "10",
                "price_min": "4800",
                "sum_min": "48000",
                "shipping": "5-7",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["filtered_count"], 1)
        self.assertEqual(response.context["page_obj"][0]["id"], 8)

    def test_item_pagination_displays_ten_items_per_page_and_keeps_filters(self):
        order_with_more_items = deepcopy(self.order)
        for item_id in (11, 12, 13):
            extra_item = deepcopy(order_with_more_items["items"][0])
            extra_item["id"] = item_id
            order_with_more_items["items"].append(extra_item)
        order_with_more_items["totalCount"] = len(order_with_more_items["items"])

        with patch("cabinet.views.get_order", return_value=order_with_more_items):
            response = self.client.get(
                self.detail_url,
                {"status": "matched", "page": "2"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["page_obj"]), 2)
        self.assertEqual(response.context["page_obj"].number, 2)
        self.assertIn("status=matched", response.context["pagination_query"])
        self.assertContains(response, "page=1")
        self.assertContains(response, "pagination-page is-current")

    def test_matched_line_totals_equal_invoice_total(self):
        matched_total = sum(
            item["lineTotalKopecks"]
            for item in self.order["items"]
            if item["status"] == "matched"
        )
        self.assertEqual(matched_total, self.order["totalKopecks"])
