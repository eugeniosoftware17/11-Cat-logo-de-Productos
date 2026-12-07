"""Lo que se muestra al crear una clave: el .env y el código del otro sistema, listos para copiar.

La clave solo se ve en esa página (no se guarda), así que todo se arma en ese momento.
"""


def bloque(titulo, ayuda, texto, archivo=''):
    return {'titulo': titulo, 'ayuda': ayuda, 'texto': texto.strip() + '\n', 'archivo': archivo}


def para_catalogo(request, clave, categorias):
    url = request.build_absolute_uri('/api/')
    permitidas = ', '.join(c.slug for c in categorias) or 'ninguna todavía (márcalas al editar la clave)'
    env = f'''
# Catálogo de Productos (Cloud Tech System)
CATALOGO_URL={url}
CATALOGO_CLAVE={clave}
'''
    codigo = '''
"""Consultas al Catálogo de Productos. Necesita: pip install requests python-dotenv"""
import os

import requests
from dotenv import load_dotenv

load_dotenv()
URL = os.environ['CATALOGO_URL']
CABECERAS = {'X-API-Key': os.environ['CATALOGO_CLAVE']}


def _pedir(ruta, **params):
    r = requests.get(URL + ruta, params=params, headers=CABECERAS, timeout=10)
    r.raise_for_status()
    return r.json()


def categorias():
    return _pedir('categorias/')


def buscar(texto='', categoria='', pagina=1):
    """Devuelve {'count', 'next', 'results': [{codigo, nombre, categoria, marca, modelo, foto_url}]}."""
    return _pedir('productos/', buscar=texto, categoria=categoria, page=pagina)


def producto(codigo):
    return _pedir(f'productos/{codigo}/')
'''
    uso = '''
from catalogo import buscar

for p in buscar('corona')['results']:
    print(p['nombre'], p['foto_url'])
'''
    return [
        bloque('1. Pega esto en el .env del otro sistema', f'Categorías que puede ver: {permitidas}.', env, '.env'),
        bloque('2. Crea el archivo catalogo.py en el otro sistema', 'Tiene todo para consultar el catálogo.', codigo, 'catalogo.py'),
        bloque('3. Úsalo así', 'Desde el servidor del otro sistema, nunca desde el navegador.', uso),
    ]


def para_alojamiento(request, clave, proyectos):
    url = request.build_absolute_uri('/api/alojamiento/')
    slugs = [p.slug for p in proyectos]
    principal = slugs[0] if slugs else 'ESCRIBE-AQUI-EL-PROYECTO'
    otros = f'\n# Esta clave también puede usar: {", ".join(slugs[1:])}' if len(slugs) > 1 else ''
    aviso = '' if slugs else ' Ojo: la clave todavía no tiene proyectos; márcalos al editarla.'
    env = f'''
# Alojamiento de archivos (Cloud Tech System)
ALOJAMIENTO_URL={url}
ALOJAMIENTO_CLAVE={clave}
ALOJAMIENTO_PROYECTO={principal}{otros}
'''
    codigo = '''
"""Subir, listar y borrar archivos del alojamiento. Necesita: pip install requests python-dotenv"""
import os

import requests
from dotenv import load_dotenv

load_dotenv()
URL = os.environ['ALOJAMIENTO_URL']
PROYECTO = os.environ['ALOJAMIENTO_PROYECTO']
CABECERAS = {'X-API-Key': os.environ['ALOJAMIENTO_CLAVE']}


def subir(archivo, carpeta='', nombre=None):
    """Sube una imagen o un documento y devuelve sus datos; ['url'] es el enlace público.

    archivo: uno abierto con open(ruta, 'rb') o el que llega en request.FILES['...'].
    carpeta: 'Facturas/2026' (las que falten se crean solas). Vacío = la raíz del proyecto.
    Si ya hay uno con el mismo nombre en esa carpeta, se reemplaza.
    """
    nombre = nombre or os.path.basename(getattr(archivo, 'name', '') or 'archivo')
    r = requests.post(URL + 'archivos/', headers=CABECERAS, timeout=120,
                      data={'proyecto': PROYECTO, 'carpeta': carpeta}, files={'archivo': (nombre, archivo)})
    if r.status_code >= 400:
        raise ValueError(r.json().get('detail', r.text))
    return r.json()


def listar(carpeta=None, pagina=1):
    """Los archivos del proyecto, o solo los que están en esa carpeta."""
    params = {'proyecto': PROYECTO, 'page': pagina}
    if carpeta is not None:
        params['carpeta'] = carpeta
    r = requests.get(URL + 'archivos/', params=params, headers=CABECERAS, timeout=15)
    r.raise_for_status()
    return r.json()


def eliminar(id_archivo):
    """Lo borra del alojamiento y de Cloudflare."""
    requests.delete(f'{URL}archivos/{id_archivo}/', headers=CABECERAS, timeout=15).raise_for_status()


def pesos():
    """Cuánto pesa cada proyecto y cada carpeta."""
    r = requests.get(URL + 'proyectos/', headers=CABECERAS, timeout=15)
    r.raise_for_status()
    return r.json()
'''
    uso = '''
from alojamiento import subir

# En una vista de Django:
datos = subir(request.FILES['foto'], carpeta='Productos')
enlace = datos['url']          # guárdalo en tu modelo

# O un archivo de tu PC:
with open('contrato.pdf', 'rb') as f:
    print(subir(f, carpeta='Contratos/2026')['url'])
'''
    return [
        bloque('1. Pega esto en el .env del otro sistema', f'Proyecto: {principal}.{aviso}', env, '.env'),
        bloque('2. Crea el archivo alojamiento.py en el otro sistema', 'Tiene todo para subir, listar y borrar.', codigo, 'alojamiento.py'),
        bloque('3. Úsalo así', 'Desde el servidor del otro sistema, nunca desde el navegador.', uso),
    ]
