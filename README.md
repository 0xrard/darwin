# DARWIN 0.8 — Visual Evolution Lab

A browser interface for the tested v0.6 evolution engine and v0.7 platform. No frontend dependencies, no CDN, no fake VM fallback. The default view replays recorded Boxd evidence. Eight redacted JSON reports are included; the browser embeds their parsed content. Exported JSON preserves values but not necessarily original whitespace. Public evidence directories contain redacted copies; original reports remain in the private release.

## Try without Boxd
Open `web/index.html` in a local browser. Select a run, play or scrub the generations, select machine nodes, inspect workers and decisions, and compare benchmarks. Replay pacing is illustrative, not actual operation timing. No VM is created. If your mobile file viewer does not execute JavaScript, open the HTML using a browser or serve it locally.

## Install on the existing Boxd machine
```
cd ~
python3 -m zipfile -e DARWIN-v0.8.1.zip .
cd darwin-v0.8.1
source ~/.virtax-env
python3 -m unittest discover -s tests -v
python3 darwinctl.py --store ~/darwin-v0.7/platform-jobs serve --network net_YOURNETWORK --port 8787
```
Use the same existing platform store to share the job lock and history with v0.7. Stop any old API process before switching versions. Do not run legacy direct experiments concurrently (they do not share the platform lock). The server listens only on 127.0.0.1. On a client with authenticated SSH access, use an SSH local port forward to Boxd (e.g. `ssh -L 8787:127.0.0.1:8787 USER@HOST` using your actual SSH details), then open `http://127.0.0.1:8787` on that client. A verified secure Boxd forwarding mechanism can also be used if available. Do not expose this development server directly to the public Internet. Keep the printed bearer token private; use it in New experiment > Connect. Existing jobs can be opened without creating new VMs. The health endpoint checks API readiness, not Virtax connectivity.

For live execution choose New experiment, configure budgets, authorize real VM creation, and Start. A job continues on the server if the browser disconnects. Reopen it in Job history. Cancellation is cooperative and checked between rounds. Only completed rounds are displayed in the lineage; SSE transports snapshots, not raw Virtax lifecycle events. The live resource indicator counts journals, not active VMs. One built-in workload is supported. No billing cap, public deployment, or authentication hardening beyond the loopback bearer token is provided. Do not expose the embedded original reports to others unless comfortable sharing their internal machine identifiers and paths.

## Validation
`python3 -m unittest discover -s tests -v` — 27 local tests, including evidence equality, HTTP serving, token enforcement, and stored-job SSE. Optional `python3 web/browser_check.py` requires playwright and Chromium and exercises the HTML DOM (not direct navigation or live browser integration). Local browser policy blocked navigation to localhost and file URLs; page content was rendered with Playwright instead. Live UI start/cancel and streaming on Boxd still require end-to-end verification. Engine is unchanged from v0.7. A visual preview is recorded separately.

Benchmark limitations: Boxd nested virtualization, three seeds for scheduler comparison, one workload, one seed per state size. Cost-aware saves 20% forks and about 16% mean time vs fixed in those recorded runs; it is not universally superior. Application binary handoff was faster than Virtax at all five measured sizes. No bare-metal performance claim.

## Interface polish 0.8.1

The interface refinement preserves the v0.8 backend and original Boxd evidence. See `PRODUCT.md`, `DESIGN.md`, and `reports-v0.8.1/polish.md`. Open `web/index.html` for offline replay, or use the existing authenticated server instructions above for live mode. Rebuild the embedded HTML with `python3 web/build.py` after template edits. No new dependencies required.

## Public Vercel demo
Import this repository, choose Other, leave build command empty, output `public`. The demo is read-only and never connects to Virtax. Machine/Point/disk identifiers and process tokens in public evidence are consistent pseudonyms; private paths and network ID are omitted. Digests, numerical results, equality relationships, and recorded decisions are preserved. The unredacted reports are kept separately by the operator. Do not add Virtax or API credentials to Git or Vercel.
