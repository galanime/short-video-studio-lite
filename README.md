# Short Video Studio Lite

Short Video Studio Lite is the public demo build of a merchant short-video workflow system. It keeps the product structure, pipeline shape, web UI, tests, and mock export flow while removing private provider execution and commercial deployment details.

## Portfolio summary

| Area | Lite implementation |
| --- | --- |
| Workflow | Merchant brief → template selection → script → storyboard → review → mock publish bundle |
| Public safety | Mock providers only, no real Volcengine / JiMeng execution, no private browser profile, no customer metadata |
| Engineering | FastAPI backend, Pydantic models, provider abstraction, React web UI, Vite build, pytest coverage |
| Demo value | Runs locally without paid API keys and produces reviewable mock output for screenshots / walkthroughs |

## What Lite includes

- Merchant brief form for common short-video use cases
- Template packs and prompt-like structured generation logic
- Script, storyboard, review, and publish-pack workflow
- Mock providers for safe public demos
- Mock export bundle for workflow review
- React + Vite web interface
- Windows-friendly local startup path
- Backend tests and frontend production build path

## What Lite does not include

- Real Volcengine, JiMeng, Seedance, or paid video provider execution
- Private deployment scripts
- Customer license metadata
- Private browser profile automation
- Full commercial batch operations
- Auto-publishing to Douyin, Xiaohongshu, or other platforms

Use the private Pro workspace for real provider integration and commercial deployment. Use this Lite repo for safe open-source demos, onboarding, screenshots, and interviews.

## Repository layout

```text
short-video-studio-lite/
├── src/short_video_studio/       # Backend app, services, providers, static build output
├── tests/                        # Backend pytest suite
├── web/                          # React + Vite frontend
├── examples/                     # Demo input / mock export material when present
├── FAQ.md                        # Public boundary and demo FAQ
└── start-panel.bat               # Windows launcher
```

## Typical demo flow

1. Start the local app.
2. Fill the merchant brief.
3. Queue a generation job.
4. Review the generated script and storyboard.
5. Approve the job.
6. Export the mock publish bundle.
7. Use the output for screenshots, interview walkthroughs, or workflow discussion.

## Run locally

### Backend

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .[dev]
uvicorn short_video_studio.main:app --host 127.0.0.1 --port 8787 --reload
```

Backend URL: `http://127.0.0.1:8787`

### Frontend

```powershell
cd web
npm.cmd install
npm.cmd run dev
```

Vite dev URL: `http://127.0.0.1:5173`

### Build frontend into backend static files

```powershell
cd web
npm.cmd install
npm.cmd run build
```

The build writes into `src/short_video_studio/static/`.

## Verification status

Last local verification in this workspace:

```powershell
py -m pytest tests
# 21 passed
```

```powershell
cd web
npm.cmd audit fix
npm.cmd run build
# build passed, 0 vulnerabilities
```

## Public-release checklist

Before publishing or sharing a fork:

- Keep only mock providers in public configuration.
- Do not commit real API keys, cookies, browser profiles, or account data.
- Do not copy Pro-only provider code, private scripts, or customer assets into Lite.
- Keep example outputs synthetic or clearly mock/demo-only.
- Re-run backend tests and frontend build after dependency updates.

## FAQ

See [FAQ.md](FAQ.md) for the public boundary between Lite and Pro.
