---
name: Deployment
description: Prepare a project to be deployed: Dockerfile, compose file, configuration, health check, how to run and roll back
triggers: deploy, deployment, docker, dockerfile, compose, container, release, production, ship it, hosting
tags: deploy, release, ops
---
## When to Use
The project is finished and has to be deployed, packaged or run somewhere other than the developer's shell.

## Procedure
1. Read the project first: how it starts (package.json scripts, main file), its port, what it needs (database, environment variables, files).
2. Write a `Dockerfile` for it: a small official base image, copy the dependency files first and install, then copy the code, run as a non-root user, `EXPOSE` the port, one `CMD` that starts it.
3. Add a `.dockerignore` (node_modules, .git, .venv, tests, docs, local data) and, when there is more than one service or a database, a `docker-compose.yml`.
4. Configuration comes from environment variables, with an `.env.example`; never put secrets in the image or the repository.
5. Give the service a health check (an endpoint or a command) and say how to see the logs.
6. Write `docs/deployment.md`: prerequisites, build, run, configuration, health check, update and roll back. End it with one line: Deploy: `<the exact command>` (for example `docker compose up -d --build`).
7. Build the image or start the stack once if Docker is available, and report the real result.

## Pitfalls
- Do not run as root, do not bake secrets in, do not use the `latest` tag for the base image.
- A command that was not run is not documented as working.

## Verification
The deploy command starts the service and the health check answers.
