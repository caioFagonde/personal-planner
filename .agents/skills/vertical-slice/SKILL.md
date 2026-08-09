# Vertical slice delivery

Use this skill whenever implementing a feature.

1. Name one user outcome.
2. Trace it through UI/CLI, application service, domain, persistence, and API contract where relevant.
3. Implement a fake only at external boundaries.
4. Add success, invalid-input, and persistence/restart tests.
5. Run the real command manually.
6. Update docs and record remaining limitations.

Do not create a layer with no executing caller merely to complete architecture diagrams.
