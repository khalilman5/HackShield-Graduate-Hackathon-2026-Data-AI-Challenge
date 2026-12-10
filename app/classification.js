function classifyClaim({ description, images, audio, documents }) {
  return [
    { type: "Claim form", agent: "Form agent", hasInput: true },
    { type: "Written description", agent: "Text agent", hasInput: Boolean(description.trim()) },
    { type: "Damage images", agent: "Image agent", hasInput: images.length > 0 },
    { type: "Audio statement", agent: "Audio agent", hasInput: audio.length > 0 },
    { type: "PDF documents", agent: "PDF agent", hasInput: documents.length > 0 },
  ];
}
