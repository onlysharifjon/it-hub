"""Minar Space (space.minaracademy.uz) — o'quvchi kabineti API'si.

CRM bilan bir jarayon va bir baza. Frontend shartnomasi: minar-academy/API-CONTRACT.md,
endpointlar ro'yxati: minar-academy/docs/API-LIST.md.

`backend/main.py` oxirida `setup(app)` chaqiriladi:
  * `/space/...`        — o'quvchi API'si (nginx: space.minaracademy.uz/api/ -> shu prefiks, WebSocket ham)
  * `/space/admin/...`  — xodimlar API'si (faqat CRM domeni orqali; space domenida nginx 404 qaytaradi)
"""


def setup(app, *, student: bool | None = None, admin: bool = True) -> None:
    """`student=None` — `MINAR_STUDENT_API` env'dan (default "true").

    Docker'da o'quvchi API'si alohida `space-api` servisida (backend/space_app.py) ishlaydi,
    CRM konteyneri esa `MINAR_STUDENT_API=false` bilan faqat xodimlar API'sini ulaydi —
    bellashuv xonalari xotirada, shuning uchun ular bitta jarayonda qolishi shart.
    """
    import os

    from .errors import MinarError, minar_error_handler
    from . import academy_models, arena_history, arena_classroom_models, arena_series_models, arena_record
    from . import models  # noqa: F401  (jadvallar Base.metadata ga qo'shilsin)

    if student is None:
        student = os.getenv("MINAR_STUDENT_API", "true").lower() != "false"

    app.add_exception_handler(MinarError, minar_error_handler)
    @app.middleware("http")
    async def academy_private_responses(request, call_next):
        response = await call_next(request)
        if '/academy' in request.url.path:
            response.headers['Cache-Control'] = 'no-store'
            response.headers['X-Content-Type-Options'] = 'nosniff'
        return response

    if student:
        from .arena_classroom import student_router as classroom_student
        from .arena_series import router as series_router
        for arena_router in (arena_history.router, arena_record.router, series_router, classroom_student):
            app.include_router(arena_router, prefix="/space", tags=["arena"])
        from .academy import router as academy_router
        app.include_router(academy_router, prefix="/space", tags=["academy"])
        from .router import router as student_router
        app.include_router(student_router, prefix="/space", tags=["space"])
        from .study_router import router as study_router
        app.include_router(study_router, prefix="/space", tags=["study"])
    if admin:
        from .arena_classroom import staff_router as classroom_staff
        app.include_router(classroom_staff, prefix="/space/admin", tags=["arena-staff"])
        from .academy import staff as academy_staff
        app.include_router(academy_staff, prefix="/space/admin", tags=["academy-staff"])
        from .admin import router as admin_router
        app.include_router(admin_router, prefix="/space/admin", tags=["space-admin"])
        from .guides import router as guides_router
        app.include_router(guides_router, prefix="/space/admin", tags=["space-guides"])
        from .staff_study import router as staff_study_router
        app.include_router(staff_study_router, prefix="/space/admin", tags=["space-staff"])
