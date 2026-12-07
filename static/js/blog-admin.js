function setupBlogEditor(field) {
  if (field.dataset.editorReady || field.name.includes("__prefix__")) return;
  field.dataset.editorReady = "true";

  const wrapper = document.createElement("div");
  wrapper.className = "blog-editor";
  const toolbar = document.createElement("div");
  toolbar.className = "blog-editor-toolbar";
  toolbar.setAttribute("role", "toolbar");
  toolbar.setAttribute("aria-label", "Text formatting");

  const editor = document.createElement("div");
  editor.className = "blog-editor-content";
  editor.contentEditable = "true";
  editor.setAttribute("role", "textbox");
  editor.setAttribute("aria-multiline", "true");
  const label = document.querySelector(`label[for="${field.id}"]`);
  editor.setAttribute("aria-label", label ? label.textContent.replace(":", "").trim() : "Text");
  editor.innerHTML = field.value;

  const isTitle = field.name === "formatted_title";
  const isCaption = field.name === "caption" || field.name.endsWith("-caption");
  const commands = [
    ["Bold", "bold"],
    ["Italic", "italic"],
    ...(!isTitle && !isCaption ? [
      ["Heading", "formatBlock", "h3"],
      ["Bulleted list", "insertUnorderedList"],
      ["Numbered list", "insertOrderedList"],
      ["Quote", "formatBlock", "blockquote"],
    ] : []),
    ...(!isTitle ? [
      ["Link", "createLink"],
      ["Remove link", "unlink"],
    ] : []),
  ];
  commands.forEach(([labelText, command, argument]) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = labelText;
    button.addEventListener("mousedown", (event) => event.preventDefault());
    button.addEventListener("click", () => {
      let value = argument;
      if (command === "createLink") {
        value = window.prompt("Link URL (https://, http://, or mailto:)");
        if (!value) return;
      }
      editor.focus();
      document.execCommand(command, false, value || null);
      field.value = editor.innerHTML;
    });
    toolbar.appendChild(button);
  });

  editor.addEventListener("input", () => { field.value = editor.innerHTML; });
  wrapper.append(toolbar, editor);
  field.insertAdjacentElement("afterend", wrapper);
  field.hidden = true;
}

function setupImageEditor(field) {
  if (field.dataset.imageEditorReady || field.name.includes("__prefix__")) return;
  field.dataset.imageEditorReady = "true";
  const fieldId = field.id.replace(/_from$/, "");
  const wrapper = field.closest(".related-widget-wrapper");
  const link = document.createElement("a");
  link.id = `change_${fieldId}`;
  link.className = "related-widget-wrapper-link";
  link.href = "#";
  link.dataset.popup = "yes";
  link.textContent = "Edit selected image";
  const notice = document.createElement("span");
  notice.setAttribute("role", "status");
  link.addEventListener("click", (event) => {
    const chosen = document.getElementById(`${fieldId}_to`) || field;
    const selected = Array.from(chosen.selectedOptions);
    if (selected.length !== 1) {
      event.preventDefault();
      event.stopPropagation();
      link.href = "#";
      notice.textContent = " Select one chosen image to edit.";
      return;
    }
    notice.textContent = "";
    const url = field.dataset.imageEditUrl.replace(/\/0\/change\/$/, `/${encodeURIComponent(selected[0].value)}/change/`);
    link.href = `${url}?_to_field=id&_popup=1`;
  });
  wrapper.append(link, notice);
}

function setupImageOrder(field) {
  const fieldId = field.id.replace(/_from$/, "");
  const chosen = document.getElementById(`${fieldId}_to`);
  const section = field.closest(".inline-related");
  const input = section.querySelector('input[name$="-image_order"]');
  if (!chosen || !input || input.dataset.orderReady) return;
  input.dataset.orderReady = "true";

  function sortAvailableImages() {
    const images = window.SelectBox.cache[field.id];
    if (images.some((image, index) => index > 0
      && images[index - 1].text.toLowerCase() > image.text.toLowerCase())) {
      window.SelectBox.sort(field.id);
      window.SelectBox.redisplay(field.id);
    }
  }
  new MutationObserver(sortAvailableImages).observe(field, {childList: true, subtree: true, characterData: true});
  sortAvailableImages();

  const container = document.createElement("div");
  container.className = "blog-image-order";
  const title = document.createElement("strong");
  title.textContent = "Image display order";
  const list = document.createElement("ol");
  container.append(title, list);
  field.closest(".related-widget-wrapper").append(container);
  let order = input.value ? input.value.split(",") : [];

  function render() {
    const images = window.SelectBox.cache[chosen.id] || [];
    const ids = images.map((image) => image.value);
    order = order.filter((id) => ids.includes(id));
    ids.forEach((id) => { if (!order.includes(id)) order.push(id); });
    input.value = order.join(",");
    list.replaceChildren();
    order.forEach((id, index) => {
      const item = document.createElement("li");
      item.append(document.createTextNode(images.find((image) => image.value === id).text + " "));
      [["Up", -1], ["Down", 1]].forEach(([label, direction]) => {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = label;
        button.disabled = index + direction < 0 || index + direction >= order.length;
        button.addEventListener("click", () => {
          [order[index], order[index + direction]] = [order[index + direction], order[index]];
          render();
        });
        item.append(button);
      });
      list.append(item);
    });
  }
  new MutationObserver(render).observe(chosen, {childList: true, subtree: true, characterData: true});
  render();
}

