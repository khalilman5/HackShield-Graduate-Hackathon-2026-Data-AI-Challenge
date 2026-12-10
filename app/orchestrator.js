// Agents can throw an error with code "invalid_input" or "low_quality".
// Unexpected errors become "extraction_failed".
async function orchestrateClaim(claim, agents = {}) {
  const outcomes = [];
  const evidenceInputs = [];

  for (const route of classifyClaim(claim)) {
    const { inputKey, hasInput } = route;
    const processInput = agents[inputKey];

    if (!hasInput) {
      outcomes.push({ ...route, status: "no_input" });
      continue;
    }
    if (typeof processInput !== "function") {
      outcomes.push({ ...route, status: "agent_not_configured" });
      continue;
    }

    try {
      const result = await processInput(claim[inputKey]);
      outcomes.push({ ...route, status: "processed" });
      evidenceInputs.push({ inputKey, result });
    } catch (error) {
      const code = error?.code;
      const status = code === "invalid_input" || code === "low_quality"
        ? code
        : "extraction_failed";
      const message = error instanceof Error ? error.message : String(error);
      const failure = { ...route, status, message };
      outcomes.push(failure);
      return { outcomes, failure, evidenceInputs: null };
    }
  }

  const allAgentsConfigured = !outcomes.some(({ status }) => status === "agent_not_configured");
  return { outcomes, failure: null, evidenceInputs: allAgentsConfigured ? evidenceInputs : null };
}
