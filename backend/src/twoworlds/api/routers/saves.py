import logging
from time import perf_counter

from fastapi import APIRouter, Depends, Request, Response
from fastapi.routing import APIRoute

from twoworlds.api.auth import Authenticated, current_identity
from twoworlds.api.schemas.saves import CreateSave, ReplaySave
from twoworlds.api.schemas.commands import SubmitCommand
from twoworlds.application.commands import RequestId, ReceiptFound, ReceiptMissing
from twoworlds.application.identity import IdentityError
from twoworlds.application.saves import (
    CommandResponse,
    SaveSnapshot,
    SaveSummary,
    VoiceStatus,
)
from twoworlds.content.schema import ScriptMetadata

logger = logging.getLogger("uvicorn.error")
_TIMED_ROUTES = {"/api/scripts", "/api/saves/{save_id}/commands"}


class TimedSaveRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()
        if self.path not in _TIMED_ROUTES:
            return handler

        async def timed(request):
            start = perf_counter()
            try:
                return await handler(request)
            finally:
                # Only the declared template and duration are written to logs.
                logger.info(
                    "API latency route=%s elapsed_ms=%.2f",
                    self.path,
                    (perf_counter() - start) * 1000,
                )

        return timed


router = APIRouter(route_class=TimedSaveRoute)


@router.get("/api/scripts", response_model=list[ScriptMetadata])
def scripts(request: Request):
    return request.app.state.save_service.catalog()


@router.post("/api/saves", response_model=SaveSnapshot)
def create_save(
    body: CreateSave,
    request: Request,
    identity: Authenticated = Depends(current_identity),
):
    return request.app.state.save_service.create_save(
        identity.account.id,
        body.pair_id,
        body.script_id,
        body.script_version,
    )


@router.get("/api/saves", response_model=list[SaveSummary])
def list_saves(
    request: Request,
    pair_id: str | None = None,
    identity: Authenticated = Depends(current_identity),
):
    return request.app.state.save_service.list_saves(identity.account.id, pair_id)


@router.post("/api/saves/{save_id}/replay", response_model=SaveSnapshot)
def replay_save(
    save_id: str,
    body: ReplaySave,
    request: Request,
    identity: Authenticated = Depends(current_identity),
):
    return request.app.state.save_service.replay(
        identity.account.id, save_id, body.script_version
    )


@router.get("/api/saves/{save_id}", response_model=SaveSnapshot)
def read_save(
    save_id: str, request: Request, identity: Authenticated = Depends(current_identity)
):
    return request.app.state.save_service.read_save(identity.account.id, save_id)


@router.get("/api/saves/{save_id}/media/{asset_id}")
def read_media(
    save_id: str,
    asset_id: str,
    request: Request,
    identity: Authenticated = Depends(current_identity),
):
    content = request.app.state.save_service.read_media(
        identity.account.id, save_id, asset_id
    )
    # Range/conditional headers do not bypass authorization or create cached 304s.
    return Response(
        content.body,
        media_type=content.content_type,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.post("/api/saves/{save_id}/commands", response_model=CommandResponse)
def submit_command(
    save_id: str,
    body: SubmitCommand,
    request: Request,
    identity: Authenticated = Depends(current_identity),
):
    def reauthorize():
        account = request.app.state.identity_service.authenticate(identity.token)
        if account.id != identity.account.id:
            raise IdentityError("UNAUTHENTICATED")
        return account

    return request.app.state.save_service.submit_command(
        identity.account.id, save_id, body, reauthorize=reauthorize
    )


@router.get("/api/saves/{save_id}/voice", response_model=VoiceStatus)
def voice_status(
    save_id: str, request: Request, identity: Authenticated = Depends(current_identity)
):
    return request.app.state.save_service.voice_status(identity.account.id, save_id)


@router.get(
    "/api/saves/{save_id}/receipts/{request_id}",
    response_model=ReceiptFound | ReceiptMissing,
)
def get_receipt(
    save_id: str,
    request_id: RequestId,
    request: Request,
    identity: Authenticated = Depends(current_identity),
):
    return request.app.state.save_service.get_receipt(
        identity.account.id, save_id, request_id
    )
