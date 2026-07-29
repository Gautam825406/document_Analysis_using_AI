# Deployment Guide — PDF Document Analysis

A professional, step-by-step guide for taking this app from `localhost` to a real
production deployment: containerization, secrets, reverse proxy + HTTPS, a VPS deploy
walkthrough, CI/CD, monitoring, security hardening, and how to scale beyond a single
instance.

> **Read this first — architectural constraint.** The backend currently stores every
> uploaded document in an in-memory Python `dict` (`backend/store.py`). That means:
> - Only **one backend process/replica** can run at a time (no load-balanced multi-instance
>   deployment) — a document uploaded to one process is invisible to another.
> - Every backend restart/redeploy **wipes all active sessions** — users must re-upload.
>
> This guide's main path (Sections 1–8) deploys the app **as-is**, single-instance, which is
> fully legitimate for an internal tool, demo, or low-traffic production use — you just need
> to accept brief downtime and session loss on redeploy. [Section 9](#9-scaling-beyond-a-single-instance)
> covers the refactor required (Redis-backed session store) before running multiple replicas.

---

## Deployment Model Comparison

Pick one before starting.

| Model | Effort | Cost | Best for |
|---|---|---|---|
| **A. Single VPS + Docker Compose + Caddy** (this guide's main path) | Medium | ~$6–12/mo (DigitalOcean/Linode/Hetzner droplet) | Full control, predictable cost, small team/internal tool |
| **B. Managed PaaS** (Render / Railway / Fly.io) | Low | Usage-based, often free tier | Fastest path to production, least ops overhead |
| **C. Container orchestration** (Kubernetes / ECS Fargate) | High | Higher, scales with usage | Only justified once you've done the Redis refactor and need real horizontal scaling |

This guide walks through **Model A** in full (most instructive, and directly reusable for
Model C once you outgrow it), then gives a condensed **Model B** path for teams who want to
skip infrastructure management.

---

## 1. Pre-Deployment Checklist

Before touching a server:

- [ ] Get a **Groq API key** with production-appropriate rate limits (console.groq.com).
- [ ] Register a **domain name** (or subdomain) you'll point at the server, e.g.
      `docanalysis.yourcompany.com`.
- [ ] Decide on `MAX_UPLOAD_MB`, `CHUNK_SIZE`, `DEFAULT_TOP_K` for production traffic
      patterns (see `.env.example` for all tunables).
- [ ] Confirm `requirements.txt` is fully pinned — it already is, **including
      `httpx==0.27.2`**, which fixes the `groq`/`httpx` `proxies` incompatibility documented
      in [DOCUMENTATION.md](DOCUMENTATION.md#10-troubleshooting). Never deploy without this pin.
- [ ] Decide whether OpenAPI docs (`/docs`) should be **disabled in production** (see
      [Section 8](#8-security-hardening-checklist)).

---

## 2. Containerize the Application

Two separate images keep concerns isolated and let you scale/redeploy each independently.

### 2.1 `.dockerignore` (project root)

```
venv/
__pycache__/
*.pyc
.env
.git/
*.md
backend_log.txt
frontend_log.txt
```

### 2.2 Backend image — `backend/Dockerfile`

```dockerfile
FROM python:3.12-slim AS base

# libgomp1 is required by faiss-cpu at runtime
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ ./backend

RUN useradd --create-home appuser && chown -R appuser /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/health')" || exit 1

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
```

> `--workers 1` is **required**, not a suggestion, until you complete the
> [Redis refactor](#9-scaling-beyond-a-single-instance) — extra workers would each get their
> own isolated in-memory store, causing random 404s.

### 2.3 Frontend image — `frontend/Dockerfile`

```dockerfile
FROM python:3.12-slim AS base

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY frontend/ ./frontend

RUN useradd --create-home appuser && chown -R appuser /app
USER appuser

EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')" || exit 1

CMD ["streamlit", "run", "frontend/app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]
```

> Both images reuse the same `requirements.txt` for simplicity, so the frontend image also
> ends up with `torch`/`sentence-transformers`/`faiss` installed even though it doesn't need
> them. **Optimization for later:** split into `backend/requirements.txt` (full) and
> `frontend/requirements.txt` (`streamlit`, `requests`, `python-dotenv` only) to cut the
> frontend image from ~2GB down to ~150MB and speed up builds/deploys.

### 2.4 Build and test locally

```powershell
docker build -f backend/Dockerfile -t docanalysis-backend:latest .
docker build -f frontend/Dockerfile -t docanalysis-frontend:latest .
```

---

## 3. Orchestrate with Docker Compose

`docker-compose.yml` (project root) — runs backend, frontend, and a Caddy reverse proxy
that handles HTTPS automatically via Let's Encrypt.

```yaml
services:
  backend:
    build:
      context: .
      dockerfile: backend/Dockerfile
    restart: unless-stopped
    env_file: .env
    environment:
      - BACKEND_URL=http://backend:8000
    networks: [app]

  frontend:
    build:
      context: .
      dockerfile: frontend/Dockerfile
    restart: unless-stopped
    env_file: .env
    environment:
      - BACKEND_URL=http://backend:8000
    depends_on:
      - backend
    networks: [app]

  caddy:
    image: caddy:2-alpine
    restart: unless-stopped
    ports:
      - "80:80"
      - "443:443"
    volumes:
      - ./Caddyfile:/etc/caddy/Caddyfile
      - caddy_data:/data
      - caddy_config:/config
    depends_on:
      - frontend
      - backend
    networks: [app]

networks:
  app:

volumes:
  caddy_data:
  caddy_config:
```

`Caddyfile` (project root) — replace the domain with yours; Caddy issues and renews TLS
certificates automatically:

```
docanalysis.yourcompany.com {
    reverse_proxy /api/* backend:8000
    reverse_proxy frontend:8501
}
```

> Note on CORS: with this setup, the browser talks to Caddy on one origin
> (`https://docanalysis.yourcompany.com`) for both `/api/*` and the Streamlit app, so you
> should update `backend/main.py`'s `allow_origins` to that domain (see
> [Section 8](#8-security-hardening-checklist)) instead of `http://localhost:8501`.

Bring the stack up:

```bash
docker compose up -d --build
docker compose ps
docker compose logs -f backend
```

---

## 4. Secrets Management

**Never commit `.env` or bake secrets into an image.** On the server:

```bash
# on the server, not in git
cp .env.example .env
nano .env   # set GROQ_API_KEY and production values
chmod 600 .env
```

Docker Compose's `env_file: .env` injects these as environment variables into the
containers at runtime — the key never appears in the built image layers.

**For a more mature setup** (recommended once you have more than one server or a real ops
team), replace the plain `.env` file with:
- A cloud secret manager (AWS Secrets Manager, GCP Secret Manager, Azure Key Vault),
  injected via the platform's native integration, or
- Docker Swarm/Kubernetes secrets, mounted as files or env vars at deploy time.

Either way, rotate the Groq API key periodically and immediately if it's ever exposed
(e.g., committed by accident, logged, or shared).

---

## 5. Deploy to a VPS — Step by Step

Using DigitalOcean/Linode/Hetzner/AWS Lightsail/EC2 — any Ubuntu 22.04+ VPS works
identically.

### 5.1 Provision the server
1. Create a VM (2 vCPU / 4GB RAM minimum — `sentence-transformers`/`torch` are memory-hungry).
2. Point your domain's DNS `A` record at the server's public IP.
3. SSH in: `ssh root@your-server-ip`.

### 5.2 Install Docker
```bash
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER
newgrp docker
```

### 5.3 Harden basic access
```bash
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
```
Also: disable root SSH login and password auth in favor of SSH keys
(`/etc/ssh/sshd_config` → `PermitRootLogin no`, `PasswordAuthentication no`), then
`sudo systemctl restart sshd`.

### 5.4 Deploy the code
```bash
git clone <your-repo-url> /opt/docanalysis
cd /opt/docanalysis
cp .env.example .env
nano .env   # fill in GROQ_API_KEY and production settings
```

### 5.5 Update CORS and Caddyfile for your real domain
Edit `backend/main.py`'s `allow_origins` and `Caddyfile`'s domain line (see Sections 3 and 8).

### 5.6 Launch
```bash
docker compose up -d --build
```

### 5.7 Verify
```bash
curl https://docanalysis.yourcompany.com/api/health
```
Expect `{"status":"ok","groq_key_configured":true}`. Then open
`https://docanalysis.yourcompany.com` in a browser, upload a test PDF, and run through
Summary/Q&A/Keywords/FAQs/Entities.

---

## 6. Alternative: Managed PaaS (Model B)

If you'd rather not manage a VPS, both services can deploy directly from the same
Dockerfiles to a platform like **Render** or **Railway**:

1. Push this repo to GitHub.
2. On Render/Railway, create two services from the same repo:
   - **Backend**: Docker service using `backend/Dockerfile`, expose port `8000`, set
     `GROQ_API_KEY` and other `.env` values as platform-managed environment variables.
   - **Frontend**: Docker service using `frontend/Dockerfile`, expose port `8501`, set
     `BACKEND_URL` to the backend service's public URL (e.g.
     `https://docanalysis-backend.onrender.com`).
3. The platform provisions HTTPS, a public URL, and restarts automatically on push —
   no Caddy/Nginx/certbot setup needed.
4. Update `backend/main.py`'s `allow_origins` to the frontend's public URL.

Trade-off: less control over resource sizing/cost predictability at scale, and (as with the
VPS path) you're still limited to **one backend instance** until the Redis refactor.

---

## 7. CI/CD — GitHub Actions

Automate build-and-deploy on every push to `main`. Save as
`.github/workflows/deploy.yml`:

```yaml
name: Build and Deploy

on:
  push:
    branches: [main]

jobs:
  build-and-push:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      packages: write
    steps:
      - uses: actions/checkout@v4

      - name: Log in to GHCR
        uses: docker/login-action@v3
        with:
          registry: ghcr.io
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}

      - name: Build and push backend
        uses: docker/build-push-action@v5
        with:
          context: .
          file: backend/Dockerfile
          push: true
          tags: ghcr.io/${{ github.repository }}/backend:latest

      - name: Build and push frontend
        uses: docker/build-push-action@v5
        with:
          context: .
          file: frontend/Dockerfile
          push: true
          tags: ghcr.io/${{ github.repository }}/frontend:latest

  deploy:
    needs: build-and-push
    runs-on: ubuntu-latest
    steps:
      - name: Deploy over SSH
        uses: appleboy/ssh-action@v1.0.3
        with:
          host: ${{ secrets.DEPLOY_HOST }}
          username: ${{ secrets.DEPLOY_USER }}
          key: ${{ secrets.DEPLOY_SSH_KEY }}
          script: |
            cd /opt/docanalysis
            git pull
            docker compose pull
            docker compose up -d --build
            docker image prune -f
```

Store `DEPLOY_HOST`, `DEPLOY_USER`, and `DEPLOY_SSH_KEY` as **GitHub Actions repository
secrets** (Settings → Secrets and variables → Actions) — never commit them.

**Reminder:** every deploy restarts the single backend container, which clears
`DOCUMENT_STORE` (see the architectural constraint at the top of this guide). Communicate
this to users (e.g., "please re-upload after a maintenance window") until the Redis
refactor lands.

---

## 8. Security Hardening Checklist

- [ ] **HTTPS only** — Caddy (or your reverse proxy) redirects HTTP→HTTPS automatically;
      verify with `curl -I http://your-domain` and confirm a redirect.
- [ ] **Restrict CORS** — change `backend/main.py`:
      ```python
      app.add_middleware(
          CORSMiddleware,
          allow_origins=["https://docanalysis.yourcompany.com"],
          allow_methods=["*"],
          allow_headers=["*"],
      )
      ```
      Never use `allow_origins=["*"]` in production for an API that handles uploaded
      document content.
- [ ] **Disable interactive API docs in production** (optional but common for internal
      tools) — in `backend/main.py`:
      ```python
      app = FastAPI(title="PDF Document Analysis API", docs_url=None, redoc_url=None, openapi_url=None)
      ```
- [ ] **Secrets never in the image or git** — confirmed via `.dockerignore` and `.gitignore`
      already excluding `.env`.
- [ ] **Run containers as non-root** — already done in both Dockerfiles (`USER appuser`).
- [ ] **Firewall** — only ports 80/443 (and SSH) open on the host; backend/frontend ports
      (8000/8501) are **not** published directly, only reachable via the `app` Docker
      network from Caddy.
- [ ] **Rate limiting** — add a `rate_limit` directive at the Caddy layer (or `slowapi` in
      FastAPI) on `/api/ask`, `/api/summary`, etc. to protect your Groq API quota/cost from
      abuse.
- [ ] **Upload size enforcement at the proxy too** — Caddy/Nginx should also cap request
      body size (defense in depth alongside the app's own `MAX_UPLOAD_MB` check), e.g. in
      the `Caddyfile`:
      ```
      request_body {
          max_size 25MB
      }
      ```
- [ ] **Keep dependencies pinned and patched** — re-run `pip list --outdated` periodically
      and re-test before bumping, especially around `groq`/`httpx` given the known
      incompatibility history (see [DOCUMENTATION.md](DOCUMENTATION.md#10-troubleshooting)).
- [ ] **Rotate the Groq API key** on a schedule and immediately if ever exposed.

---

## 9. Scaling Beyond a Single Instance

Only pursue this once real traffic justifies it. Required before running more than one
backend replica or worker:

1. **Externalize session state.** Replace `backend/store.py`'s in-memory
   `DOCUMENT_STORE` dict with Redis (or a database):
   - Serialize `chunks`, `chunk_pages`, `cleaned_text`, and metadata as JSON/hash fields.
   - Persist the FAISS index to disk/object storage per document
     (`faiss.write_index`/`faiss.read_index`) instead of holding the live index object in
     process memory, and store just its location in Redis.
   - Keep `save_document(session)` / `get_document(doc_id)`'s function signatures the same
     so the rest of the app (`routes.py`, `retriever.py`) doesn't need to change.
2. **Add TTL-based session eviction** (Redis `EXPIRE`, or a scheduled cleanup job) so
   storage doesn't grow unbounded.
3. **Re-enable multiple workers/replicas**:
   - Docker Compose: `deploy.replicas` (with Swarm mode) or just run
     `uvicorn ... --workers 4` in the backend Dockerfile's `CMD`.
   - Or move to real orchestration: **Kubernetes** (Deployment + Service + Ingress with
     TLS via cert-manager) or **AWS ECS Fargate** (Task Definition + Application Load
     Balancer), both straightforward once state is externalized since the containers
     become stateless.
4. **Put a load balancer in front** (cloud LB, or Nginx/Caddy in a load-balancing role) —
   now safe because any replica can serve any request once session state lives in Redis.
5. **Consider autoscaling** based on CPU (embedding generation is CPU-bound) or request
   queue depth, once you're on Kubernetes/ECS.

At that point also revisit [Section 8](#8-security-hardening-checklist)'s rate limiting —
protecting Groq API quota/cost matters even more with multiple replicas able to fan out
requests concurrently.

---

## 10. Post-Deployment Verification

After every deploy:

```bash
# 1. Health check
curl https://docanalysis.yourcompany.com/api/health

# 2. Container status
docker compose ps
docker compose logs --tail=50 backend
docker compose logs --tail=50 frontend

# 3. Smoke test the full pipeline
#    - Open the site, upload a real PDF
#    - Confirm Summary, Q&A (with source citations), Keywords, FAQs, Entities all work
```

## 11. Rollback

Docker Compose keeps the previous image locally until pruned:

```bash
cd /opt/docanalysis
git log --oneline -5          # find the last known-good commit
git checkout <previous-sha>
docker compose up -d --build
```

Or, if using the GHCR-tagged CI/CD pipeline from Section 7, deploy a specific prior tag
instead of `latest`:

```bash
docker pull ghcr.io/<org>/<repo>/backend:<previous-sha>
# update docker-compose.yml image tag, then:
docker compose up -d
```

Because the backend holds session state in memory, a rollback (like any restart) clears
active document sessions — this is expected until the [Redis refactor](#9-scaling-beyond-a-single-instance)
is in place.
