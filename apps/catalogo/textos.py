"""Funciones para los nombres de productos y categorías."""
import re
import unicodedata


def en_mayusculas(texto):
    """Quita espacios sobrantes y pasa a mayúsculas: ' corona  pequeña' -> 'CORONA PEQUEÑA'."""
    return unicodedata.normalize('NFC', ' '.join(texto.split())).upper()


def normalizar(texto):
    """Texto para buscar: sin acentos y en minúsculas ('PEQUEÑA' -> 'pequena')."""
    sin_acentos = unicodedata.normalize('NFD', ' '.join(texto.split()))
    return ''.join(c for c in sin_acentos if not unicodedata.combining(c)).lower()


def nombre_desde_archivo(archivo, abreviaturas=None):
    """'CORONA-PN.png' -> 'CORONA PEQUEÑA' (con la abreviatura PN = PEQUEÑA)."""
    base = re.sub(r'\.[^.]+$', '', archivo)
    palabras = en_mayusculas(re.sub(r'[-_]+', ' ', base)).split()
    return ' '.join((abreviaturas or {}).get(p, p) for p in palabras)
