"use strict";

const response = JSON.parse(document.getElementById("blog-popup-response").dataset.response);
function closeImagePopup() {
  if (response.action === "change") {
    opener.dismissChangeRelatedObjectPopup(window, response.value, response.obj, response.new_value);
  } else {
    opener.dismissAddRelatedObjectPopup(window, response.value, response.obj);
  }
}

const continueButton = document.getElementById("blog-popup-continue");
if (continueButton) {
  continueButton.addEventListener("click", closeImagePopup);
} else {
  closeImagePopup();
}
