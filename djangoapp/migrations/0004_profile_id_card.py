import djangoapp.models
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("djangoapp", "0003_profile_booking_user"),
    ]

    operations = [
        migrations.AddField(
            model_name="profile",
            name="id_card_photo",
            field=models.ImageField(
                blank=True,
                storage=djangoapp.models.private_storage,
                upload_to=djangoapp.models.id_card_path,
            ),
        ),
        migrations.AddField(
            model_name="profile",
            name="id_card_uploaded_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
