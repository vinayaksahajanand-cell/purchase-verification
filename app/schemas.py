from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, StringConstraints

from app.models import ID_LENGTH

# Printable ASCII without spaces. IDs are stored and compared exactly as sent.
Identifier = Annotated[
    str,
    StringConstraints(min_length=1, max_length=ID_LENGTH, pattern=r"^[!-~]+$"),
]


def _int_to_str(value: Any) -> Any:
    # type() rather than isinstance(): true/false must not become a user ID.
    return str(value) if type(value) is int else value


# The existing backend may use numeric user IDs, so integers are accepted too.
UserId = Annotated[Identifier, BeforeValidator(_int_to_str, json_schema_input_type=str | int)]


class _Request(BaseModel):
    # Subclasses inherit this: a misspelled or extra field is an error.
    model_config = ConfigDict(extra="forbid")


class PurchaseRequest(_Request):
    user_id: UserId
    purchase_id: Identifier
    order_id: Identifier

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {"user_id": "1001", "purchase_id": "PUR_12345", "order_id": "ORD_98765"}
            ]
        },
    )


class VerifyPurchaseRequest(_Request):
    user_id: UserId
    purchase_id: Identifier

    model_config = ConfigDict(
        json_schema_extra={"examples": [{"user_id": "1001", "purchase_id": "PUR_12345"}]},
    )


class AutopayRequest(_Request):
    user_id: UserId
    purchase_id: Identifier
    order_id: Identifier
    autopay_id: Identifier

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "user_id": "1001",
                    "purchase_id": "PUR_12345",
                    "order_id": "ORD_98765",
                    "autopay_id": "AUTO_12345",
                }
            ]
        },
    )


class PurchaseResponse(BaseModel):
    success: bool = True
    message: str
    user_id: str
    purchase_id: str
    order_id: str


class VerifyPurchaseResponse(BaseModel):
    success: bool = True
    verified: bool = True
    purchase_id: str
    order_id: str
    message: str


class AutopayResponse(BaseModel):
    success: bool = True
    message: str
    user_id: str
    purchase_id: str
    order_id: str
    autopay_id: str
    status: str


class ErrorResponse(BaseModel):
    success: bool = False
    error: str
    message: str


class VerifyErrorResponse(ErrorResponse):
    verified: bool = False
