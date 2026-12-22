from django.contrib import admin

from .models import CollabProject, JoinRequest, Member, Task, Update

for m in (CollabProject, Member, JoinRequest, Task, Update):
    admin.site.register(m)
