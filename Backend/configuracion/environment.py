import os
import re
import threading
from pathlib import Path

from django.conf import settings
from django.contrib.auth.hashers import PBKDF2PasswordHasher
from django.core.cache import cache

ACCESS_KEY_HASH = "pbkdf2_sha256$1000000$8xFBylHgNcSuQD77HTplor$0UDkL4zW8O3dDTbqVT0XCsliwOIL8syEqcMNKGlMWXw="
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_SECONDS = 15 * 60
VARIABLE_NAME_PATTERN = re.compile(r"^[A-Z_][A-Z0-9_]*$")
MAX_NAME_LENGTH = 100
MAX_VALUE_LENGTH = 4000

_write_lock = threading.Lock()


class AccessDenied(Exception):
    pass


class AccessLocked(Exception):
    pass


class InvalidVariable(Exception):
    pass


def _failures_key(user):
    return f"environment-access-failures:{user.pk}"


def verify_access_key(user, key):
    failures_key = _failures_key(user)
    failures = cache.get(failures_key, 0)
    if failures >= MAX_FAILED_ATTEMPTS:
        raise AccessLocked("Demasiados intentos fallidos. Probá de nuevo en 15 minutos.")
    if not isinstance(key, str) or not key or not PBKDF2PasswordHasher().verify(key, ACCESS_KEY_HASH):
        cache.set(failures_key, failures + 1, LOCKOUT_SECONDS)
        raise AccessDenied("La clave no es correcta.")
    cache.delete(failures_key)


def validate_variable(name, value):
    errors = {}
    name = name.strip() if isinstance(name, str) else ""
    if not name:
        errors["nombre"] = ["Ingresá el nombre."]
    elif len(name) > MAX_NAME_LENGTH or not VARIABLE_NAME_PATTERN.match(name):
        errors["nombre"] = ["Usá solo mayúsculas, números y guion bajo, sin empezar con un número."]
    if not isinstance(value, str) or not value.strip():
        errors["valor"] = ["Ingresá el valor."]
    elif len(value) > MAX_VALUE_LENGTH or any(char in value for char in "\r\n\x00"):
        errors["valor"] = ["El valor no puede tener saltos de línea ni superar los 4000 caracteres."]
    if errors:
        raise InvalidVariable(errors)
    return name, value


def _line_key(line):
    stripped = line.strip()
    if not stripped or stripped.startswith("#") or "=" not in stripped:
        return None
    return stripped.split("=", 1)[0].strip()


def save_variable(name, value):
    path = Path(settings.ENV_FILE)
    with _write_lock:
        content = ""
        if path.exists():
            with open(path, encoding="utf-8-sig", newline="") as env_file:
                content = env_file.read()
        newline = "\r\n" if "\r\n" in content else "\n"
        new_line = f"{name}={value}"
        lines, replaced = [], False
        for line in content.splitlines():
            if _line_key(line) != name:
                lines.append(line)
            elif not replaced:
                lines.append(new_line)
                replaced = True
        if not replaced:
            lines.append(new_line)
        _write_atomically(path, newline.join(lines) + newline)
    return replaced


def _write_atomically(path, content):
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        with open(temporary, "w", encoding="utf-8", newline="") as temporary_file:
            temporary_file.write(content)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())
        os.replace(temporary, path)
    except OSError:
        temporary.unlink(missing_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as env_file:
            env_file.write(content)
