const claimForm = document.querySelector("#claim-form");
const incidentType = document.querySelector("#incident-type");
const otherIncidentType = document.querySelector("#other-incident-type");
const otherIncidentField = document.querySelector("#other-incident-field");
const validationStatus = document.querySelector("#validation-status");

const attachmentTypes = [
  {
    input: claimForm.elements.images,
    label: "image",
    mime: /^image\//,
    extension: /\.(avif|bmp|gif|heic|heif|ico|jpe?g|png|svg|tiff?|webp)$/i,
  },
  {
    input: claimForm.elements.audio,
    label: "audio file",
    mime: /^audio\//,
    extension: /\.(aac|aif[fc]?|flac|m4a|mp3|oga|ogg|opus|wav|weba|wma)$/i,
  },
  {
    input: claimForm.elements.documents,
    label: "PDF",
    mime: /^application\/pdf$/,
    extension: /\.pdf$/i,
    requireExtension: true,
  },
];

function updateOtherIncidentField() {
  const showField = incidentType.value === "other";
  otherIncidentField.hidden = !showField;
  otherIncidentType.disabled = !showField;
  if (!showField) {
    otherIncidentType.setCustomValidity("");
    showFieldError(otherIncidentType, "");
  }
}

function showFieldError(input, message) {
  const error = document.getElementById(input.getAttribute("aria-describedby"));
  error.textContent = message;
  error.hidden = !message;
  if (message) {
    input.setAttribute("aria-invalid", "true");
  } else {
    input.removeAttribute("aria-invalid");
  }
}

function attachmentError({ input, label, mime, extension, requireExtension }) {
  for (const file of input.files) {
    if (file.size === 0) {
      return `"${file.name}" is empty. Choose another file.`;
    }

    const hasSpecificType = file.type && file.type !== "application/octet-stream";
    if ((hasSpecificType && !mime.test(file.type)) ||
        ((!hasSpecificType || requireExtension) && !extension.test(file.name))) {
      return `"${file.name}" is invalid. Choose a valid ${label}.`;
    }
  }
  return "";
}

function validateClaim() {
  const textFields = [
    [claimForm.elements.policy_id, "Enter a policy number."],
    [claimForm.elements.description, "Describe what happened."],
    [otherIncidentType, "Specify the incident type."],
  ];

  for (const [input, message] of textFields) {
    const missing = !input.disabled && !input.value.trim();
    input.setCustomValidity(missing ? message : "");
  }
  for (const attachment of attachmentTypes) {
    attachment.input.setCustomValidity(attachmentError(attachment));
  }

  let firstInvalidField;
  for (const input of claimForm.elements) {
    if (!input.willValidate) continue;
    showFieldError(input, input.validationMessage);
    if (!input.validity.valid && !firstInvalidField) firstInvalidField = input;
  }

  validationStatus.textContent = firstInvalidField
    ? "Check the highlighted fields."
    : "Claim inputs are valid.";
  claimForm.dispatchEvent(new CustomEvent("claim-validation", {
    detail: { valid: !firstInvalidField },
  }));
  firstInvalidField?.focus();
}

function clearValidation({ target }) {
  target.setCustomValidity("");
  showFieldError(target, "");
  validationStatus.textContent = "";
}

incidentType.addEventListener("change", updateOtherIncidentField);
incidentType.addEventListener("input", updateOtherIncidentField);
window.addEventListener("pageshow", updateOtherIncidentField);
claimForm.addEventListener("input", clearValidation);
claimForm.addEventListener("change", clearValidation);
claimForm.addEventListener("submit", (event) => {
  event.preventDefault();
  validateClaim();
});
document.querySelector("#validate-claim").addEventListener("click", validateClaim);
updateOtherIncidentField();
