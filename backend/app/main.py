from fastapi import FastAPI
from mangum import Mangum

from app.routes.regions import router as regions_router

app = FastAPI(title="Ember")
app.include_router(regions_router, prefix="/v1")

handler = Mangum(app)