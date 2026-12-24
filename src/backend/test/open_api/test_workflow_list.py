"""Isolated HTTP contract tests for the v2 workflow catalog adapter.

Execute the production endpoint AST with real FastAPI, response schemas and
scope decorators, stubbing only the operator/service boundary. This avoids
importing workflow workers and model providers. Authentication and tenant/use
filtering remain covered by the shared OpenAPI and workflow service suites.

Minimal run: pytest --confcutdir=test/open_api test/open_api/test_workflow_list.py
"""

import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import APIRouter, FastAPI, HTTPException, Query
from httpx import ASGITransport, AsyncClient

from bisheng.common.schemas.api import PageInfiniteCursorData, UnifiedResponseModel, resp_200
from bisheng.open_api.domain.scopes import OPEN_API_SCOPES, get_open_api_scope_marker, open_api_scope
from bisheng.open_endpoints.domain.schemas.workflow import OpenWorkflowListItem


@pytest.fixture
async def catalog():
    path = Path(__file__).resolve().parents[2] / "bisheng/open_endpoints/api/endpoints/workflow.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    endpoint = next(
        node for node in tree.body if isinstance(node, ast.AsyncFunctionDef) and node.name == "list_workflows"
    )
    router = APIRouter(prefix="/workflow")
    operator = SimpleNamespace(user_id=12, tenant_id=9)
    listing = AsyncMock(return_value=PageInfiniteCursorData(data=[], page_size=100, has_more=False))
    namespace = {
        "router": router,
        "Query": Query,
        "UnifiedResponseModel": UnifiedResponseModel,
        "PageInfiniteCursorData": PageInfiniteCursorData,
        "OpenWorkflowListItem": OpenWorkflowListItem,
        "open_api_scope": open_api_scope,
        "get_open_api_operator_async": AsyncMock(return_value=operator),
        "WorkFlowService": SimpleNamespace(get_all_flows_envelope=listing),
        "resp_200": resp_200,
    }
    exec(compile(ast.Module(body=[endpoint], type_ignores=[]), str(path), "exec"), namespace)
    app = FastAPI()
    app.include_router(router, prefix="/api/v2")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield SimpleNamespace(client=client, listing=listing, operator=operator, router=router)


async def test_empty_catalog_and_default_use_query(catalog):
    response = await catalog.client.get("/api/v2/workflow/list")
    assert response.status_code == 200
    assert response.json() == {
        "status_code": 200,
        "status_message": "SUCCESS",
        "data": {"data": [], "page_size": 100, "has_more": False, "next_cursor": None},
    }
    catalog.listing.assert_awaited_once_with(
        user=catalog.operator,
        name=None,
        status=None,
        tag_id=None,
        flow_type=10,
        cursor=None,
        page_size=100,
        managed=False,
        action="use",
    )


@pytest.mark.parametrize("status", [1, 2])
async def test_filters_and_opaque_cursor_pass_through(catalog, status):
    token = "opaque+/token=="
    response = await catalog.client.get(
        "/api/v2/workflow/list",
        params={
            "name": "资料分析",
            "tag_id": 7,
            "status": status,
            "page_size": 1,
            "cursor": token,
            "managed": "true",
            "action": "edit",
            "flow_type": 5,
        },
    )
    assert response.status_code == 200
    catalog.listing.assert_awaited_once_with(
        user=catalog.operator,
        name="资料分析",
        status=status,
        tag_id=7,
        flow_type=10,
        cursor=token,
        page_size=1,
        managed=False,
        action="use",
    )


async def test_pages_preserve_cursor_and_expose_only_catalog_fields(catalog):
    workflow_id = "22222222222242228222222222222222"
    item = {
        "id": workflow_id,
        "name": "分析",
        "status": 2,
        "flow_type": 10,
        "description": "文本分析",
        "data": {"secret": "private-node-settings"},
        "write": True,
    }
    catalog.listing.side_effect = [
        PageInfiniteCursorData(data=[item], page_size=1, has_more=True, next_cursor="next-token"),
        PageInfiniteCursorData(data=[{**item, "id": "3" * 32, "status": 1}], page_size=1, has_more=False),
    ]
    first = (await catalog.client.get("/api/v2/workflow/list", params={"page_size": 1})).json()["data"]
    assert first == {
        "data": [{key: item[key] for key in ("id", "name", "status", "flow_type", "description")}],
        "page_size": 1,
        "has_more": True,
        "next_cursor": "next-token",
    }
    second = (
        await catalog.client.get(
            "/api/v2/workflow/list",
            params={"page_size": 1, "cursor": first["next_cursor"]},
        )
    ).json()["data"]
    assert catalog.listing.await_args.kwargs["cursor"] == "next-token"
    assert second["data"][0]["status"] == 1
    assert second["has_more"] is False and second["next_cursor"] is None
    assert first["data"][0]["id"] != second["data"][0]["id"]


@pytest.mark.parametrize(
    "params",
    [
        {"name": "a" * 101},
        {"page_size": 0},
        {"page_size": -1},
        {"page_size": 101},
        {"page_size": "invalid"},
        {"status": 0},
        {"status": 3},
        {"status": "invalid"},
        {"tag_id": "invalid"},
    ],
)
async def test_invalid_query_never_reaches_service(catalog, params):
    response = await catalog.client.get("/api/v2/workflow/list", params=params)
    # Bare FastAPI uses 422; the application's shared v2 handler maps it to 400.
    assert response.status_code == 422
    catalog.listing.assert_not_awaited()


@pytest.mark.parametrize("status_code", [400, 401, 403, 503])
async def test_service_failures_are_not_empty_success(catalog, status_code):
    catalog.listing.side_effect = HTTPException(status_code=status_code, detail="catalog unavailable")
    response = await catalog.client.get("/api/v2/workflow/list", params={"cursor": "invalid"})
    assert response.status_code == status_code
    assert response.json() == {"detail": "catalog unavailable"}


async def test_route_and_scope_registry_match(catalog):
    route = next(route for route in catalog.router.routes if route.path == "/workflow/list")
    marker = get_open_api_scope_marker(route.endpoint)
    assert marker.scope == "workflow:read"
    assert marker.modes == {"S", "D"} and marker.session is False
    scope = next(scope for scope in OPEN_API_SCOPES if scope.code == marker.scope)
    assert ("GET", "/api/v2/workflow/list") in scope.endpoints
