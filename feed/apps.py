from django.apps import AppConfig


class FeedConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "feed"

    def ready(self):
        from django.db.models.signals import post_save

        from .models import Post
        from .social import sync_post

        def _sync(sender, instance, created, **kw):
            if created:
                sync_post(instance)

        post_save.connect(_sync, sender=Post, dispatch_uid="feed_post_social")

        from django.db.models.signals import post_delete

        from .models import PostMedia

        def _drop_file(sender, instance, **kw):
            try:
                instance.file.delete(save=False)
            except Exception:
                pass

        post_delete.connect(_drop_file, sender=PostMedia, dispatch_uid="feed_media_cleanup")
