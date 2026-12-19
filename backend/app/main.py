from fastapi import FastAPI
from mangum import Mangum

from app.errors import register_error_handlers
from app.routes.regions import router as regions_router

app = FastAPI(title="Ember", version="0.1.0")
register_error_handlers(app)
app.include_router(regions_router, prefix="/v1")

handler = Mangum(app)
