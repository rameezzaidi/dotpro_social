from django.contrib import messages
from core.richtext import sanitize, to_text
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from notifications.services import notify

from .forms import JoinForm, ProjectForm
from .models import CollabProject, JoinRequest, Member, Task, Update


def _is_member(project, user):
    return project.owner_id == user.id or project.memberships.filter(user=user).exists()


@login_required
def project_list(request):
    q = request.GET.get("q", "").strip()
    qs = CollabProject.objects.select_related("owner")
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(pitch__icontains=q) | Q(looking_for__icontains=q))
    mine = CollabProject.objects.filter(Q(owner=request.user) | Q(memberships__user=request.user)).distinct()
    return render(request, "collab/list.html", {"items": qs[:60], "mine": mine, "q": q})


@login_required
def project_form(request, pk=None):
    obj = get_object_or_404(CollabProject, pk=pk, owner=request.user) if pk else None
    form = ProjectForm(request.POST or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        p = form.save(commit=False)
        p.owner = request.user
        p.save()
        Member.objects.get_or_create(project=p, user=request.user, defaults={"role": _("Founder")})
        messages.success(request, _("Saved."))
        return redirect(p)
    return render(request, "careers/form.html", {"form": form, "title": _("Edit project") if obj else _("Start a project"), "back": "collab:list", "icon": "users"})


@login_required
def project_detail(request, pk):
    p = get_object_or_404(CollabProject.objects.select_related("owner"), pk=pk)
    member = _is_member(p, request.user)
    is_owner = p.owner_id == request.user.id
    req = p.requests.filter(user=request.user).first()
    ctx = {"p": p, "member": member, "is_owner": is_owner, "req": req}
    if member:
        tasks = list(p.tasks.select_related("assignee"))
        ctx["columns"] = [(k, label, [t for t in tasks if t.column == k]) for k, label in Task.COLUMNS]
        ctx["updates"] = p.updates.select_related("author")[:20]
        ctx["team"] = p.memberships.select_related("user")
    else:
        ctx["team"] = p.memberships.select_related("user")
    if is_owner:
        ctx["pending"] = p.requests.filter(status="pending").select_related("user")
    if not member and not req and p.is_open:
        form = JoinForm(request.POST or None)
        if request.method == "POST" and form.is_valid():
            r = form.save(commit=False)
            r.project, r.user = p, request.user
            r.save()
            notify(p.owner, request.user, "collab_request", link=p.get_absolute_url())
            messages.success(request, _("Request sent to the project owner."))
            return redirect(p)
        ctx["form"] = form
    return render(request, "collab/detail.html", ctx)


@login_required
@require_POST
def join_decision(request, pk):
    r = get_object_or_404(JoinRequest.objects.select_related("project", "user"), pk=pk, project__owner=request.user)
    if r.status == "pending":
        if request.POST.get("decision") == "accept":
            r.status = "accepted"
            Member.objects.get_or_create(project=r.project, user=r.user, defaults={"role": _("Member")})
        else:
            r.status = "declined"
        r.save(update_fields=["status"])
        notify(r.user, request.user, "collab_reply", link=r.project.get_absolute_url())
    return redirect(r.project)


@login_required
@require_POST
def leave(request, pk):
    p = get_object_or_404(CollabProject, pk=pk)
    if p.owner_id != request.user.id:
        p.memberships.filter(user=request.user).delete()
        p.requests.filter(user=request.user).delete()
    return redirect("collab:list")


@login_required
@require_POST
def task_add(request, pk):
    p = get_object_or_404(CollabProject, pk=pk)
    if not _is_member(p, request.user):
        raise Http404
    title = request.POST.get("title", "").strip()[:160]
    if title:
        Task.objects.create(project=p, title=title, assignee=request.user)
    return redirect(p)


@login_required
@require_POST
def task_move(request, pk):
    t = get_object_or_404(Task.objects.select_related("project"), pk=pk)
    if not _is_member(t.project, request.user):
        raise Http404
    action = request.POST.get("to")
    if action == "delete":
        t.delete()
    elif action in dict(Task.COLUMNS):
        t.column = action
        t.save(update_fields=["column"])
    return redirect(t.project)


@login_required
@require_POST
def update_add(request, pk):
    p = get_object_or_404(CollabProject, pk=pk)
    if not _is_member(p, request.user):
        raise Http404
    body = sanitize(request.POST.get("body", "")[:9000])
    if len(to_text(body)) > 1500:
        body = ""
    if body:
        Update.objects.create(project=p, author=request.user, body=body)
    return redirect(p)
