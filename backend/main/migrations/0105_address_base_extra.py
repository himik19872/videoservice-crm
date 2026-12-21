from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('main', '0104_address_base_codes'),
    ]

    operations = [
        migrations.AddField(
            model_name='addressbaserow',
            name='extra_data',
            field=models.TextField(blank=True, verbose_name='Прочие колонки (сырые)'),
        ),
    ]
