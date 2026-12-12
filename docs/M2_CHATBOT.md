# M2: Dryad AI Forest Assistant

## What it does

The Dryad AI Forest Assistant answers natural language questions about the whole project: M1 forest health and mortality, M2 vegetation and anomalies, M3 ignition risk and weather context, M4 fire monitoring and spread, risk-aware routing, and general project information. The standalone chat page is available at `/chatbot`; requests go to `POST /api/v1/chatbot`.

## Knowledge and retrieval

The chatbot reads the existing `data/processed/chatbot/chatbot_knowledge.json` snapshot. It does not rebuild or modify that file. The loader caches the parsed JSON in process memory after its first use. The dataset has 2,061 patch records and 38 FAQ entries, alongside project summaries, model cards, routing evaluation, fire monitoring, ignition risk, vegetation thresholds, and source inventory.

Retrieval is local and straightforward. An exact patch ID such as `P_r000_c024` selects its patch record. Other questions are matched against FAQ question text, answer text, and module labels using token overlap. The best matching entries and topic relevant summary/model-card sections are sent as compact evidence to Groq; the full dataset is never sent. When there is no match, the service says the snapshot has no supporting information. Unknown patch IDs receive a specific not-found answer. Null values remain unavailable and are never treated as zero.

## Groq integration

The backend uses the Groq Python SDK with model `openai/gpt-oss-120b`. It reads `GROQ_API_KEY` from the backend process environment. The key is never returned to or requested by the browser. If the key is missing, the API returns a friendly service error. Provider failures also return a generic error without exposing provider exception details. Unit tests replace the Groq call with mocks.

The system instruction constrains responses to supplied evidence and preserves project caveats: the snapshot is not live weather or active-fire verification; M2 anomaly flags are not confirmed disease; M1 mortality scores are not absolute probabilities; and the assistant does not provide evacuation or emergency routing advice.

## Run locally

From the repository root in PowerShell, with `GROQ_API_KEY` already configured in the current terminal, start the API with:

```powershell
python -m uvicorn backend.app.main:app --reload
```

Keep the key out of source files and frontend configuration. With the backend running, open [http://127.0.0.1:8000/chatbot](http://127.0.0.1:8000/chatbot). API documentation is at `/docs`. Groq SDK dependency is listed in `requirements.txt`.

## Tests and retrieval evaluation

Run the isolated chatbot tests with:

```powershell
python -m pytest tests/test_m2_chatbot.py -q
```

Observed result during implementation: **15 passed**. The test suite mocks model output and covers dataset loading, module retrieval, patch lookups, missing values, unsupported questions, secret non-disclosure, missing-key and provider-error behavior, the response schema, and page/API routes.

Run the deterministic 21-question retrieval check with:

```powershell
python scripts/evaluate_m2_chatbot.py
```

Observed result: **17/17 expected source retrievals, 2/2 patch lookups, and 2/2 unsupported or missing-patch cases**. This evaluates retrieval and handling only; it does not measure or claim LLM answer accuracy.

## AI technique, limits, and contribution

The AI technique is **LLM-based NLP with retrieval-grounded question answering**: local token-overlap retrieval selects project evidence, then a hosted Groq LLM writes the response. There are no embeddings, vector database, N-gram model, or RAG framework.

Answers reflect the timestamped, offline repository snapshot and can become stale. The chatbot cannot confirm present weather, current fires, or live emergency conditions. Retrieval is keyword-based, so unusual phrasing can miss relevant entries. Generated language can still misstate evidence; source references and caveats should be checked against the cited project files.

**Member 2 contribution:** chatbot knowledge retrieval, Groq service integration, FastAPI endpoint and standalone chat interface, automated mocked tests, a deterministic retrieval evaluation script, and this documentation. Existing M1/M2/M3/M4 algorithms were left unchanged.
