from django.test import TestCase
from django.urls import reverse

from manager_portal.models import (
    ManagedRequest,
    Manager,
    ManagerDocument,
    ManagerEvent,
)
from manager_portal.services.demo_data import ensure_demo_data


class ManagerWorkspaceTests(TestCase):
    def setUp(self):
        ensure_demo_data()
        self.ivanov = Manager.objects.get(slug="ivanov")
        self.petrov = Manager.objects.get(slug="petrov")
        self.smirnova = Manager.objects.get(slug="smirnova")

    def select_manager(self, manager):
        session = self.client.session
        session["demo_manager_slug"] = manager.slug
        session.save()

    def test_manager_selection_opens_workspace(self):
        response = self.client.post(
            reverse("manager_portal:select_manager"),
            {"manager": self.ivanov.slug},
        )
        self.assertRedirects(response, reverse("manager_portal:dashboard"))
        self.assertEqual(self.client.session["demo_manager_slug"], self.ivanov.slug)

    def test_unassigned_request_can_be_claimed_once(self):
        record = ManagedRequest.objects.get(number="853934")
        self.select_manager(self.ivanov)
        response = self.client.post(reverse("manager_portal:claim", args=[record.number]))
        self.assertRedirects(
            response,
            reverse("manager_portal:request_detail", args=[record.number]),
        )
        record.refresh_from_db()
        self.assertEqual(record.responsible_manager_id, self.ivanov.id)
        self.assertTrue(
            ManagerEvent.objects.filter(
                request=record,
                actor=self.ivanov,
                action="claimed",
            ).exists()
        )

    def test_second_manager_cannot_take_already_claimed_request(self):
        record = ManagedRequest.objects.get(number="853934")
        self.select_manager(self.ivanov)
        self.client.post(reverse("manager_portal:claim", args=[record.number]))
        event_count = ManagerEvent.objects.filter(request=record, action="claimed").count()

        self.select_manager(self.petrov)
        self.client.post(reverse("manager_portal:claim", args=[record.number]))
        record.refresh_from_db()
        self.assertEqual(record.responsible_manager_id, self.ivanov.id)
        self.assertEqual(
            ManagerEvent.objects.filter(request=record, action="claimed").count(),
            event_count,
        )

    def test_other_manager_can_view_but_not_edit_request(self):
        record = ManagedRequest.objects.get(number="853937")
        item = record.items.first()
        self.select_manager(self.ivanov)

        detail = self.client.get(
            reverse("manager_portal:request_detail", args=[record.number])
        )
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, "Заявка закреплена за другим менеджером")

        response = self.client.post(
            reverse("manager_portal:save_item", args=[record.number, item.id]),
            {
                "supplier_name": "Попытка изменения",
                "supplier_sku": "HACK-1",
                "supplier_quantity": "1",
                "unit_price": "100.00",
                "shipping_eta": "1 день",
            },
        )
        self.assertEqual(response.status_code, 403)
        item.refresh_from_db()
        self.assertNotEqual(item.supplier_name, "Попытка изменения")

    def test_unassigned_request_is_read_only_until_claimed(self):
        record = ManagedRequest.objects.get(number="853938")
        self.select_manager(self.ivanov)
        item = record.items.first()
        response = self.client.post(
            reverse("manager_portal:save_item", args=[record.number, item.id]),
            {
                "supplier_name": "Новый товар",
                "supplier_sku": "SKU-1",
                "supplier_quantity": "1",
                "unit_price": "100.00",
                "shipping_eta": "2 дня",
            },
        )
        self.assertEqual(response.status_code, 403)

    def test_manager_pages_are_available_after_demo_selection(self):
        self.select_manager(self.smirnova)
        for route_name in (
            "manager_portal:dashboard",
            "manager_portal:request_list",
            "manager_portal:my_requests",
            "manager_portal:document_list",
            "manager_portal:history",
        ):
            response = self.client.get(reverse(route_name))
            self.assertIn(response.status_code, (200, 302), route_name)

    def test_sent_offer_can_be_revised_and_new_version_is_created(self):
        record = ManagedRequest.objects.get(number="853935")
        self.select_manager(self.petrov)
        record.stage = ManagedRequest.Stage.DECISION_REQUIRED
        record.offer_version = 1
        record.save(update_fields=("stage", "offer_version"))
        original_item = record.items.first()
        original_supplier_name = original_item.supplier_name
        ManagerDocument.objects.get_or_create(
            document_type=ManagerDocument.DocumentType.OFFER,
            number="KP-853935-1",
            defaults={
                "request": record,
                "title": "Коммерческое предложение (редакция 1)",
                "amount_kopecks": record.amount_kopecks,
                "snapshot": {
                    "items": [
                        {
                            "position_number": original_item.position_number,
                            "customer_name": original_item.customer_name,
                            "supplier_name": original_item.supplier_name,
                            "supplier_sku": original_item.supplier_sku,
                            "quantity": str(original_item.quantity),
                            "supplier_quantity_display": str(
                                original_item.supplier_quantity or original_item.quantity
                            ),
                            "unit": original_item.unit,
                            "unit_price_kopecks": original_item.unit_price_kopecks,
                            "line_total_kopecks": original_item.line_total_kopecks,
                            "shipping_eta": original_item.shipping_eta,
                        }
                    ]
                },
            },
        )

        response = self.client.post(
            reverse("manager_portal:change_stage", args=[record.number]),
            {"action": "start_offer_revision"},
        )
        self.assertRedirects(
            response,
            reverse("manager_portal:request_detail", args=[record.number]),
        )
        record.refresh_from_db()
        self.assertEqual(record.stage, ManagedRequest.Stage.MATCHING)
        self.assertEqual(record.offer_version, 1)

        item = record.items.first()
        requested_quantity = item.quantity
        response = self.client.post(
            reverse("manager_portal:save_item", args=[record.number, item.id]),
            {
                "supplier_name": "Обновлённый товар поставщика",
                "supplier_sku": "REV-001",
                "supplier_quantity": "2",
                "unit_price": "125.50",
                "shipping_eta": "",
            },
        )
        self.assertRedirects(
            response,
            reverse("manager_portal:request_detail", args=[record.number]),
        )
        item.refresh_from_db()
        self.assertEqual(item.supplier_name, "Обновлённый товар поставщика")
        self.assertEqual(item.quantity, requested_quantity)
        self.assertEqual(item.supplier_quantity, 2)
        self.assertEqual(item.shipping_eta, "")

        response = self.client.post(
            reverse("manager_portal:change_stage", args=[record.number]),
            {"action": "prepare_offer"},
        )
        self.assertRedirects(
            response,
            reverse("manager_portal:request_detail", args=[record.number]),
        )
        record.refresh_from_db()
        self.assertEqual(record.stage, ManagedRequest.Stage.DECISION_REQUIRED)
        self.assertEqual(record.offer_version, 2)
        self.assertTrue(
            ManagerDocument.objects.filter(
                request=record,
                document_type=ManagerDocument.DocumentType.OFFER,
                number="KP-853935-2",
            ).exists()
        )
        old_offer = ManagerDocument.objects.get(number="KP-853935-1")
        old_offer_response = self.client.get(
            reverse("manager_portal:open_document", args=[old_offer.id])
        )
        self.assertEqual(old_offer_response.status_code, 200)
        self.assertContains(old_offer_response, original_supplier_name)
        self.assertNotContains(old_offer_response, "Обновлённый товар поставщика")

    def test_non_responsible_manager_cannot_change_stage(self):
        record = ManagedRequest.objects.get(number="853935")
        self.select_manager(self.ivanov)
        response = self.client.post(
            reverse("manager_portal:change_stage", args=[record.number]),
            {"action": "simulate_approval"},
        )
        self.assertEqual(response.status_code, 403)

    def test_sent_offer_locks_product_editing_until_revision_is_started(self):
        record = ManagedRequest.objects.get(number="853935")
        self.select_manager(self.petrov)
        record.stage = ManagedRequest.Stage.DECISION_REQUIRED
        record.save(update_fields=("stage",))
        item = record.items.first()
        original_supplier = item.supplier_name

        response = self.client.post(
            reverse("manager_portal:save_item", args=[record.number, item.id]),
            {
                "supplier_name": "Изменение без новой редакции",
                "supplier_sku": "NO-REV",
                "supplier_quantity": "1",
                "unit_price": "100.00",
                "shipping_eta": "1 день",
            },
        )
        self.assertRedirects(
            response,
            reverse("manager_portal:request_detail", args=[record.number]),
        )
        item.refresh_from_db()
        self.assertEqual(item.supplier_name, original_supplier)

