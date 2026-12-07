import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from server.database import initialize
from server.routes import router
from server.routes.exports import ROOT
from server.schemas import validation_handler
@asynccontextmanager
async def lifespan(_app: FastAPI):
    initialize()
    yield
app = FastAPI(title='JPO Decision Lab', version='2.0.0', docs_url='/api/docs', openapi_url='/api/openapi.json', lifespan=lifespan)
app.add_exception_handler(RequestValidationError, validation_handler)
app.include_router(router)
app.mount('/assets', StaticFiles(directory=ROOT/'web'), name='assets')
if os.environ.get('VERCEL'):
    initialize()
