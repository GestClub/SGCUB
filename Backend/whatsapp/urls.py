from django.urls import path

from . import views

urlpatterns = [
    path("webhook/", views.webhook, name="whatsapp-webhook"),
    path("estado/", views.status_view, name="whatsapp-estado"),
    path("plantillas/", views.template_list, name="whatsapp-plantillas"),
    path("plantillas/sincronizar/", views.sync_templates_view, name="whatsapp-plantillas-sincronizar"),
    path("plantillas/<int:pk>/", views.template_detail, name="whatsapp-plantilla-detalle"),
    path("envios/", views.delivery_list, name="whatsapp-envios"),
    path("avisos/disponible/", views.notice_availability, name="whatsapp-avisos-disponible"),
    path("avisos/preparar/", views.notice_preview, name="whatsapp-avisos-preparar"),
    path("avisos/", views.notice_send, name="whatsapp-avisos"),
]
