const toggle = document.querySelector(".menu-toggle");
const nav = document.getElementById("site-nav");

toggle.addEventListener("click", () => {
  const isOpen = toggle.getAttribute("aria-expanded") === "true";
  toggle.setAttribute("aria-expanded", String(!isOpen));
  nav.classList.toggle("is-open", !isOpen);
});

const contactForm = document.querySelector(".contact-form");

if (contactForm) {
  const notice = document.createElement("div");
  notice.id = "contact-validation";
  notice.className = "contact-validation";
  notice.setAttribute("role", "alert");
  let invalidField = null;
  let previousInvalid = null;

  function clearContactValidation() {
    if (!invalidField) return;
    const descriptions = (invalidField.getAttribute("aria-describedby") || "")
      .split(/\s+/).filter((id) => id && id !== notice.id);
    if (descriptions.length) {
      invalidField.setAttribute("aria-describedby", descriptions.join(" "));
    } else {
      invalidField.removeAttribute("aria-describedby");
    }
    if (previousInvalid === null) {
      invalidField.removeAttribute("aria-invalid");
    } else {
      invalidField.setAttribute("aria-invalid", previousInvalid);
    }
    notice.remove();
    invalidField = null;
  }

  contactForm.addEventListener("invalid", (event) => {
    event.preventDefault();
    const field = event.target;
    if (field !== contactForm.querySelector(":invalid")) return;
    clearContactValidation();
    invalidField = field;
    previousInvalid = field.getAttribute("aria-invalid");
    notice.textContent = field.validationMessage;
    field.insertAdjacentElement("afterend", notice);
    field.setAttribute("aria-describedby", [field.getAttribute("aria-describedby"), notice.id].filter(Boolean).join(" "));
    field.setAttribute("aria-invalid", "true");
    field.focus();
  }, true);

  contactForm.addEventListener("input", (event) => {
    if (event.target === invalidField) clearContactValidation();
  });
}

const researchBanners = document.querySelectorAll(".banner-research");

if (researchBanners.length) {
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  let animationFrame = null;

  function updateParallax() {
    animationFrame = null;
    const viewportHeight = window.innerHeight;
    const offsets = Array.from(researchBanners, (banner) => {
      const bounds = banner.getBoundingClientRect();
      const progress = (viewportHeight / 2 - bounds.top - bounds.height / 2)
        / ((viewportHeight + bounds.height) / 2);
      return Math.max(-1, Math.min(1, progress));
    });

    researchBanners.forEach((banner, index) => {
      banner.querySelector(".banner-image").style.setProperty("--parallax-progress", offsets[index]);
    });
  }

  function scheduleParallax() {
    if (!reducedMotion.matches && animationFrame === null) {
      animationFrame = window.requestAnimationFrame(updateParallax);
    }
  }

  function updateMotionPreference() {
    if (reducedMotion.matches) {
      if (animationFrame !== null) {
        window.cancelAnimationFrame(animationFrame);
        animationFrame = null;
      }
      researchBanners.forEach((banner) => {
        banner.classList.remove("parallax-active");
        banner.querySelector(".banner-image").style.removeProperty("--parallax-progress");
      });
    } else {
      researchBanners.forEach((banner) => banner.classList.add("parallax-active"));
      scheduleParallax();
    }
  }

  window.addEventListener("scroll", scheduleParallax, { passive: true });
  window.addEventListener("resize", scheduleParallax);
  reducedMotion.addEventListener("change", updateMotionPreference);
  updateMotionPreference();
}

