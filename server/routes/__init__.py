from fastapi import APIRouter
from server.routes import workspace, measurements, experts, ranking, observations, exports
router = APIRouter()
for module in (workspace, measurements, experts, ranking, observations, exports):
    router.include_router(module.router)
