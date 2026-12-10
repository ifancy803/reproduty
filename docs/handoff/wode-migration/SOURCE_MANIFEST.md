# Source and Version Manifest

- Repository: `https://github.com/ifancy803/reproduty`
- Branch to deploy: `main`
- Verified application code SHA: `ae5edd4f998b512d8ac8d3d62d54580079383b94`
- Migration documentation base commit: `6df26dd`
- Current application code modifications after baseline: none
- Uncommitted application code at handoff creation: none

## Included deployment material

- `docs/deployment/WODE_FAST_DEPLOY.md`
- `docs/handoff/wode-migration/`
- `.env.production.example`
- `.env.worker.example`
- `deploy/ecs/bootstrap.sh`
- `deploy/ecs/caddy.service`
- `deploy/ecs/reproduty.service`
- `deploy/ecs/reproduty-feishu.service`
- `deploy/ecs/reproduty-lark-auth-refresh.service`
- `deploy/ecs/reproduty-lark-auth-refresh.timer`
- `deploy/ecs/verify.sh`
- `deploy/worker/README.md`

## Secret policy

This handoff package intentionally contains no `.env`, `.env.production`,
`.env.worker`, App Secret, DeepSeek key, Worker token, session secret, or user token.
