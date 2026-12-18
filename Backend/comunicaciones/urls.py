from django.urls import path

from .views import (
    cancelar_cola_notificacion,
    envio_notificacion_detail,
    contactos_mail,
    cupo_mails,
    email_template_detail,
    email_template_list,
    notificacion_detail,
    notificacion_list_create,
    notice_preview,
    notice_recipient_list,
    notice_send,
    notice_types,
    opciones_comunicacion,
    resumen_comunicaciones,
    vista_previa_mail,
)

urlpatterns = [
    path("resumen/", resumen_comunicaciones, name="comunicaciones-resumen"),
    path("cupo/", cupo_mails, name="comunicaciones-cupo"),
    path("contactos-mail/", contactos_mail, name="comunicaciones-contactos-mail"),
    path("vista-previa/", vista_previa_mail, name="comunicaciones-vista-previa"),
    path("opciones/", opciones_comunicacion, name="comunicaciones-opciones"),
    path("plantillas-email/", email_template_list, name="comunicaciones-plantillas-email"),
    path("plantillas-email/<str:uso>/", email_template_detail, name="comunicaciones-plantilla-email"),
    path("avisos/tipos/", notice_types, name="comunicaciones-avisos-tipos"),
    path("avisos/destinatarios/", notice_recipient_list, name="comunicaciones-avisos-destinatarios"),
    path("avisos/vista-previa/", notice_preview, name="comunicaciones-avisos-vista-previa"),
    path("avisos/", notice_send, name="comunicaciones-avisos"),
    path("notificacion/", notificacion_list_create, name="notificacion-list-create"),
    path("notificacion/<int:pk>/", notificacion_detail, name="notificacion-detail"),
    path("notificacion/<int:pk>/cancelar-cola/", cancelar_cola_notificacion, name="notificacion-cancelar-cola"),
    path("envio-notificacion/<int:pk>/", envio_notificacion_detail, name="envio-notificacion-detail"),
]
