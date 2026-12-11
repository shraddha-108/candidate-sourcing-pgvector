"""Creates the FastAPI app. Endpoints live in app/api; run with: uvicorn app.main:app --reload"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import api_router
from app.core.config import get_settings

app = FastAPI(title="Candidate Sourcing API")

# The Vite dev server proxies /api, so CORS is only needed when the frontend
# calls the API directly from another origin.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[get_settings().frontend_origin],
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["*"],
)

app.include_router(api_router)
