from django.db import migrations


def crear(apps, schema_editor):
    Abreviatura = apps.get_model('catalogo', 'Abreviatura')
    for corta, completa in [('PN', 'PEQUEÑA'), ('GDE', 'GRANDE')]:
        Abreviatura.objects.get_or_create(corta=corta, defaults={'completa': completa})


class Migration(migrations.Migration):
    dependencies = [('catalogo', '0001_initial')]
    operations = [migrations.RunPython(crear, migrations.RunPython.noop)]
