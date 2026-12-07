from django.db import models
from django.urls import reverse
from django.utils import timezone


class ContactMessage(models.Model):
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    email = models.EmailField()
    comment = models.TextField(max_length=10000)
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-received_at"]

    def __str__(self):
        return f"{self.first_name} {self.last_name} ({self.received_at:%Y-%m-%d})"


class BlogCategory(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(unique=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "blog categories"

    def __str__(self):
        return self.name


class BlogPost(models.Model):
    title = models.CharField(max_length=300, help_text="Plain title for the browser and admin.")
    formatted_title = models.CharField(max_length=600, blank=True, help_text="Optional formatted title.")
    slug = models.SlugField(max_length=250, unique=True, help_text="Keep unchanged to preserve the post URL.")
    content = models.TextField(blank=True, help_text="Insert image sections and a read-more break from the editor toolbar.")
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)
    published = models.BooleanField(default=False)
    categories = models.ManyToManyField(BlogCategory, blank=True, related_name="posts")
    species_number = models.PositiveIntegerField(null=True, blank=True, unique=True)
    species_name = models.CharField(max_length=200, blank=True)
    common_name = models.CharField(max_length=200, blank=True)
    edibility = models.CharField(max_length=100, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("blog_post", kwargs={"slug": self.slug})


class BlogImage(models.Model):
    image = models.ImageField(upload_to="blog/")
    alt_text = models.CharField(max_length=300, blank=True)
    caption = models.CharField(max_length=1000, blank=True)
    caption_is_html = models.BooleanField(default=False, editable=False)
    link = models.URLField(max_length=2000, blank=True, help_text="Optional destination when the image is clicked.")
    source_url = models.URLField(max_length=2000, blank=True, editable=False)

    class Meta:
        ordering = ["pk"]

    def __str__(self):
        return self.image.name.rsplit("/", 1)[-1]


class BlogBlock(models.Model):
    class Layout(models.TextChoices):
        TEXT = "text", "Text"
        SINGLE = "single", "Single image"
        GALLERY = "gallery", "Thumbnail gallery"
        FEATURED = "featured", "Three-image feature"
        TWO = "two", "Two panels"
        THREE = "three", "Three panels"
        FOUR = "four", "Four panels (two rows)"

    post = models.ForeignKey(BlogPost, on_delete=models.CASCADE, related_name="blocks")
    order = models.PositiveIntegerField(default=0)
    section = models.PositiveIntegerField(null=True, blank=True)
    layout = models.CharField(max_length=10, choices=Layout.choices, default=Layout.TEXT)
    body = models.TextField(blank=True)
    caption = models.CharField(max_length=1000, blank=True)
    caption_is_html = models.BooleanField(default=False, editable=False)
    images = models.ManyToManyField(BlogImage, blank=True, related_name="blocks")
    image_order = models.CharField(max_length=4000, blank=True)
    in_preview = models.BooleanField(default=False, help_text="Include this block in the listing preview.")

    class Meta:
        ordering = ["order", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["post", "section"], name="unique_blog_section"),
        ]

    def ordered_images(self):
        order = {int(pk): index for index, pk in enumerate(self.image_order.split(",")) if pk.isdigit()}
        return sorted(self.images.all(), key=lambda image: (order.get(image.pk, len(order)), image.pk))


class BlogComment(models.Model):
    post = models.ForeignKey(BlogPost, on_delete=models.CASCADE, related_name="comments")
    name = models.CharField(max_length=100)
    body = models.TextField(max_length=5000)
    created_at = models.DateTimeField(default=timezone.now)
    approved = models.BooleanField(default=False)

    class Meta:
        ordering = ["created_at", "pk"]

    def __str__(self):
        return f"{self.name} on {self.post.title}"
