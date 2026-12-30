# Catálogo de Productos — Cloud Tech System

Depósito central de productos con foto. Los demás sistemas lo consultan por API.

## En tu PC
```
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env          (y pon una SECRET_KEY)
.venv\Scripts\python manage.py migrate
.venv\Scripts\python manage.py createsuperuser
.venv\Scripts\python manage.py runserver 8040
```
Panel: http://localhost:8040/

`DB_ENGINE` en el `.env` elige la base: `mysql` (la del servidor) o `sqlite` (solo en tu PC).
Con `mysql`, la primera vez corre también `python manage.py createcachetable`.
Las pruebas se corren con SQLite: `$env:DB_ENGINE='sqlite'; python manage.py test; Remove-Item Env:DB_ENGINE`

Sin datos de R2, las fotos se guardan en `media/`.

## Categorías
Hay dos niveles: la **categoría principal** (BEBIDAS) y sus **subcategorías** (RON, AGUA, JUGO). Los productos van dentro de ellas.
En **Categorías** se agregan, se cambian y se mueven de una principal a otra. En **Claves de API** cada sistema ve una categoría
completa o solo algunas de sus subcategorías. En la API, `grupo` es la categoría principal.

## Diseño
`static/estilos.css` es la base de los sistemas Cloud Tech y `static/catalogo.css` lo propio de este. Al cambiar un CSS o JS, sube su `?v=` en la plantilla.

**Menú del clic derecho** (`static/menu.js`, el mismo de Proyect Cloud): sale en productos, categorías, fotos por revisar y alojamiento. Con Mayús + clic derecho sale el del navegador.

**Subir fotos** (`static/fotos.js`): el navegador reduce la foto antes de mandarla (acepta también AVIF), van de tres en tres y cada una
muestra su porcentaje. Lo usan *Subir fotos*, el menú del clic derecho y el formulario del producto.

## Cloudflare R2
1. Crea el bucket y actívale el acceso público (dominio propio, o r2.dev para probar).
2. Crea un token de API de R2 con permiso de **lectura y escritura de objetos**, solo para ese bucket.
3. Llena las cinco variables `R2_...` del `.env`.
4. Comprueba que todo funciona: `python manage.py probar_r2`

Configura R2 antes de subir los productos de verdad: las fotos que estén en `media/` no se pasan solas.

## API
Cada sistema manda su clave en el header `X-API-Key`. La clave se crea en el panel (**Claves de API**) y se ve una sola vez.
Guárdala en el `.env` del otro sistema y haz la consulta desde su servidor, nunca desde el navegador.

| Consulta | Devuelve |
|---|---|
| `GET /api/categorias/` | Categorías permitidas |
| `GET /api/productos/?categoria=bebidas` | Productos de todo el grupo |
| `GET /api/productos/?categoria=cervezas` | Productos de la categoría |
| `GET /api/productos/?buscar=corona` | Búsqueda por nombre |
| `GET /api/productos/<codigo>/` | Un producto |

Las listas traen 50 productos por página (`?page=2`, `?por_pagina=200` como máximo). `next` es la página siguiente.
Si un sistema pasa el límite (`API_LIMITE`), recibe el error 429.

```python
import requests
r = requests.get('https://TU-DOMINIO/api/productos/', params={'buscar': 'corona'},
                 headers={'X-API-Key': CLAVE}, timeout=10)
r.json()['results']
```

### Fotos por revisar

Cuando un negocio sube una foto propia, su sistema la manda con `POST /api/sugerencias/` y la misma clave:
`{"nombre": "...", "negocio": "...", "categoria": "slug", "foto": "imagen en base64"}`.
Aparece en **Por revisar** del panel. No entra al catálogo hasta que la agregas. Si el producto ya existe, no avisa.

## Alojamiento

