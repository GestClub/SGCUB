import subprocess

from django.core.management.base import BaseCommand, CommandError

from whatsapp.receipt_readers.local import OCR_LANGUAGE, run_tesseract, tesseract_command

CHECK_TIMEOUT = 20


class Command(BaseCommand):
    help = "Verifica que Tesseract y el idioma español estén disponibles para leer comprobantes."

    def handle(self, *args, **options):
        command = tesseract_command()
        if command is None:
            raise CommandError("No se encontró Tesseract. Instalalo o indicá su ruta en TESSERACT_CMD.")
        try:
            version = run_tesseract(command, "--version", timeout=CHECK_TIMEOUT)
            languages = run_tesseract(command, "--list-langs", timeout=CHECK_TIMEOUT)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise CommandError(f"No se pudo ejecutar Tesseract en {command}: {exc}") from exc
        first_line = (version.stdout or version.stderr).decode("utf-8", errors="replace").splitlines()[:1]
        installed = languages.stdout.decode("utf-8", errors="replace").split()
        self.stdout.write(f"Tesseract: {command}")
        self.stdout.write(f"Versión: {first_line[0] if first_line else 'desconocida'}")
        if OCR_LANGUAGE not in installed:
            raise CommandError(f"Falta el idioma «{OCR_LANGUAGE}». Instalá spa.traineddata en la carpeta tessdata.")
        self.stdout.write(self.style.SUCCESS("El idioma español está instalado. La lectura de comprobantes está lista."))
