"""Búsqueda y orden de las tablas del alojamiento: todo va en la dirección (?q=...&orden=-peso)."""
from django.utils.http import urlencode


class Orden:
    """Lee ?orden= y arma los títulos de columna que se pueden pulsar.

    columnas: [(clave, texto)]. '-peso' es de mayor a menor. El primer clic en Peso o Fecha ya ordena de mayor a menor.
    """
    DE_MAYOR_PRIMERO = {'peso', 'fecha', 'archivos', 'carpetas'}

    def __init__(self, request, columnas, defecto='nombre'):
        self.parametros = {k: v for k, v in request.GET.items() if k in ('q', 'tipo') and v}
        permitidos = {c for c, _ in columnas} | {'-' + c for c, _ in columnas}
        pedido = request.GET.get('orden', defecto)
        self.valor = pedido if pedido in permitidos else defecto
        self.campo = self.valor.lstrip('-')
        self.descendente = self.valor.startswith('-')
        self.columnas = [self._columna(clave, texto) for clave, texto in columnas]

    def _columna(self, clave, texto):
        activa = clave == self.campo
        if activa:
            siguiente = clave if self.descendente else '-' + clave
        else:
            siguiente = '-' + clave if clave in self.DE_MAYOR_PRIMERO else clave
        flecha = ('↓' if self.descendente else '↑') if activa else ''
        if activa:
            ayuda = 'de mayor a menor' if self.descendente else 'de menor a mayor'
        else:
            ayuda = 'Ordenar'
        return {'texto': texto, 'url': '?' + urlencode(self.parametros | {'orden': siguiente}), 'flecha': flecha,
                'activa': activa, 'ayuda': ayuda, 'aria': ('descending' if self.descendente else 'ascending') if activa else 'none'}

    def ordenar(self, lista, claves):
        """Ordena una lista de Python. claves: {campo: función}."""
        return sorted(lista, key=claves[self.campo], reverse=self.descendente)

    def url_con(self, **cambios):
        """La dirección actual con otros filtros (para Todos / Imágenes / Documentos)."""
        datos = {k: v for k, v in (self.parametros | {'orden': self.valor} | cambios).items() if v}
        return '?' + urlencode(datos)
