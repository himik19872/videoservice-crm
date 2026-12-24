from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('main', '0120_cliendebt_entrancesystem'),
    ]

    operations = [
        migrations.AddField(
            model_name='client',
            name='erc_debt_since',
            field=models.DateField(blank=True, null=True, verbose_name='Просрочка по ЕРЦ с'),
        ),
    ]
