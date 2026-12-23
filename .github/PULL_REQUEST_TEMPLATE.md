## Summary

<!-- 1-2 sentences: what does this PR do and why? -->

## Checklist

- [ ] Business logic lives in domain segment, NOT in bot/scheduler/api
- [ ] New service/function has at least 1 unit test
- [ ] No hardcoded secrets or real API keys
- [ ] `ruff check src tests` and `PYTHONPATH=. lint-imports --no-cache` pass locally
- [ ] `pytest` passes locally (characterization included)
- [ ] `node --test src/api/static/app/tests/*.test.js` passes (if the UI changed)

## Breaking changes

<!-- Any contract changes? Backward compat impact? -->
None

## Related issues

<!-- Closes #xxx -->
