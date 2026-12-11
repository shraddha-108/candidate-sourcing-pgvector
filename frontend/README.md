# Candidate Sourcing — Frontend

React + TypeScript single-page app. It talks to the backend only over HTTP (`/api/...`),
so the frontend and backend are separate projects that can be built and deployed independently.

## Run it

```bash
cd frontend
npm install
npm run dev          # http://localhost:5173
```

The app has no data of its own: start the backend (FastAPI, port 8000) first.
The dev server forwards every `/api/*` call to it (see `vite.config.ts`).

| Command | What it does |
|---|---|
| `npm run dev` | Dev server with hot reload |
| `npm run build` | Type-check + production build into `dist/` |
| `npm run preview` | Serve the production build locally |
| `npm run lint` | Lint with oxlint |

## Stack

Vite · React 19 · TypeScript · Tailwind CSS v4 · React Router · TanStack Query · lucide-react icons

## Screens

| Route | Screen |
|---|---|
| `/search` | Type a query in plain words → parsed filter chips (editable) → ranked candidate cards |
| `/shortlisted` | Shortlisted candidates (not built yet: always 0, empty state) |
| `/import` | Drag-and-drop PDFs/DOCX or a ZIP; list of imports with live progress |
| `/import/:id` | One import: status of every file (added, duplicate, failed) |
| `/candidates/:id` | Full profile, opened from a search result or an import |

## Layout

```
src/
  services/
    backendClient.ts     functions that call the backend API (fetch)
    backendTypes.ts      shapes of the data the backend returns (the API contract)
  components/
    AppLayout.tsx        sidebar + page frame
    CandidateCard.tsx    one candidate in a result list
    ImportRunCard.tsx    one import with progress bar
    SearchFilters.tsx    filter chips + edit-filters form
    SharedUi.tsx         Button, Chip, Avatar, Card, Spinner, ErrorBox, EmptyState
  pages/                 one file per screen (SearchPage, ShortlistedCandidatesPage,
                         ImportCandidatesPage, ImportDetailsPage, CandidateProfilePage)
  lib/formatters.ts      date / experience / initials formatting helpers
```

## Backend endpoints this app expects

| Method | Path | Returns |
|---|---|---|
| POST | `/api/search` | `SearchResponse` (body: `SearchRequest`) |
| GET | `/api/candidates/{id}` | `CandidateDetail` |
| POST | `/api/ingestion/runs` | `IngestionRun` (multipart field `files`) |
| GET | `/api/ingestion/runs` | `IngestionRun[]` |
| GET | `/api/ingestion/runs/{id}` | `IngestionRunDetail` |
| GET | `/api/resumes/{id}/file` | the original resume file |

Types are in `src/services/backendTypes.ts`. The endpoints themselves are implemented in the backend project.

## Not in this version

- No sign-up or login. The app serves one organization; the backend uses a fixed organization id.
  Because resumes contain personal data, run it only on localhost or an internal network.
- No saved candidates, jobs or "Add to job".
