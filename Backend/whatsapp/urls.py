from django.urls import path

from . import views

urlpatterns = [
    path("webhook/", views.webhook, name="whatsapp-webhook"),
    path("estado/", views.status_view, name="whatsapp-estado"),
    path("plantillas/", views.template_list, name="whatsapp-plantillas"),
    path("plantillas/sincronizar/", views.sync_templates_view, name="whatsapp-plantillas-sincronizar"),
    path("plantillas/<int:pk>/", views.template_detail, name="whatsapp-plantilla-detalle"),
    path("envios/", views.delivery_list, name="whatsapp-envios"),
    path("comprobantes/", views.receipt_list, name="whatsapp-comprobantes"),
    path("comprobantes/imputacion/", views.receipt_allocation, name="whatsapp-comprobantes-imputacion"),
    path("comprobantes/monto-sugerido/", views.receipt_suggested_amount, name="whatsapp-comprobantes-monto-sugerido"),
    path("comprobantes/pendientes/cantidad/", views.pending_receipt_count, name="whatsapp-comprobantes-pendientes"),
    path("comprobantes/<int:pk>/", views.receipt_detail, name="whatsapp-comprobante-detalle"),
    path("comprobantes/<int:pk>/archivo/", views.receipt_file, name="whatsapp-comprobante-archivo"),
    path("comprobantes/<int:pk>/aprobar/", views.approve_receipt_view, name="whatsapp-comprobante-aprobar"),
    path("comprobantes/<int:pk>/rechazar/", views.reject_receipt_view, name="whatsapp-comprobante-rechazar"),
    path("comprobantes/<int:pk>/no-comprobante/", views.discard_receipt_view, name="whatsapp-comprobante-descartar"),
    path("avisos/disponible/", views.notice_availability, name="whatsapp-avisos-disponible"),
    path("avisos/preparar/", views.notice_preview, name="whatsapp-avisos-preparar"),
    path("avisos/", views.notice_send, name="whatsapp-avisos"),
]
