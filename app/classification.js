function classifyClaim({ description, images, audio, documents }) {
  return [
    { inputKey: "form", type: "Claim form", agent: "Form agent", hasInput: true },
    { inputKey: "description", type: "Written description", agent: "Text agent", hasInput: Boolean(description.trim()) },
    { inputKey: "images", type: "Damage images", agent: "Image agent", hasInput: images.length > 0 },
    { inputKey: "audio", type: "Audio statement", agent: "Audio agent", hasInput: audio.length > 0 },
    { inputKey: "documents", type: "PDF documents", agent: "PDF agent", hasInput: documents.length > 0 },
  ];
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = { classifyClaim };
}
