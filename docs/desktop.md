# AMAVA Desktop

AMAVA includes a PyQt6 desktop client for the current multi-tenant backend. It
covers account access, Amazon and supplier credentials, gated/ungated checks,
FBA and FBM calculations, FBA Check All, supplier scraping, sales, CSV export,
saved form values, backend health, and activity logs.

## Install and run

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements-desktop.txt
python -m amava_desktop
```

Or run:

```powershell
.\run_desktop.ps1
```

For the focused gated/ungated checker—the GUI replacement for the legacy
`Check_Un_Gated.py` workflow—run:

```powershell
.\run_checker.ps1
```

Running `Check_Un_Gated.py` directly also opens the focused checker. The old
embedded-list runner remains available only with the explicit
`--legacy-batch` argument.

The default service URL is `http://127.0.0.1:8000`. When that URL is local and
unavailable, the desktop can start `python -m amava_api` automatically. A
remote HTTPS API can instead be entered on the Connection page.

## Persistence and secrets

- API URL, timeout, retries, email, and non-secret form inputs are stored with
  platform-native `QSettings`.
- Remembered API keys are encrypted through the local AMAVA `SecretBox`.
- Amazon and supplier passwords are never stored in desktop preferences. They
  are submitted to the backend credential vault, encrypted there, and cleared
  from the UI after saving.
- Eligibility results, scrape history, products, and bulk calculations remain
  stored per user by the backend.

## Failure handling

All HTTP operations run through `QThreadPool`; the interface remains responsive
while Amazon or suppliers respond. GET calls and explicitly safe operations
use bounded exponential retries for timeouts, rate limits, and temporary
server failures. Scraping is never automatically replayed because doing so can
duplicate expensive work.

Errors are translated into offline, timeout, authentication, cancellation, and
server-response messages. The notice bar keeps the last safe action available
through a Retry button. Active requests can be cancelled from the status bar.

## Packaging note

PyQt6 is GPL-3.0/commercial dual-licensed. Confirm the appropriate Riverbank
license before distributing a proprietary desktop build.
