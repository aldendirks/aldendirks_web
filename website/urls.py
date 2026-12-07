from django.urls import path
from django.views.generic import RedirectView

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("index.html", RedirectView.as_view(pattern_name="home", permanent=True)),
    path("research.html", views.page, {"name": "research"}, name="research"),
    path("outreach.html", views.page, {"name": "teaching"}, name="teaching"),
    path("consultation.html", views.page, {"name": "consultation"}, name="consultation"),
    path("downloads.html", views.page, {"name": "publications"}, name="publications"),
    path("1001-mushrooms.html", views.blog_list, name="blog"),
    path("1001-mushrooms", views.blog_list),
    path("1001-mushrooms/category/provisional-species-names",
         RedirectView.as_view(pattern_name="blog_category", permanent=True, query_string=True),
         {"category": "other"}),
    path("1001-mushrooms/category/<slug:category>", views.blog_list, name="blog_category"),
    path("1001-mushrooms/archives/<str:month>", views.blog_list, name="blog_archive"),
    path("1001-mushrooms/running-list-of-eaten-species", views.blog_species, name="blog_species"),
    path("1001-mushrooms/<slug:slug>", views.blog_post, name="blog_post"),
    path("2/post/<int:year>/<int:month>/<slug:slug>.html", views.blog_legacy_post, name="blog_legacy_post"),
]
