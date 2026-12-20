from fastapi import APIRouter

from app.modules.announcements.router import router as announcements_router
from app.modules.attendance.router import router as attendance_router
from app.modules.auth.router import router as auth_router
from app.modules.documents.router import router as documents_router
from app.modules.employees.router import router as employees_router
from app.modules.integrations.router import router as integrations_router
from app.modules.leaves.router import router as leaves_router
from app.modules.notifications.router import router as notifications_router
from app.modules.payroll.router import router as payroll_router
from app.modules.performance.router import router as performance_router
from app.modules.projects.router import router as projects_router
from app.modules.tasks.router import router as tasks_router

api_v1_router = APIRouter()
api_v1_router.include_router(auth_router)
api_v1_router.include_router(employees_router)
api_v1_router.include_router(attendance_router)
api_v1_router.include_router(leaves_router)
api_v1_router.include_router(tasks_router)
api_v1_router.include_router(projects_router)
api_v1_router.include_router(payroll_router)
api_v1_router.include_router(documents_router)
api_v1_router.include_router(announcements_router)
api_v1_router.include_router(notifications_router)
api_v1_router.include_router(performance_router)
api_v1_router.include_router(integrations_router)
