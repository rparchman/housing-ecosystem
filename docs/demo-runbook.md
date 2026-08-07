# Demo Runbook — Landbank Presentation

Two parts: **Part A** is a cold-start verification you run once, now, to prove
the app actually works on this laptop. **Part B** is the demo-day sequence.

Commands are PowerShell (Windows). Report any error output back and we'll fix
it — Part A exists specifically to surface failures while there's still time.

---

## Part A — Cold-start verification (~45 min, do this today)

### A0. Set up the shell

```powershell
cd C:\Users\ricki\housing-ecosystem
.\.venv\Scripts\Activate.ps1
$env:DATABASE_URL = "postgresql://housing:Deeznuff1@127.0.0.1:5433/housing"
```

The password is deliberately alphanumeric. It used to be `Deeznuff#1`, and the
percent-encoded `%23` form did not survive the round trip to the server —
authentication failed from the host while the identical password worked from
inside the container. Don't reintroduce a URI-reserved character.

### A1. Start Postgres

```powershell
docker compose up -d db
docker compose ps
```

✅ Expect `housing_db` as `healthy` within ~15s.

❌ If Docker Desktop isn't running, start it and retry.

⚠️ **This machine runs a native Windows PostgreSQL service on 5432.** That is
why the container is published on **5433** instead — see the comment in
`docker-compose.yml`. Always connect to `127.0.0.1:5433` for this project.
Never `localhost:5432`, which reaches the wrong server and fails
authentication in a way that looks like a bad password. Verify who owns each
port any time this misbehaves:

```powershell
Get-NetTCPConnection -LocalPort 5432,5433 -State Listen |
  Select-Object LocalAddress, LocalPort, OwningProcess,
    @{n='Process';e={(Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue).ProcessName}}
```

### A2. Apply migrations

```powershell
python db/migrate.py
```

✅ Expect `apply 0001_init_schema.sql` … through `0009_county_outreach.sql`,
then `Migrations complete.` Re-running prints `skip` for each — it's idempotent.

❌ **This has never been executed against a live database.** If a migration
fails, capture the full traceback and the filename — that's the fix I need.

### A3. Seed real parcel data

```powershell
python db/seed.py
```

✅ Expect `Seeded N parcels, N landbank entries, ...`. N should be in the
thousands, not 60.

⚠️ This issues a `DELETE FROM parcels` for anything not in the dataset. Safe on
a fresh DB; be aware if you ever have hand-entered parcels you care about.

❌ If it fails on `zoning_code`/`area_sqft` being null, that's the known
field-name divergence — report the traceback.

### A4. Start the API

```powershell
uvicorn api.server:app --reload --port 8000
```

✅ Expect `Application startup complete.` Then in a second terminal:

```powershell
curl http://localhost:8000/parcels?limit=3
curl http://localhost:8000/analytics/counts
```

Expect real JSON with real Michigan addresses.

❌ `ModuleNotFoundError: fastapi` → you're not in `.venv`, or you installed from
root `requirements.txt` (see B3 in the audit). Use `requirements-dev.txt`.

❌ `RuntimeError: JWT_SECRET is not set` → `.env` isn't being loaded from the
repo root.

### A5. Start the frontend

```powershell
cd apps\web
npm run build     # never been run — do this before npm run dev
npm run dev
```

✅ `npm run build` should complete without TypeScript errors. This is the single
most likely thing to be broken, because it has never been executed in any
session that wrote this code. **Report the full error list if it fails.**

Then open http://localhost:5173.

### A6. Click the four pillars

Work through each and note anything that looks wrong:

1. **Statewide coverage** — `/parcels`. Map pins render? Table populated?
   County filter works? Try Wayne, Ingham, Kalamazoo, Saginaw, Calhoun.
2. **Public portal** — search a real address, open a parcel detail page.
   **Do the parcel photos load?** They're hot-linked to
   `public-*.epropertyplus.com`. Broken images here are the most visible
   possible failure. Note which parcels have working photos — you'll pick your
   demo parcel from that set.
3. **Offer submission** — submit an offer as an anonymous visitor. Expect 201.
4. **Staff workflow** — run `python db/seed_demo.py`, then log in as
   `director@example.invalid` / `demo1234`. Visit `/admin`: the queue is
   populated with real parcels carrying offers in submitted, under_review,
   approved, and closed states. Approve one, close it, confirm the parcel
   flips to `sold`. Re-run `seed_demo.py` to reset to the same starting state.

5. **County isolation** — that director account is granted **Wayne only**,
   while offers exist in three counties. The queue must show Wayne alone. Then
   probe the API directly with its token and no county parameter:
   ```powershell
   curl -H "Authorization: Bearer <token>" http://127.0.0.1:8000/parcels/offers/pending
   ```
   Still Wayne-only. That's the hole that used to leak the statewide queue.

