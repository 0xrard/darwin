# DARWIN — Visual Evolution Lab

An evolutionary execution runtime for living machines, powered by Virtax. DARWIN branches running microVMs, preserves multi-process state, evaluates competing strategies and selects subsequent generations within compute budgets.

## Explore the project

| Directory | Purpose |
| --- | --- |
| `runtime/` | Python evolution engine, Virtax provider, CLI, SDK and authenticated API |
| `runtime/tests/` | Automated runtime and API tests |
| `web/` | Live UI, HTML template and replay build tools |
| `public/` | Static, read-only Vercel demo |
| `evidence/` | Redacted Boxd reports by version; local benchmarks in `local/` |
| `docs/` | Product, design, historical release notes and UI review |
| `examples/` | Example experiment configuration |

## Try without Boxd

Open `public/index.html` in a browser or serve it using `python3 -m http.server 8000 --directory public`. Replay uses recorded Boxd experiments; playback pacing is illustrative, not actual operation timing. No VM is created.

## Run on a Virtax host

From the repository root, on the existing Linux Boxd machine:

```bash
source ~/.virtax-env
cd runtime
python3 -m unittest discover -s tests -v
python3 darwinctl.py --store ~/darwin-v0.7/platform-jobs serve --network net_YOURNETWORK --port 8787
```

Replace the network placeholder with your actual Virtax network. Use the same existing platform store to share the job lock and history. Stop the old API process first; do not run legacy direct experiments concurrently. The API binds to `127.0.0.1`. Access it using authenticated SSH port forwarding (for example `ssh -L 8787:127.0.0.1:8787 USER@HOST`), then open `http://127.0.0.1:8787` locally. Keep the bearer token private. Never expose this development API directly to the public Internet.

In New experiment, connect to the API, configure budgets, explicitly authorize VM creation, and start. Jobs continue if the browser disconnects. Cancellation is cooperative between rounds; live lineage updates show completed rounds, not individual Virtax operations. Health indicates API readiness, not verified Virtax connectivity. One built-in workload is supported; no monetary billing cap is implemented.

## Validation and deployment

Run the tests as shown above. From the root, `python3 web/build.py` rebuilds the private/live HTML from the template and recorded reports; `python3 web/browser_check.py` is an optional DOM check requiring Playwright and Chromium. The public replay is a separately hardened static artifact. Import the repository into Vercel (Other, no build/install command, output directory `public`). No environment variables are needed for the public demo. Live browser integration on Boxd remains to be validated.

## Engineering evidence

The eight Boxd evidence files preserve numeric results and state digests, with infrastructure IDs and process tokens consistently pseudonymized and private paths/network IDs omitted. The original private reports are retained separately. Recorded scheduler comparisons used three seeds and one workload in nested Boxd virtualization: cost-aware used 20% fewer forks and about 16% less mean time than fixed, with better fitness on two of three seeds. The binary application checkpoint was faster at all five tested state sizes. These are not bare-metal benchmarks and do not establish universal superiority.

See [product context](docs/PRODUCT.md), [design system](docs/DESIGN.md), [historical releases](docs/versions/) and [UI polish review](docs/reviews/polish-v0.8.1.md). Historical release notes describe their original folder layouts; use this README for current commands.
