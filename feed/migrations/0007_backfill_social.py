from django.db import migrations


def backfill(apps, schema_editor):
    from core.richtext import to_text
    from feed.social import extract

    Post, PostTag = apps.get_model("feed", "Post"), apps.get_model("feed", "PostTag")
    for p in Post.objects.all().iterator():
        text = to_text(p.body)
        Post.objects.filter(pk=p.pk).update(plain=text.lower()[:6000])
        tags, _ = extract(text)
        PostTag.objects.bulk_create([PostTag(post_id=p.pk, tag=t) for t in tags], ignore_conflicts=True)


class Migration(migrations.Migration):
    dependencies = [("feed", "0006_post_plain_mention_posttag")]
    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
