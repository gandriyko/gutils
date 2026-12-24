from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('gutils', '0001_initial'),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='adminviewconfmodel',
            options={'permissions': [('edit_images', 'Can manage images')]},
        ),
    ]
