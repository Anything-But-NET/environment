import os

import httpx
import jsonschema
import pytest

CORE_BASE_URL = os.getenv("CORE_BASE_URL", "http://localhost:8080")
QUESTION_ENDPOINT = "/api/v1/chat/question"


def _is_service_up(base_url: str) -> bool:
    try:
        httpx.get(base_url, timeout=0.5)
        return True
    except httpx.RequestError:
        return False


class TestCoreContractSchemas:
    """
    Validates Gateway <-> Core request/response contracts directly against
    contracts/openapi.yaml (UserQuestionRequest, UserQuestionResponse, GatewayErrorResponse).
    """

    def test_valid_user_question_request(self, validate_openapi_schema):
        payload = {
            "query_id": "req-123",
            "channel": "teams",
            "user_email": "oleh.pona@company.com",
            "query": "How to get internet compensation?",
        }
        validate_openapi_schema(payload, "UserQuestionRequest")

    @pytest.mark.parametrize(
        "invalid_payload",
        [
            # Missing required query_id
            {"channel": "teams", "user_email": "oleh.pona@company.com", "query": "Hello?"},
            # Invalid channel enum (only slack, teams allowed)
            {"query_id": "req-1", "channel": "telegram", "user_email": "a@b.com", "query": "Hello?"},
            # Empty query (minLength: 1)
            {"query_id": "req-1", "channel": "slack", "user_email": "a@b.com", "query": ""},
        ],
    )
    def test_invalid_user_question_request_rejected(self, validate_openapi_schema, invalid_payload):
        with pytest.raises(jsonschema.ValidationError):
            validate_openapi_schema(invalid_payload, "UserQuestionRequest")

    def test_user_question_response_answered(self, validate_openapi_schema):
        payload = {
            "query_id": "req-123",
            "status": "ANSWERED",
            "reply_text": "To get internet compensation, submit the reimbursement form on SharePoint.",
            "citations": [
                {
                    "title": "IT Compensation Guidelines",
                    "url": "https://company.sharepoint.com/docs/it-comp",
                    "document_id": "doc-456",
                    "chunk_id": "123e4567-e89b-12d3-a456-426614174000",
                    "score": 0.95,
                }
            ],
        }
        validate_openapi_schema(payload, "UserQuestionResponse")

    def test_user_question_response_escalated(self, validate_openapi_schema):
        payload = {
            "query_id": "req-123",
            "status": "ESCALATED_TO_EXPERT",
            "reply_text": "I couldn't find a confident answer. A support ticket was created.",
            "citations": [],
        }
        validate_openapi_schema(payload, "UserQuestionResponse")

    @pytest.mark.parametrize(
        "error_code",
        ["BAD_REQUEST", "UNAUTHORIZED", "SERVICE_UNAVAILABLE", "INTERNAL_ERROR"],
    )
    def test_gateway_error_response(self, validate_openapi_schema, error_code):
        payload = {
            "query_id": "req-123",
            "error_code": error_code,
            "user_message": "Human-friendly error message.",
        }
        validate_openapi_schema(payload, "GatewayErrorResponse")

    def test_invalid_gateway_error_code_rejected(self, validate_openapi_schema):
        invalid_payload = {
            "query_id": "req-123",
            "error_code": "UNKNOWN_CODE",
            "user_message": "Error",
        }
        with pytest.raises(jsonschema.ValidationError):
            validate_openapi_schema(invalid_payload, "GatewayErrorResponse")

    def test_create_escalation_request(self, validate_openapi_schema):
        validate_openapi_schema({"query_id": "req-123"}, "CreateEscalationRequest")
        validate_openapi_schema(
            {
                "query_id": "req-123",
                "metadata": {
                    "channel_id": "C012AB3CD",
                    "message_ts": "1733076000.000100",
                    "slack_user_id": "U012AB3CD",
                },
            },
            "CreateEscalationRequest",
        )
        validate_openapi_schema({"query_id": "req-123", "metadata": None}, "CreateEscalationRequest")

    @pytest.mark.parametrize(
        "invalid_payload",
        [
            {},
            {"query_id": ""},
            {"query_id": "req-123", "metadata": "not-an-object"},
            {"query_id": "req-123", "extra": "not-allowed"},
        ],
    )
    def test_invalid_create_escalation_request_rejected(self, validate_openapi_schema, invalid_payload):
        with pytest.raises(jsonschema.ValidationError):
            validate_openapi_schema(invalid_payload, "CreateEscalationRequest")

    def test_user_escalation_item_contract(self, openapi_spec, validate_openapi_schema):
        get_op = openapi_spec["paths"]["/api/v1/chat/escalations"]["get"]
        param_refs = [p.get("$ref") for p in get_op["parameters"]]
        assert "#/components/parameters/PageParam" in param_refs
        assert "#/components/parameters/SizeParam" in param_refs

        resolved_item = {
            "id": "550e8400-e29b-41d4-a716-446655440000",
            "query_id": "req-123",
            "question_text": "How to get internet compensation?",
            "status": "RESOLVED",
            "resolution_text": "Submit the reimbursement form on SharePoint.",
            "created_at": "2026-11-23T10:15:30Z",
            "updated_at": "2026-11-23T10:25:00Z",
            "resolved_at": "2026-11-23T10:25:00Z",
        }
        pending_item = {
            "id": "550e8400-e29b-41d4-a716-446655440001",
            "query_id": "req-124",
            "question_text": "Where is the VPN guide?",
            "status": "PENDING",
            "resolution_text": None,
            "created_at": "2026-11-23T10:15:30Z",
            "updated_at": "2026-11-23T10:15:30Z",
            "resolved_at": None,
        }
        validate_openapi_schema(resolved_item, "UserEscalationItem")
        validate_openapi_schema(pending_item, "UserEscalationItem")
        validate_openapi_schema(
            {
                "items": [resolved_item, pending_item],
                "page": 0,
                "size": 20,
                "total_elements": 2,
                "total_pages": 1,
            },
            "UserEscalationsPage",
        )

    @pytest.mark.parametrize(
        "status",
        ["PENDING", "IN_PROGRESS", "RESOLVED", "CLOSED", "CANCELLED"],
    )
    def test_escalation_response(self, validate_openapi_schema, status):
        payload = {
            "escalation_id": "550e8400-e29b-41d4-a716-446655440000",
            "query_id": "req-123",
            "status": status,
            "created_at": "2026-11-23T10:15:30Z",
            "updated_at": "2026-11-23T10:20:00Z",
        }
        validate_openapi_schema(payload, "EscalationResponse")
    def test_escalation_endpoint_documents_ttl_expiration_410(self, openapi_spec, validate_openapi_schema):
        post_op = openapi_spec["paths"]["/api/v1/chat/escalations"]["post"]
        assert "410" in post_op["responses"]
        expired_example = post_op["responses"]["410"]["content"]["application/json"]["example"]
        validate_openapi_schema(expired_example, "GatewayErrorResponse")

