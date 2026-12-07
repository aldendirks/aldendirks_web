from django.contrib import messages
from django.core.paginator import EmptyPage, PageNotAnInteger, Paginator
from django.db.models import Count, Q
from django.http import HttpResponseBadRequest
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_safe

from .blog_forms import BlogCommentForm
from .forms import ContactForm
from .models import BlogCategory, BlogPost


@require_http_methods(["GET", "POST"])
def home(request):
    form = ContactForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Thank you for your message.")
        return redirect("/#contact")
    return render(request, "pages/home.html", {"contact_form": form, "active_page": "home"})


@require_safe
def page(request, name):
    pages = {
        "research": ("Research", "research"),
        "teaching": ("Teaching", "teaching"),
        "consultation": ("Consultation", "consultation"),
        "publications": ("Publications", "publications"),
    }
    if name not in pages:
        raise Http404
    title, active_page = pages[name]
    return render(request, f"pages/{name}.html", {"title": title, "active_page": active_page})


def blog_context():
    return {
        "active_page": "blog",
        "categories": BlogCategory.objects.filter(posts__published=True).distinct(),
        "introduction": BlogPost.objects.filter(slug="introducing-the-1001-mushrooms-project", published=True).first(),
    }


def published_posts():
    return BlogPost.objects.filter(published=True).annotate(
        comment_count=Count("comments", filter=Q(comments__approved=True)),
    ).order_by("-created_at", "-pk")


@require_safe
def blog_list(request, category=None, month=None):
    posts = published_posts()
    current_category = None
    if category and category != "all":
        current_category = get_object_or_404(BlogCategory, slug=category)
        posts = posts.filter(categories=current_category)
    if month:
        try:
            month_number, year = (int(value) for value in month.split("-"))
            if not (1 <= month_number <= 12 and 1 <= year <= 9999):
                raise ValueError
        except ValueError:
            raise Http404("Invalid archive date.")
        posts = posts.filter(created_at__year=year, created_at__month=month_number)

    size = request.GET.get("per_page", "10")
    if size not in {"10", "20", "50", "100"}:
        return HttpResponseBadRequest("Invalid posts-per-page selection.")
    order = request.GET.get("order", "newest")
    if order not in {"newest", "oldest"}:
        return HttpResponseBadRequest("Invalid post order.")
    if order == "oldest":
        posts = posts.order_by("created_at", "pk")
    posts = posts.prefetch_related("blocks__images")
    paginator = Paginator(posts, int(size))
    try:
        page = paginator.page(request.GET.get("page", 1))
    except (EmptyPage, PageNotAnInteger):
        raise Http404("Page not found.")
    return render(request, "pages/blog.html", {
        **blog_context(), "title": "1001 Mushrooms", "page": page,
        "per_page": size, "page_sizes": (10, 20, 50, 100), "order": order,
        "current_category": current_category, "archive": month,
    })


@require_http_methods(["GET", "POST"])
def blog_post(request, slug):
    post = get_object_or_404(published_posts().prefetch_related("blocks__images"), slug=slug)
    form = BlogCommentForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        comment = form.save(commit=False)
        comment.post = post
        comment.save()
        messages.success(request, "Your comment has been submitted for approval.")
        return redirect(f"{post.get_absolute_url()}#comments")
    return render(request, "blog/post.html", {
        **blog_context(), "title": post.title, "post": post, "comment_form": form,
        "comments": post.comments.filter(approved=True),
    })


@require_safe
def blog_species(request):
    species = published_posts().filter(species_number__isnull=False).exclude(species_name="")
    return render(request, "blog/species.html", {
        **blog_context(), "title": "Species List", "numbered_species": species.order_by("species_number"),
        "alphabetical_species": species.order_by("species_name", "species_number"),
    })


@require_safe
def blog_legacy_post(request, year, month, slug):
    post = get_object_or_404(BlogPost, slug=slug, published=True, created_at__year=year, created_at__month=month)
    return redirect(post.get_absolute_url(), permanent=True)
