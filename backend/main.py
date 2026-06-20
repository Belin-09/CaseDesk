from fastapi import FastAPI
from database import engine, Base
from sqlalchemy import text
import models
from routers import auth as auth_router
from routers import upload as upload_router

from routers import cases as cases_router

from routers import review as review_router

from fastapi.middleware.cors import CORSMiddleware

from routers import analytics as analytics_router

from routers import export as export_router



Base.metadata.create_all(bind=engine)

app = FastAPI(title="CaseDesk API", version="1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten this later for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(cases_router.router)
app.include_router(auth_router.router)
app.include_router(upload_router.router)
app.include_router(review_router.router)
app.include_router(analytics_router.router)
app.include_router(export_router.router)



@app.get("/")
def root():
    return {"message": "CaseDesk API is running"}

@app.get("/health")
def health():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ok", "database": "connected"}
    except Exception as e:
        return {"status": "error", "database": str(e)}