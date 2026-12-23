from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app import service
from app.auth import require_api_key
from app.config import get_settings
from app.db import get_session
from app.errors import ApiError
from app.schemas import (
    AutopayRequest,
    AutopayResponse,
    ErrorResponse,
    PurchaseRequest,
    PurchaseResponse,
    VerifyErrorResponse,
    VerifyPurchaseRequest,
    VerifyPurchaseResponse,
)

VERIFY_PATH = "/api/v1/renewals/verify-purchase"


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    get_settings()  # Fail at startup, not on the first request, if .env is wrong.
    yield


def _errors(
    model: type[ErrorResponse], descriptions: dict[int, str]
) -> dict[int | str, dict[str, Any]]:
    """Swagger entries for the error responses of one endpoint."""
    return {code: {"model": model, "description": text} for code, text in descriptions.items()}


router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_api_key)])


@router.post(
    "/purchases",
    status_code=201,
    response_model=PurchaseResponse,
    summary="Register a Purchase ID and Order ID",
    responses={
        200: {"model": PurchaseResponse, "description": "This exact record was already saved"},
        **_errors(
            ErrorResponse,
            {
                400: "INVALID_REQUEST or INVALID_PURCHASE_ID",
                401: "UNAUTHORIZED",
                409: "DUPLICATE_PURCHASE_ID or DUPLICATE_ORDER_ID",
            },
        ),
    },
)
def register_purchase(
    body: PurchaseRequest, response: Response, session: Session = Depends(get_session)
) -> PurchaseResponse:
    created = service.register_purchase(session, body)
    if not created:
        response.status_code = 200
    return PurchaseResponse(
        message="Purchase saved." if created else "Purchase was already saved.",
        **body.model_dump(),
    )


@router.post(
    "/renewals/verify-purchase",
    response_model=VerifyPurchaseResponse,
    summary="Verify a Purchase ID and get its Order ID (read-only)",
    responses=_errors(
        VerifyErrorResponse,
        {
            400: "INVALID_REQUEST or INVALID_PURCHASE_ID",
            401: "UNAUTHORIZED",
            404: "PURCHASE_RECORD_NOT_FOUND",
            409: "PURCHASE_ID_MISMATCH",
        },
    ),
)
def verify_purchase(
    body: VerifyPurchaseRequest, session: Session = Depends(get_session)
) -> VerifyPurchaseResponse:
    order_id = service.verify_purchase(session, body.user_id, body.purchase_id)
    return VerifyPurchaseResponse(
        purchase_id=body.purchase_id,
        order_id=order_id,
        message="Purchase ID verified successfully.",
    )


@router.post(
    "/autopay/associate",
    response_model=AutopayResponse,
    summary="Save or update the Autopay ID of a purchase",
    responses=_errors(
        ErrorResponse,
        {
            400: "INVALID_REQUEST or INVALID_PURCHASE_ID",
            401: "UNAUTHORIZED",
            404: "PURCHASE_RECORD_NOT_FOUND",
            409: "PURCHASE_ID_MISMATCH, ORDER_ID_MISMATCH or AUTOPAY_ID_IN_USE",
        },
    ),
)
def associate_autopay(
    body: AutopayRequest, session: Session = Depends(get_session)
) -> AutopayResponse:
    outcome, status = service.associate_autopay(session, body)
    messages = {
        "created": "Autopay ID saved.",
        "updated": "Autopay ID updated.",
        "unchanged": "Autopay ID was already saved.",
    }
    return AutopayResponse(message=messages[outcome], status=status, **body.model_dump())


app = FastAPI(
    title="Purchase Verification API",
    version="1.0.0",
    description=(
        "Internal server-to-server API. Only the existing backend should call it, "
        "passing the user_id of the customer it has already authenticated."
    ),
    lifespan=lifespan,
)
app.include_router(router)


def _error_response(request: Request, status_code: int, error: str, message: str) -> JSONResponse:
    content: dict[str, Any] = {"success": False, "error": error, "message": message}
    if request.url.path == VERIFY_PATH and status_code in (404, 409):
        content = {"success": False, "verified": False, "error": error, "message": message}
    return JSONResponse(content, status_code=status_code)


@app.exception_handler(ApiError)
def handle_api_error(request: Request, exc: ApiError) -> JSONResponse:
    return _error_response(request, exc.status_code, exc.error, exc.message)


@app.exception_handler(RequestValidationError)
def handle_invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Report field names only; never echo the submitted values back.
    fields = sorted(
        {e["loc"][1] for e in exc.errors() if len(e["loc"]) > 1 and isinstance(e["loc"][1], str)}
    )
    if fields == ["purchase_id"]:
        return _error_response(
            request, 400, "INVALID_PURCHASE_ID", "A valid Purchase ID is required."
        )
    message = (
        f"Invalid or unexpected field(s): {', '.join(fields)}."
        if fields
        else "The request body must be a JSON object."
    )
    return _error_response(request, 400, "INVALID_REQUEST", message)


def _openapi() -> dict[str, Any]:
    """Swagger docs without FastAPI's default 422: invalid input returns 400 here."""
    if app.openapi_schema is None:
        schema = get_openapi(
            title=app.title,
            version=app.version,
            description=app.description,
            routes=app.routes,
        )
        for path in schema["paths"].values():
            for operation in path.values():
                operation["responses"].pop("422", None)
        for name in ("HTTPValidationError", "ValidationError"):
            schema["components"]["schemas"].pop(name, None)
        app.openapi_schema = schema
    return app.openapi_schema


app.openapi = _openapi
