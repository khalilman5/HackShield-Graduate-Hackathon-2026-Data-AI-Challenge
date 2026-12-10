const routingForm = document.querySelector("#claim-form");
const routingPanel = document.querySelector("#claim-routing");
const routingList = document.querySelector("#routing-list");

function clearRouting() {
  routingPanel.hidden = true;
  routingList.replaceChildren();
}

routingForm.addEventListener("claim-validation", ({ detail }) => {
  clearRouting();
  if (!detail.valid) return;

  const fields = routingForm.elements;
  const routes = classifyClaim({
    description: fields.description.value,
    images: fields.images.files,
    audio: fields.audio.files,
    documents: fields.documents.files,
  });

  for (const { type, agent, hasInput } of routes) {
    const item = document.createElement("li");
    item.textContent = hasInput ? `${type} → ${agent}` : `${type} → ${agent} (no input provided)`;
    routingList.append(item);
  }
  routingPanel.hidden = false;
});

routingForm.addEventListener("input", clearRouting);
routingForm.addEventListener("change", clearRouting);
