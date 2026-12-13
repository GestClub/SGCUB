from django.urls import path

from . import views

urlpatterns = [
    path("webhook/", views.webhook, name="whatsapp-webhook"),
    path("estado/", views.estado, name="whatsapp-estado"),
    path("plantillas/", views.plantillas, name="whatsapp-plantillas"),
    path("plantillas/sincronizar/", views.sincronizar_plantillas, name="whatsapp-plantillas-sincronizar"),
    path("plantillas/<int:pk>/", views.plantilla_detalle, name="whatsapp-plantilla-detalle"),
]
