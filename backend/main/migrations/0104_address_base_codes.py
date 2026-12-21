from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('main', '0103_address_base_field_lengths'),
    ]

    operations = [
        migrations.AddField(
            model_name='addressbaserow',
            name='code_raw',
            field=models.TextField(blank=True, verbose_name='Код(ы) — исходный текст'),
        ),
        migrations.AddField(
            model_name='addressbaserow',
            name='programming_code',
            field=models.CharField(blank=True, max_length=200, verbose_name='Коды программирования/доступа'),
        ),
    ]