function setupSection(section, assignNumber = false) {
  const number = section.querySelector('input[name$="-section"]');
  if (!number || number.dataset.sectionReady) return;
  number.dataset.sectionReady = "true";
  if (assignNumber && !number.value) {
    const existing = Array.from(document.querySelectorAll('input[name$="-section"]'))
      .filter((input) => !input.name.includes("__prefix__"))
      .map((input) => Number(input.value) || 0);
    number.value = Math.max(0, ...existing) + 1;
  }
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Insert this image marker";
  button.addEventListener("click", () => {
    const editor = window.tinymce.get("id_content");
    if (!editor || !number.value) return;
    editor.focus();
    editor.insertContent(`<p>[[image:${Number(number.value)}]]</p>`);
  });
  number.closest(".field-section").append(button);
}

function setupPostEditor() {
  if (!document.querySelector("textarea.blog-post-editor")) return;
  tinymce.init({
    selector: "textarea.blog-post-editor",
    height: 500,
    width: "100%",
    menubar: false,
    promotion: false,
    relative_urls: false,
    remove_script_host: true,
    plugins: "lists link media code fullscreen",
    toolbar_mode: "wrap",
    toolbar: "undo redo | blocks | bold italic | alignleft aligncenter alignright | bullist numlist blockquote | link media | imageSection readMore | code fullscreen",
    setup(editor) {
      editor.ui.registry.addButton("readMore", {
        text: "Read-more break",
        onAction: () => editor.insertContent("<p>[[more]]</p>"),
      });
      editor.ui.registry.addButton("imageSection", {
        text: "Insert image section",
        onAction() {
          const add = document.querySelector("#blocks-group .add-row button, #blocks-group .add-row a");
          if (!add) {
            editor.notificationManager.open({text: "Cannot add an image section with your permissions.", type: "error"});
            return;
          }
          add.click();
          const sections = document.querySelectorAll('#blocks-group .inline-related:not(.empty-form) input[name$="-section"]');
          const number = sections[sections.length - 1];
          if (number && number.value) editor.insertContent(`<p>[[image:${Number(number.value)}]]</p>`);
        },
      });
    },
  });
}

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("textarea.blog-visual-editor").forEach(setupBlogEditor);
  document.querySelectorAll("#blocks-group .inline-related:not(.empty-form)").forEach((section) => setupSection(section));
  setupPostEditor();
  const dismissChange = window.dismissChangeRelatedObjectPopup;
  if (dismissChange) {
    window.dismissChangeRelatedObjectPopup = (popup, id, label, newId) => {
      if (popup.location.pathname.includes("/blogimage/")) {
        Object.entries(window.SelectBox.cache).forEach(([key, items]) => {
          if (!/^id_blocks-\d+-images_(from|to)$/.test(key)) return;
          items.forEach((item) => {
            if (item.value === id) {
              item.value = newId;
              item.text = label;
            }
          });
        });
      }
      dismissChange(popup, id, label, newId);
    };
  }
});
window.addEventListener("load", () => {
  setTimeout(() => {
    document.querySelectorAll("select[data-image-edit-url]").forEach((field) => {
      setupImageEditor(field);
      setupImageOrder(field);
    });
  }, 0);
});
document.addEventListener("formset:added", (event) => {
  event.target.querySelectorAll("textarea.blog-visual-editor").forEach(setupBlogEditor);
  setupSection(event.target, true);
  requestAnimationFrame(() => {
    event.target.querySelectorAll("select[data-image-edit-url]").forEach((field) => {
      setupImageEditor(field);
      setupImageOrder(field);
    });
  });
});
