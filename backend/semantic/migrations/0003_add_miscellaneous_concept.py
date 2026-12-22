from django.db import migrations


def add_miscellaneous(apps, schema_editor):
    SemanticConcept = apps.get_model("semantic", "SemanticConcept")
    SemanticConcept.objects.get_or_create(
        semantic_id="miscellaneous",
        defaults={"description": "Expenses that do not fit any other category"},
    )


class Migration(migrations.Migration):

    dependencies = [
        ("semantic", "0002_add_initial_semantic_concepts"),
    ]

    operations = [
        # Kept on reverse: expenses may already reference this row.
        migrations.RunPython(add_miscellaneous, migrations.RunPython.noop),
    ]
