from django.urls import path

from . import views

app_name = "cabinet"

urlpatterns = [
    path("", views.request_list, name="request_list"),
    path("documents/", views.document_list, name="document_list"),
    path("documents/<slug:document_id>/", views.document_detail, name="document_detail"),
    path("<str:request_number>/", views.request_detail, name="request_detail"),
    path("<str:request_number>/choose/", views.choose_order_path, name="choose_order_path"),
    path("<str:request_number>/reset-demo/", views.reset_demo, name="reset_demo"),
    path(
        "<str:request_number>/additional/",
        views.supplementary_request_detail,
        name="supplementary_request_detail",
    ),
    path("<str:request_number>/invoice/", views.download_invoice, name="download_invoice"),
]
