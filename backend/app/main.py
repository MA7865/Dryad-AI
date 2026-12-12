from fastapi import FastAPI

from backend.app.api import chatbot, fires, forest_health, ignition_risk, routing, vegetation, weather

import os

from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

app = FastAPI(title="DRYAD AI API")

# Member 1 - Forest Health
app.include_router(forest_health.router)
app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(CORSMiddleware, allow_origins=os.getenv("CORS_ORIGINS", "*").split(","),
                   allow_methods=["GET", "POST"], allow_headers=["*"])
# Member 2 - Vegetation & Anomaly
app.include_router(vegetation.router)

# Member 3 - Ignition risk and weather
app.include_router(ignition_risk.router)
app.include_router(weather.router)

# Member 4 - Fire monitoring and spread
app.include_router(fires.router)

# Risk-aware routes over the shared patch grid
app.include_router(routing.router)
app.include_router(chatbot.router)


@app.get("/")
def root():
    return {
        "service": "DRYAD AI API",
        "docs": "/docs"
    }
