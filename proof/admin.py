from django.contrib import admin

from .models import Assessment, Attempt, Certification, Challenge, Endorsement, Project, Question, Submission


class QuestionInline(admin.TabularInline):
    model = Question
    extra = 1


@admin.register(Assessment)
class AssessmentAdmin(admin.ModelAdmin):
    inlines = [QuestionInline]
    list_display = ("title", "skill_name", "pass_mark", "is_active")


for m in (Project, Certification, Endorsement, Attempt, Challenge, Submission):
    admin.site.register(m)
