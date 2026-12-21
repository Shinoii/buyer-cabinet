from django.urls import path

from . import views

app_name = "manager_portal"

urlpatterns = [
    path("", views.manager_entry, name="entry"),
    path("select/", views.select_manager, name="select_manager"),
    path("change-manager/", views.change_manager, name="change_manager"),
    path("workspace/", views.dashboard, name="dashboard"),
    path("requests/", views.request_list, name="request_list"),
    path("my-requests/", views.my_requests, name="my_requests"),
    path("requests/<str:request_number>/", views.request_detail, name="request_detail"),
    path("requests/<str:request_number>/claim/", views.claim, name="claim"),
    path("requests/<str:request_number>/items/<int:item_id>/save/", views.save_item, name="save_item"),
    path("requests/<str:request_number>/stage/", views.change_request_stage, name="change_stage"),
    path("requests/<str:request_number>/paid/", views.mark_paid, name="mark_paid"),
    path("requests/<str:request_number>/invoice/", views.upload_invoice, name="upload_invoice"),
    path("requests/<str:request_number>/shipment/", views.update_shipment, name="update_shipment"),
    path("documents/", views.document_list, name="document_list"),
    path("documents/<int:document_id>/open/", views.open_document, name="open_document"),
    path("history/", views.history, name="history"),
]
