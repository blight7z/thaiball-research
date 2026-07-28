# Deployment guide

The project is prepared as two free Render web services defined in `render.yaml`:

- `thaiball-public-api-blight7z`: FastAPI, static JSON data, Tactical Requirement Fit, Learned Similarity V3, and Scout Chat RAG. Direct research endpoints require a generated deployment token.
- `thaiball-public-demo`: Next.js 16. Browser requests use a same-origin proxy, which adds the deployment token server-side.

The final demonstration does not require an HTTP Basic Authentication password
(`REQUIRE_DEMO_AUTH=false`). The backend still requires a generated deployment
token, which the Next.js server-side proxy supplies without exposing it to the
browser.

## Before the first deployment

1. Put this repository on GitHub, GitLab, or Bitbucket. Confirm that the Learned Similarity V3 artifact in `api/models` is included; production readiness intentionally fails when it is absent.
2. In Render, create a new Blueprint from the repository. Render reads `render.yaml` and creates both services.
3. Optionally enter `GOOGLE_API_KEY`; without it, Scout Chat uses the deterministic evidence-grounded fallback. The deployment API token is generated and shared between the two services automatically.
4. Wait until the API `/ready` check and the web `/health` check both pass.
5. Test `/teams`, `/players`, one Tactical Alignment comparison, one similarity search, and Scout Chat from the deployed site. Confirm that `EPL Outlook` and `Experimental ML` are absent.

`GOOGLE_API_KEY` is optional. Without it, Scout Chat uses the deterministic
evidence-grounded fallback already implemented in the backend.

## Local production checks

```powershell
docker build -t thaiball-api .
docker run --rm -p 10000:10000 `
  -e APP_ENV=production `
  -e ENABLE_OUTCOME_EXPERIMENTS=false `
  thaiball-api

cd web
npm ci
npm exec tsc -- --noEmit --incremental false
npm run lint
npm run build
```

## Data and publication boundary

Deploy the current snapshot as a private or limited academic demonstration. The production container does not include collectors or training data. Before a fully public or commercial launch, obtain permission for the underlying data and logo usage or replace them with a provider whose licence explicitly allows redistribution and automated collection. Do not schedule the FotMob collectors on the production service.

`ENABLE_OUTCOME_EXPERIMENTS` must remain `false` in the final deployment. The
post-transfer outcome artifacts are archived for reproducibility and are not
part of the public product or report claim.
