from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('main', '0094_order_problem_fields'),
    ]

    operations = [
        migrations.AddField(
            model_name='userprofile',
            name='photo',
            field=models.ImageField(blank=True, null=True, upload_to='users/'),
        ),
    ]
