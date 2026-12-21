from django.urls import path

from .views import (
    backup_restore,
    backup_run,
    backup_status,
    configuracion_general,
    environment_finish,
    environment_logs,
    environment_save,
    environment_status,
    environment_verify,
    guardar_configuracion,
    historial_configuracion,
)

urlpatterns = [
    path("", configuracion_general, name="configuracion-general"),
    path("guardar/", guardar_configuracion, name="configuracion-guardar"),
    path("historial/", historial_configuracion, name="historial-configuracion"),
    path("backup/", backup_status, name="configuracion-backup"),
    path("backup/ejecutar/", backup_run, name="configuracion-backup-ejecutar"),
    path("backup/restaurar/", backup_restore, name="configuracion-backup-restaurar"),
    path("claves/", environment_save, name="configuracion-claves"),
    path("claves/verificar/", environment_verify, name="configuracion-claves-verificar"),
    path("claves/finalizar/", environment_finish, name="configuracion-claves-finalizar"),
    path("claves/estado/", environment_status, name="configuracion-claves-estado"),
    path("registros/", environment_logs, name="configuracion-registros"),
]
