# Text agent

Uses Groq to extract explicit claim facts as JSON. Each fact has a field name,
verbatim value and supporting source quote. Missing information is listed
separately; unknown values are omitted. Coverage and fraud are not decided here.

Configure `GROQ_API_KEY` in the root `.env`. Optional `TEXT_MODEL` overrides
`GROQ_MODEL`. Dependencies come from the root `requirements.txt`.

From the repository root:

```powershell
python "agent/Text agent/text_agent.py" --text "My windshield broke on 10 December 2026." --output "agent/Text agent/text_output.json"
python "agent/Text agent/text_agent.py" --input statement.txt --output statement.json
```

The app's text attachment reader calls this agent when a key is configured and
adds its validated JSON to ES evidence attributes, in memory. Existing repair
parsers retain the typed amounts and dates needed by the decision pipeline.
Provider or validation failures are visible in the issue log and use the rule
reader. Without a key, the existing deterministic reader remains available.

Form processing lives in `app/orchestrator.py`: `form_to_json(form_input, output)`
validates and optionally saves a form JSON file without Groq. `form_to_evidence`
copies declared form fields into ES; its confidence reflects faithful copying,
not independent verification of the declaration.
