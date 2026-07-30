# Deployment

The application has two deployable parts:

- `frontend/`: a static React application built with Vite
- `backend/`: a FastAPI service that performs PDF analysis

## Production build

Build the frontend:

```powershell
cd frontend
npm ci
npm run build
```

The static site is written to `frontend/dist`. Serve that directory with a static host
such as Vercel, Netlify, Cloudflare Pages, Nginx, or an object-storage CDN.

Run the API from the repository root:

```powershell
pip install -r requirements.txt
uvicorn backend.main:app --host 0.0.0.0 --port 8001
```

## Environment variables

Set the backend values documented in `.env.example`, especially `OPENAI_API_KEY`.

If the frontend and API use different origins, set this before building:

```powershell
$env:VITE_API_URL = "https://api.example.com"
npm run build
```

Add the deployed frontend origin to `allow_origins` in `backend/main.py`. Do not use a
wildcard origin for a public production API.

## Production checklist

- Keep `.env` and API keys out of source control.
- Terminate TLS at the hosting platform or reverse proxy.
- Restrict accepted origins to the deployed frontend.
- Set request-size and rate limits at the proxy.
- Use one backend worker unless the in-memory document store is replaced with shared storage.
- Add persistent or shared storage before horizontally scaling the API.
- Confirm `/api/health` responds successfully after deployment.

Uploaded documents and their vector indexes currently live only in backend memory. They are
lost on restart and are not shared between multiple worker processes.
