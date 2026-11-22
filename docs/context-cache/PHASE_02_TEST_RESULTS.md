# Phase 02 Test Results

Date: 2026-11-21

## Baseline

Command:

```powershell
docker run --rm --entrypoint sh -v "${PWD}:/workspace" -w /workspace litellm-router-privacy:v1.103.2 -c "python -m pip install --quiet pytest -r context-cache-gateway/requirements.txt && python -m pytest tests/context_cache_gateway"
```

Result before Phase 02 changes:

```text
38 passed, 1 warning in 5.14s
```

## Final

Command:

```powershell
docker run --rm --entrypoint sh -v "${PWD}:/workspace" -w /workspace litellm-router-privacy:v1.103.2 -c "python -m pip install --quiet pytest -r context-cache-gateway/requirements.txt && python -m pytest tests/context_cache_gateway"
```

Result after Phase 02 changes:

```text
46 passed, 1 warning in 4.87s
```

The warning is from the container's installed AnyIO/Pytest plugin compatibility layer:

```text
PytestRemovedIn10Warning: _pytest.python.CallSpec2 has been renamed to CallSpec.
```

## Gateway Call Counts

- Eligible identical request: first request missed and called upstream once; second request hit cache with upstream call count remaining `1`.
- Cache hit proof: three identical requests produced upstream call count `1`, so LiteLLM and its downstream classifier/router/provider path were not invoked after the first miss.
- Auth-before-lookup proof: invalid key returned `401`, cache `get_calls` stayed `0`, and upstream call count stayed `0`.
- Scope separation proof: user, team, project, and organization identities with the same scope value each missed independently; upstream call count was `4`.
- Privacy-token bypass proof: two PII-bearing requests both bypassed cache; cache `get_calls` and `set_calls` stayed `0`, upstream call count was `2`, and response restoration still returned the original email.
- Unsupported request proof: tool, multimodal, and unknown output-affecting requests bypassed cache; six requests produced upstream call count `6` and cache call counts stayed `0`.
- Cache outage/corrupt-entry proof: both cases fell back to LiteLLM; upstream call count was `2`.
