from django.contrib import admin

from .models import Application, Company, Job, SavedJob, Service, ServiceRequest

for m in (Company, Job, Application, SavedJob, Service, ServiceRequest):
    admin.site.register(m)