Archivos de cada proyecto (imágenes y documentos), en carpetas, guardados en R2 dentro de `alojamiento/`.
En el panel: **Alojamiento** → crea un proyecto → crea carpetas y sube archivos. Se ve el peso de cada archivo,
de cada carpeta (con sus subcarpetas) y de cada proyecto, y cuánto queda de los 10 GB gratis de R2.

- **Imágenes** (JPG, PNG, WebP, GIF, BMP, TIFF, hasta 20 MB): se pasan a WebP y se reducen a 1920 px de ancho.
  Por la API se puede pedir otra calidad con el campo `calidad`: `normal` (la de siempre), `alta` (hasta 2560 px,
  calidad 92) u `original` (mismo tamaño, WebP sin pérdida: pesa más, ideal para capturas con texto).
- **Documentos** (PDF, Word, Excel, PowerPoint, ODT, ODS, TXT, CSV, hasta 20 MB): se revisa que sean de verdad lo que dicen y se guardan tal cual.
- Videos todavía no.
- Si subes un archivo con el mismo nombre en la misma carpeta, se reemplaza.
- Al borrar un archivo, una carpeta o un proyecto, sus archivos también se borran de R2.
- Por ahora los enlaces son públicos: quien tenga el enlace puede abrir el archivo.

### API del alojamiento

Tiene **sus propias claves**, aparte de las del catálogo: se crean en **Alojamiento → Claves de API** y empiezan con `aloj_`.
Una clave del alojamiento no sirve para buscar productos, y una del catálogo no sirve aquí.
Cada clave solo ve los proyectos que tenga marcados. Se manda igual, en el header `X-API-Key`.

| Consulta | Hace |
|---|---|
| `GET /api/alojamiento/proyectos/` | Proyectos con su peso y el de cada carpeta |
| `GET /api/alojamiento/archivos/?proyecto=bar-cloud` | Todos los archivos del proyecto (50 por página) |
| `GET /api/alojamiento/archivos/?proyecto=bar-cloud&carpeta=Fotos/Local` | Solo los que están en esa carpeta |
| `POST /api/alojamiento/archivos/` | Sube un archivo (multipart: `proyecto`, `carpeta`, `archivo` y opcional `calidad`: normal, alta u original). Las carpetas que falten se crean solas |
| `GET /api/alojamiento/archivos/<id>/` | Un archivo |
| `DELETE /api/alojamiento/archivos/<id>/` | Lo borra, también de R2 |

```python
with open('contrato.pdf', 'rb') as f:
    r = requests.post('https://TU-DOMINIO/api/alojamiento/archivos/', headers={'X-API-Key': CLAVE}, timeout=60,
                      data={'proyecto': 'bar-cloud', 'carpeta': 'Contratos/2026'}, files={'archivo': f})
r.json()['url']   # 201 si es nuevo, 200 si reemplazó uno
```

## cPanel (BanaHosting)
1. Python App con Python 3.13, y una base MySQL con su usuario (MySQL 8.0.11+ o MariaDB 10.5+).
2. Trae el código a la carpeta de la aplicación.
3. `passenger_wsgi.py` (no está en git, se edita en el servidor):
   ```python
   import os, sys
   sys.path.insert(0, os.path.dirname(__file__))
   from config.wsgi import application
   ```
4. Crea el `.env` con `DEBUG=False`, `ALLOWED_HOSTS`, los datos de MySQL (aquí `DB_HOST=localhost`) y los de R2.
5. Con el entorno activado:
   ```
   pip install -r requirements.txt
   python manage.py migrate
   python manage.py createcachetable
   python manage.py collectstatic --noinput
   python manage.py createsuperuser
   python manage.py probar_r2
   ```
   Si `mysqlclient` no se puede instalar, quita su línea de `requirements.txt` en el servidor: se usa PyMySQL.
6. Activa "Force HTTPS Redirect" en Dominios y reinicia la aplicación.

Para actualizar: traer el código, `pip install`, `migrate`, `collectstatic` y reiniciar.
