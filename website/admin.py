from django.contrib import admin
from django.contrib import messages
from django.core.files.base import File
from django.core.exceptions import ValidationError
from django.db import transaction
from django.forms.models import BaseInlineFormSet
from django.urls import reverse
from django.utils import timezone

from .blog_forms import BlogBlockForm, BlogImageForm, BlogPostForm
from .blog_html import validate_markers
from .models import BlogBlock, BlogCategory, BlogComment, BlogImage, BlogPost, ContactMessage


@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ("first_name", "last_name", "email", "received_at")
    readonly_fields = ("first_name", "last_name", "email", "comment", "received_at")
    search_fields = ("first_name", "last_name", "email", "comment")

    def has_add_permission(self, request):
        return False


@admin.register(BlogCategory)
class BlogCategoryAdmin(admin.ModelAdmin):
    prepopulated_fields = {"slug": ("name",)}


@admin.register(BlogImage)
class BlogImageAdmin(admin.ModelAdmin):
    form = BlogImageForm
    list_display = ("__str__", "alt_text")
    search_fields = ("image", "alt_text")

    def save_model(self, request, obj, form, change):
        upload = request.FILES.get("image")
        storage = obj.image.storage
        upload_name = storage.get_valid_name(upload.name) if upload else None
        duplicate = upload_name and storage.exists(f"blog/{upload_name}")
        super().save_model(request, obj, form, change)
        if duplicate:
            self.message_user(request, f"An image with that filename already exists; saved as {obj}.", messages.WARNING)

        rename = form.cleaned_data["rename_to"]
        if rename and rename != obj.image.name.rsplit("/", 1)[-1]:
            storage = obj.image.storage
            old_name = obj.image.name
            desired = f"blog/{storage.get_valid_name(rename)}"
            with storage.open(old_name, "rb") as source:
                new_name = storage.save(desired, File(source))
            obj.image.name = new_name
            obj.save(update_fields=["image"])
            transaction.on_commit(lambda: storage.delete(old_name))
            if new_name != desired:
                self.message_user(request, f"That filename already exists; renamed to {obj}.", messages.WARNING)


class BlogImageSectionFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        sections = {
            form.cleaned_data["section"] for form in self.forms
            if form.cleaned_data and not form.cleaned_data.get("DELETE")
        }
        markers = set(validate_markers(self.instance.content))
        if markers != sections:
            missing = sorted(markers - sections)
            unused = sorted(sections - markers)
            raise ValidationError(
                f"Image markers and sections must match. Missing sections: {missing}; unused sections: {unused}."
            )


class BlogBlockInline(admin.StackedInline):
    model = BlogBlock
    template = "admin/website/blogpost/image_sections.html"
    form = BlogBlockForm
    formset = BlogImageSectionFormSet
    extra = 0
    verbose_name = "Image section"
    verbose_name_plural = "Image sections"
    filter_horizontal = ("images",)
    fields = ("section", "gallery_style", "images", "image_order", "caption")

    def get_queryset(self, request):
        return super().get_queryset(request).exclude(layout=BlogBlock.Layout.TEXT)

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        field = super().formfield_for_manytomany(db_field, request, **kwargs)
        if db_field.name == "images" and self.admin_site.get_model_admin(BlogImage).has_change_permission(request):
            field.widget.attrs["data-image-edit-url"] = reverse("admin:website_blogimage_change", args=[0])
        return field


@admin.register(BlogPost)
class BlogPostAdmin(admin.ModelAdmin):
    form = BlogPostForm
    inlines = [BlogBlockInline]
    list_display = ("title", "published", "created_at", "updated_at")
    list_filter = ("published", "categories")
    search_fields = ("title", "species_name")
    prepopulated_fields = {"slug": ("title",)}
    filter_horizontal = ("categories",)
    fieldsets = (
        (None, {"fields": ("title", "formatted_title", "slug", "published", "categories", "content")}),
        ("Dates", {"fields": ("created_at", "updated_at")}),
        ("Species list", {"fields": ("species_number", "species_name", "common_name", "edibility")}),
    )

    def save_related(self, request, form, formsets, change):
        if change and (form.has_changed() or any(formset.has_changed() for formset in formsets)):
            form.instance.updated_at = timezone.now()
            form.instance.save(update_fields=["updated_at"])
        super().save_related(request, form, formsets, change)


@admin.register(BlogComment)
class BlogCommentAdmin(admin.ModelAdmin):
    list_display = ("name", "post", "created_at", "approved")
    list_filter = ("approved",)
    search_fields = ("name", "body", "post__title")
    actions = ("approve_comments",)

    @admin.action(description="Approve selected comments")
    def approve_comments(self, request, queryset):
        queryset.update(approved=True)
