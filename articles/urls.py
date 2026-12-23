from django.urls import path

from . import views

app_name = "articles"

urlpatterns = [
    path("", views.article_list, name="list"),
    path("write/", views.article_write, name="write"),
    path("mine/", views.my_articles, name="mine"),
    path("saved/", views.saved_list, name="saved"),
    path("saved/post/<int:pk>/", views.post_save, name="save_post"),
    path("upload-image/", views.upload_image, name="upload_image"),
    path("<int:pk>/edit/", views.article_write, name="edit"),
    path("<int:pk>/delete/", views.article_delete, name="delete"),
    path("<int:pk>/like/", views.article_like, name="like"),
    path("<int:pk>/dislike/", views.article_dislike, name="dislike"),
    path("<int:pk>/save/", views.article_save, name="save"),
    path("<int:pk>/donate/", views.article_donate, name="donate"),
    path("<int:pk>/share/", views.article_share, name="share"),
    path("<int:pk>/comment/", views.comment_add, name="comment"),
    path("comments/<int:pk>/delete/", views.comment_delete, name="comment_delete"),
    path("comments/<int:pk>/like/", views.comment_like, name="comment_like"),
    path("comments/<int:pk>/reply/", views.reply_add, name="reply_add"),
    path("replies/<int:pk>/delete/", views.reply_delete, name="reply_delete"),
    path("<slug:slug>/", views.article_detail, name="detail"),
]