### A7. Run the tests

```powershell
cd C:\Users\ricki\housing-ecosystem
pytest
```

✅ ~39 tests. Report failures — they use a fake cursor, so they should pass
without a database.

### A8. Probe the isolation gap (optional but instructive)

With your admin token, this returns every county's offers regardless of grants:

```powershell
curl -H "Authorization: Bearer <token>" http://localhost:8000/parcels/offers/pending
```

Then create a staff account granted only Wayne, and run the same call. If it
returns non-Wayne offers, finding B2 is confirmed at runtime.

---

## Part B — Demo day

### B0. The night before

- [ ] B1 demo seed built and run (otherwise the workflow section has no data)
- [ ] B2 county isolation fixed (or you've decided to skip that pillar)
- [ ] Full Part A run on the **actual demo laptop**, on the **venue network** if
      you can — the photo URLs are the network-dependent part
- [ ] Screenshots or a screen recording of the full happy path, saved locally,
      as a fallback if anything dies live
- [ ] Browser bookmarks for each demo URL, so you never type a URL on stage
- [ ] Notifications off, second monitor arranged, browser zoom ~125%

### B1. Pre-flight, 15 minutes before (~3 min)

```powershell
cd C:\Users\ricki\housing-ecosystem
.\.venv\Scripts\Activate.ps1
$env:DATABASE_URL = "postgresql://housing:Deeznuff1@127.0.0.1:5433/housing"
docker compose up -d db
python db/migrate.py
python db/seed.py
python db/backfill_gis.py data/raw/wayne/wayne_county_allcomm_n.shp --county Wayne --commit
python db/seed_demo.py
uvicorn api.server:app --port 8000
```

Second terminal:

```powershell
cd C:\Users\ricki\housing-ecosystem\apps\web
npm run dev
```

Then load every demo page once in the browser so it's warm — first-load latency
on a cold connection pool reads as "slow product."

Leave the terminals off-screen. Nobody needs to watch uvicorn logs.

### B2. Suggested narrative (~15 min)

**1. The data is real (3 min).** Open `/parcels` on the statewide map. Zoom to
their county. Say the number of real parcels you're holding for their
jurisdiction. Then let *them* name an address and search it live. This is your
strongest moment — no other pitch in the room will survive an audience-chosen
query. (Have a fallback address ready in case they name one you don't hold.)

**2. The resident experience (3 min).** Open a parcel with a working photo.
Show the detail page — address, assessed value, zoning, program, the link back
to their own ePropertyPlus listing. Submit an offer as an anonymous resident.

**3. The staff experience (5 min).** Log in as the county director. The offer
you just submitted is at the top of the queue. Review it, approve it — point
out that sibling offers on the same disposition auto-reject, so two staff can't
accidentally sell the same lot twice. Close it. Parcel flips to `sold`.
Mention the audit log records actor, before, and after for every transition —
this is the FOIA/municipal-audit answer, and they will care.

**4. Isolation (2 min).** Log in as a Wayne-only account. Show that the county
selector offers only Wayne. *Only demo this if B2 is fixed* — if a technical
attendee asks "what stops Genesee staff from approving our parcels?", you want
the answer to be a demonstration, not a roadmap item.

**5. Where this goes (2 min).** Ingestion pipeline already handles six county
portals; adding a seventh is a scraper config, not a rebuild.

### B3. Known questions and honest answers

- *"Is this live in production anywhere?"* — No. Helm charts, CI/CD, and TLS
  ingress are built; nothing is deployed. Say so plainly; they'll respect it
  more than a hedge, and a land bank buying municipal software will do
  reference checks.
- *"Where does the data come from?"* — Their own public ePropertyPlus portals
  and county GIS. Not resold, not licensed from a vendor.
- *"Can we upload our shapefile?"* — Yes: `POST /ingestion/bulk-import` handles
  shapefile→GeoJSON→normalize→dedup→upsert. Today it's an admin API call, not a
  UI button. Don't overstate this one.
- *"Document storage / e-signature?"* — Schema exists (`documents` table with
  expiration alerts). No upload endpoint yet. Roadmap, not built.
- *"Offer scoring?"* — `offers.score` column exists; scoring is a manual staff
  decision today. Worth asking them how *they* score — it's a real discovery
  question and turns a gap into a conversation.

### B4. If something breaks live

Don't debug on stage. Switch to the recorded walkthrough, say "let me show you
this from a recording and I'll follow up with a live link," and move on. The
recovery reads as professional; ten seconds of squinting at a stack trace does
not.
