"""All HTTP endpoints. Each file is one group of URLs; the work itself is done in the
feature folders (app/ingestion, later app/search), so these files stay thin:
read the request -> call the feature -> shape the response.

  deps.py        shared dependencies (database session, settings, file storage)
  health.py      /api/health
  imports.py     /api/ingestion/runs ...      upload, list, follow and delete imports
  resumes.py     /api/resumes/{id} ...        download, text, delete one resume
  candidates.py  /api/candidates/{id}         candidate profile
"""

from fastapi import APIRouter

from app.api import candidates, health, imports, resumes

api_router = APIRouter(prefix="/api")
for module in (health, imports, resumes, candidates):
    api_router.include_router(module.router)
