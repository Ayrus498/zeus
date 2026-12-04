---
name: REST API service
description: Design and build an HTTP API service: routes, validation, errors, tests
triggers: api, rest, endpoint, fastapi, flask, express, http server, route, crud, json api, web service
tags: api, backend, service
applies_to: python, node
---
## When to Use
Building or extending an HTTP API (FastAPI, Flask, Express or similar).

## Procedure
1. Define the resources and routes first (method, path, request, response, errors) and write them down in the README.
2. Validate input; return clear status codes (400 bad input, 404 missing, 409 conflict) and JSON errors.
3. Keep handlers thin: put logic in functions that can be tested without HTTP.
4. Add tests that call the routes (TestClient / supertest) for success and error cases.
5. Start the server and call it once to prove it works; say the address.

## Pitfalls
- Never build SQL by string concatenation; no secrets in code.
- Bind to 127.0.0.1 unless the user asks otherwise.

## Verification
Every route has a passing test and the running service answers a real request.
