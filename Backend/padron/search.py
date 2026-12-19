import unicodedata

from django.db.models import CharField, Func, Value
from django.db.models.functions import Lower, Replace

IMMUTABLE_UNACCENT = "immutable_unaccent"

ACCENT_REPLACEMENTS = {
    "a": "áàäâÁÀÄÂ",
    "e": "éèëêÉÈËÊ",
    "i": "íìïîÍÌÏÎ",
    "o": "óòöôÓÒÖÔ",
    "u": "úùüûÚÙÜÛ",
    "n": "ñÑ",
}


def normalize_text(value):
    decomposed = unicodedata.normalize("NFD", str(value or ""))
    return "".join(char for char in decomposed if not unicodedata.combining(char)).lower().strip()


def accent_free_lower(expression):
    expression = Lower(expression)
    for plain, accented_chars in ACCENT_REPLACEMENTS.items():
        for accented in accented_chars:
            expression = Replace(expression, Value(accented), Value(plain))
    return expression


class Normalized(Func):
    function = IMMUTABLE_UNACCENT
    template = "%(function)s(LOWER(%(expressions)s))"
    output_field = CharField()

    def as_sql(self, compiler, connection, **extra_context):
        return compiler.compile(accent_free_lower(self.source_expressions[0]))

    def as_postgresql(self, compiler, connection, **extra_context):
        return super().as_sql(compiler, connection, **extra_context)


def normalized_field(field):
    return Normalized(field)
