from django.db import migrations


def forwards(apps, schema_editor):
    from proof.seed import seed
    seed(apps.get_model("proof", "Assessment"), apps.get_model("proof", "Question"))


class Migration(migrations.Migration):
    dependencies = [("proof", "0003_testsession")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
