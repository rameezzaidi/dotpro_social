from django.contrib import admin

from .models import Boost, GapReport, InterviewSession

admin.site.register([Boost, GapReport, InterviewSession])