@pytest.mark.skipif(
    not _is_service_up(CORE_BASE_URL),
    reason=f"Core service is not reachable at {CORE_BASE_URL}",
)
class TestCoreServiceLiveContract:
    """
    Live HTTP contract tests against Core service (POST /api/v1/chat/question).
    Automatically runs when Core service is up on CORE_BASE_URL.
    """

    def test_post_question_returns_valid_contract(self, validate_openapi_schema):
        payload = {
            "query_id": "req-live-001",
            "channel": "teams",
            "user_email": "alice@contoso-mock.onmicrosoft.com",
            "query": "How to get internet compensation?",
        }
        validate_openapi_schema(payload, "UserQuestionRequest")

        response = httpx.post(f"{CORE_BASE_URL}{QUESTION_ENDPOINT}", json=payload, timeout=10.0)
        assert response.status_code == 200
        body = response.json()
        validate_openapi_schema(body, "UserQuestionResponse")
        assert body["query_id"] == payload["query_id"]

    def test_post_empty_question_returns_400_error_contract(self, validate_openapi_schema):
        payload = {
            "query_id": "req-live-400",
            "channel": "slack",
            "user_email": "alice@contoso-mock.onmicrosoft.com",
            "query": "",
        }
        response = httpx.post(f"{CORE_BASE_URL}{QUESTION_ENDPOINT}", json=payload, timeout=5.0)
        assert response.status_code == 400
        body = response.json()
        validate_openapi_schema(body, "GatewayErrorResponse")
        assert body["error_code"] == "BAD_REQUEST"
