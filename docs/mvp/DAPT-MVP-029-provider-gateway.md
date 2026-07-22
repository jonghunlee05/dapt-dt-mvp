# DAPT-MVP-029 - Build Local LLM Runtime and Provider Gateway

Status: ready for review
Date: 2026-07-22
Epic: Infrastructure
Priority: P0
Estimate: 3-5 days
Depends on: DAPT-MVP-003

## Goal

Provide one controlled, provider-neutral interface for local model inference. The default DAPT
deployment uses Ollama without external API credentials, while tests use a deterministic mock
provider. External providers remain optional and are blocked unless explicitly enabled.

## Implementation

Primary artifacts:

- `app/llm/contracts.py`
- `app/llm/errors.py`
- `app/llm/factory.py`
- `app/llm/gateway.py`
- `app/llm/structured.py`
- `app/llm/providers/ollama.py`
- `app/llm/providers/mock.py`
- `tests/test_llm_gateway.py`
- `tests/test_ollama_provider.py`

The common provider protocol exposes text generation, health, capabilities, and usage metadata.
The gateway adds provider-independent structured generation using Pydantic JSON Schema. Common
local-model wrappers such as fenced JSON or explanatory text around a JSON object are repaired
deterministically before validation; invalid or out-of-schema output remains an explicit error.

Ollama uses `/api/chat` with streaming disabled and sends JSON Schema through the `format` field.
It reports prompt, output, and total token counts when Ollama supplies them. Runtime readiness,
model installation, and model loading remain distinct states. The mock provider records requests
and supplies queued responses or failures for deterministic tests.

Gateway calls use configured timeouts, bounded retries, bounded exponential backoff, and a circuit
breaker with a recovery window. Each successful result records call ID, provider, model, runtime,
retry count, fallback decision, and token usage. Logs record retries, failures, and every fallback
decision without recording prompts or paper text.

External primary providers are blocked while `LLM_EXTERNAL_FALLBACK_ENABLED=false`. An external
fallback is never called when disabled. If an explicitly enabled fallback succeeds, its metadata
records that fallback was used and why. No hosted adapter or external credential is required by the
default build.

MVP-006 now depends on the gateway through `GatewaySectionClassifier`; it no longer imports or
constructs a provider SDK. Rule classification remains available when no local model is selected,
and unresolved headings remain visible as `ambiguous`.

## Configuration

```text
LLM_PROVIDER=ollama
LLM_MODEL=<benchmark-approved-model>
OLLAMA_BASE_URL=http://ollama:11434
LLM_EXTERNAL_FALLBACK_ENABLED=false
LLM_TIMEOUT_SECONDS=180
LLM_HEALTH_TIMEOUT_SECONDS=2
LLM_MAX_RETRIES=2
LLM_RETRY_BACKOFF_SECONDS=0.5
LLM_CIRCUIT_BREAKER_FAILURE_THRESHOLD=3
LLM_CIRCUIT_BREAKER_RECOVERY_SECONDS=30
LLM_TEMPERATURE=0
```

The application factory supports `ollama` and `mock`. Additional hosted adapters can be isolated
behind the same provider protocol later without changing extraction services.

## Health Contract

`GET /health/llm` reports:

- configured provider and external-fallback policy;
- runtime status, latency, and version;
- model name, availability, and loaded state; and
- text, structured-output, JSON Schema, and usage-metadata capabilities.

## Acceptance Criteria

- [x] DAPT operates with Ollama and no external API key.
- [x] Provider and model are selected through environment configuration.
- [x] Ollama and mock providers implement one provider-neutral contract.
- [x] Section classification does not import a provider-specific SDK.
- [x] Calls record provider, model, runtime, retries, fallback, and usage metadata.
- [x] Timeout and transient failures use bounded retries.
- [x] Repeated failures open a circuit that recovers after a configured cooldown.
- [x] Structured output uses centralized JSON repair and Pydantic validation.
- [x] External calls and fallbacks are blocked when disabled.
- [x] Health checks distinguish runtime, model, and capability readiness.

## Validation

Focused tests cover Ollama request and response contracts, usage metadata, runtime/model health,
retryable and non-retryable errors, bounded retries, circuit opening and recovery, fallback policy,
capability rejection, structured-output repair, invalid structured output, and the migrated section
classifier. The fresh API image contains no hosted-provider SDK. The complete suite passes 135
tests; Ruff, both Compose profiles, the 20-paper benchmark validator, image build, and live Ollama
health checks pass. Live readiness reports Ollama 0.32.1 with external fallback disabled; model
status remains explicitly `not_configured` until DAPT-MVP-026 approves a default model.
