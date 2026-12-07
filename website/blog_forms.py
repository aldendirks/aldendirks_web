from pathlib import PurePath

from django import forms
from django.core.exceptions import ValidationError
from django.templatetags.static import static
from django.utils.html import escape

from .blog_html import clean_body, clean_caption, clean_title
from .models import BlogBlock, BlogComment, BlogImage, BlogPost


def editor_media(include_tinymce=False):
    css = f'{static("css/blog-admin.css")}?v=4'
    script = f'{static("js/blog-admin.js")}?v=5'
    scripts = ("tinymce/tinymce.min.js", script) if include_tinymce else (script,)
    return forms.Media(css={"all": (css,)}, js=scripts)


class VisualEditor(forms.Textarea):
    def __init__(self, attrs=None):
        super().__init__({"class": "blog-visual-editor", **(attrs or {})})

    @property
    def media(self):
        return editor_media()


class PostEditor(forms.Textarea):
    @property
    def media(self):
        return editor_media(include_tinymce=True)


class CaptionEditor(VisualEditor):
    def format_value(self, value):
        return clean_caption(value or "")


class CaptionFormMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.caption_is_html:
            self.initial["caption"] = escape(self.instance.caption)

    def clean_caption(self):
        return clean_caption(self.cleaned_data["caption"])

    def save(self, commit=True):
        self.instance.caption_is_html = True
        return super().save(commit=commit)


class BlogPostForm(forms.ModelForm):
    class Meta:
        model = BlogPost
        fields = "__all__"
        widgets = {
            "formatted_title": VisualEditor(attrs={"rows": 2}),
            "content": PostEditor(attrs={"rows": 20, "class": "blog-post-editor"}),
        }

    def clean_formatted_title(self):
        return clean_title(self.cleaned_data["formatted_title"])

    def clean_content(self):
        from .blog_html import validate_markers

        content = clean_body(self.cleaned_data["content"])
        validate_markers(content)
        return content

    def clean_slug(self):
        slug = self.cleaned_data["slug"]
        if slug in {"category", "archives", "running-list-of-eaten-species"}:
            raise ValidationError("This URL is reserved for a blog page.")
        return slug

    def clean(self):
        data = super().clean()
        if bool(data.get("species_number")) != bool(data.get("species_name")):
            raise ValidationError("Provide both a species number and scientific name, or leave both blank.")
        return data


class BlogBlockForm(CaptionFormMixin, forms.ModelForm):
    gallery_style = forms.ChoiceField(
        choices=(
            (BlogBlock.Layout.GALLERY, "Standard gallery"),
            (BlogBlock.Layout.FEATURED, "Three-image feature (one large, two below)"),
        ),
        label="Gallery style",
        help_text="The three-image feature requires exactly three images; the first image is shown large.",
    )

    class Meta:
        model = BlogBlock
        fields = ("post", "section", "gallery_style", "images", "image_order", "caption")
        widgets = {"image_order": forms.HiddenInput(), "caption": CaptionEditor(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance._state.adding:
            self.instance.layout = BlogBlock.Layout.GALLERY
        self.initial["gallery_style"] = (
            BlogBlock.Layout.FEATURED if self.instance.layout == BlogBlock.Layout.FEATURED else BlogBlock.Layout.GALLERY
        )
        self.fields["section"].required = True
        self.fields["section"].help_text = "Place this section using [[image:N]], where N is this number."
        self.fields["images"].help_text = (
            "Select a chosen image and use Edit selected image to set its individual caption. "
            "Changes apply wherever that image is used."
        )
        self.fields["caption"].label = "Section caption"
        self.fields["caption"].help_text = "Optional shared caption, displayed below the gallery."

    def clean_section(self):
        section = self.cleaned_data["section"]
        if section < 1:
            raise ValidationError("Section numbers must be positive.")
        return section

    def clean(self):
        data = super().clean()
        images = data.get("images")
        if images is None:
            return data
        if not images:
            self.add_error("images", "Select at least one image for a gallery.")
        elif data.get("gallery_style") == BlogBlock.Layout.FEATURED and len(images) != 3:
            self.add_error("images", "The three-image feature requires exactly three images.")
        image_order = data.get("image_order", "")
        if image_order:
            ids = image_order.split(",")
            if not all(pk.isdigit() for pk in ids) or len(ids) != len(set(ids)) or set(ids) != {str(image.pk) for image in images}:
                self.add_error("image_order", "The image order must contain each selected image exactly once.")
        return data

    def save(self, commit=True):
        if self.cleaned_data["gallery_style"] == BlogBlock.Layout.FEATURED:
            self.instance.layout = BlogBlock.Layout.FEATURED
        elif self.instance.layout == BlogBlock.Layout.FEATURED:
            self.instance.layout = BlogBlock.Layout.GALLERY
        return super().save(commit=commit)


class BlogImageForm(CaptionFormMixin, forms.ModelForm):
    rename_to = forms.CharField(
        max_length=180, required=False, label="Rename file",
        help_text="Optional new filename, including its original extension. Name collisions are automatically resolved.",
    )

    class Meta:
        model = BlogImage
        fields = ("image", "alt_text", "caption", "rename_to")
        widgets = {"caption": CaptionEditor(attrs={"rows": 3})}

    def clean_rename_to(self):
        name = self.cleaned_data["rename_to"].strip()
        if not name:
            return name
        if name != PurePath(name).name or "/" in name or "\\" in name or name in {".", ".."}:
            raise ValidationError("Enter a filename, not a path.")
        image = self.cleaned_data.get("image")
        if image and PurePath(name).suffix.lower() != PurePath(image.name).suffix.lower():
            raise ValidationError("Keep the original file extension.")
        return name


class BlogCommentForm(forms.ModelForm):
    class Meta:
        model = BlogComment
        fields = ("name", "body")
        labels = {"name": "Name", "body": "Comment"}
        widgets = {"body": forms.Textarea(attrs={"rows": 5})}
