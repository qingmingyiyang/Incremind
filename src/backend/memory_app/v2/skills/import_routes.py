from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile


def install_import_routes(application, *, service, guard, origin, call):
    router = APIRouter(prefix='/api/v2/skill-imports', dependencies=[Depends(guard)])

    @router.get('')
    def listing():
        return call(service.list)

    @router.post('')
    async def upload(request: Request):
        origin(request)
        async with request.form() as form:
            if set(form) != {'target', 'files'} or len(form.getlist('target')) != 1:
                raise HTTPException(400, 'invalid_skill_import')
            files = []
            for file in form.getlist('files'):
                if not isinstance(file, UploadFile):
                    raise HTTPException(400, 'invalid_skill_import')
                files.append((file.filename, await file.read()))
            result = await run_in_threadpool(call, service.ingest, form['target'], files)
        return JSONResponse(result, status_code=201)

    @router.post('/{identity}/adoption')
    async def adoption(identity: str, request: Request):
        origin(request)
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(400, 'invalid_skill_fields') from None
        if (not isinstance(body, dict) or 'expected_revision' not in body
                or set(body) - {'expected_revision', 'export_id', 'expected_export_revision'}):
            raise HTTPException(400, 'invalid_skill_fields')
        return await run_in_threadpool(call, service.adopt, identity, **body)

    application.include_router(router)
