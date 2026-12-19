from fastapi import FastAPI
from mangum import Mangum

from app.errors import register_error_handlers
from app.routes import (
    alerts,
    board,
    claims,
    donations,
    health,
    intake,
    needs,
    regions,
    runs,
    volunteers,
)

app = FastAPI(title="Ember", version="0.2.0")
register_error_handlers(app)

for module in (
    regions,
    board,
    volunteers,
    donations,
    needs,
    claims,
    alerts,
    runs,
    intake,
    health,
):
    app.include_router(module.router, prefix="/v1")

handler = Mangum(app)
