const imageDialog = document.querySelector(".blog-image-dialog");
const dialogImage = imageDialog.querySelector("img");
const dialogCaption = imageDialog.querySelector(".blog-image-dialog-caption");
const dialogCount = imageDialog.querySelector(".blog-image-dialog-count");
const previousImage = imageDialog.querySelector(".blog-image-dialog-previous");
const nextImage = imageDialog.querySelector(".blog-image-dialog-next");
let galleryImages = [];
let currentImage = 0;

function showGalleryImage(index) {
  currentImage = (index + galleryImages.length) % galleryImages.length;
  const link = galleryImages[currentImage];
  const image = link.querySelector("img");
  const caption = link.parentElement.querySelector("figcaption.blog-image-caption");
  dialogImage.src = link.href;
  dialogImage.alt = image.alt;
  dialogCaption.replaceChildren(...(caption ? Array.from(caption.childNodes, (node) => node.cloneNode(true)) : []));
  dialogCount.textContent = `${currentImage + 1} / ${galleryImages.length}`;
  previousImage.hidden = galleryImages.length < 2;
  nextImage.hidden = galleryImages.length < 2;
}

document.querySelectorAll(".blog-images").forEach((gallery) => {
  gallery.addEventListener("click", (event) => {
    const link = event.target.closest(".blog-image-view");
    if (!link || typeof imageDialog.showModal !== "function" || event.button !== 0
      || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    galleryImages = Array.from(gallery.querySelectorAll(".blog-image-view"));
    showGalleryImage(galleryImages.indexOf(link));
    imageDialog.showModal();
  });
});

previousImage.addEventListener("click", () => showGalleryImage(currentImage - 1));
nextImage.addEventListener("click", () => showGalleryImage(currentImage + 1));
imageDialog.querySelector(".blog-image-dialog-close").addEventListener("click", () => imageDialog.close());
imageDialog.addEventListener("click", (event) => {
  if (event.target === imageDialog) imageDialog.close();
});
imageDialog.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    event.preventDefault();
    imageDialog.close();
  } else if (event.key === "ArrowLeft") {
    event.preventDefault();
    showGalleryImage(currentImage - 1);
  } else if (event.key === "ArrowRight") {
    event.preventDefault();
    showGalleryImage(currentImage + 1);
  }
});
