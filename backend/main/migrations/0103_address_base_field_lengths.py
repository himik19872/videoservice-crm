from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('main', '0102_address_base'),
    ]

    operations = [
        migrations.AlterField(
            model_name='addressbaserow',
            name='contact_phone',
            field=models.CharField(blank=True, max_length=200, verbose_name='Телефон старшего'),
        ),
        migrations.AlterField(
            model_name='addressbaserow',
            name='equipment_raw',
            field=models.TextField(blank=True, verbose_name='Оборудование (сырое)'),
        ),
        migrations.AlterField(
            model_name='buildingentrance',
            name='contact_phone',
            field=models.CharField(blank=True, max_length=200, verbose_name='Телефон контакта'),
        ),
    ]
