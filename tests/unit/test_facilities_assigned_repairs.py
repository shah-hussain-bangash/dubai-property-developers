"""Bounded read-only assignment pages and minimal API projection without a unit DB."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI

from apps.api.app.facilities_repair_http import repair_routes
from core.exceptions.errors import ConflictError
from database.repositories.facilities_repairs import (
    AssignedRepair,
    AssignedRepairPage,
    PendingRepairReview,
    PendingRepairReviewPage,
)
from tests.unit.test_facilities_repairs import repairs as repairs


@pytest.mark.parametrize(
    "limit,after", [(0, None), (11, None), (True, None), ("1", None), (1, UUID(int=0))]
)
@pytest.mark.asyncio
async def test_unbounded_or_invalid_assignment_queries_fail_before_storage(repairs, limit, after):
    with pytest.raises(ValueError):
        await repairs.repo.assigned(repairs.worker, limit=limit, after=after)
    repairs.session.scalar.assert_not_awaited()


@pytest.mark.asyncio
async def test_assigned_scan_can_continue_after_ineligible_receipt_without_exposing_notes(repairs):
    c = repairs
    ids = sorted([uuid4() for _ in range(3)])
    rows = [SimpleNamespace(id=id_, incident_id=uuid4()) for id_ in ids]
    c.session.scalars = AsyncMock(return_value=Mock(all=Mock(return_value=rows)))
    view = SimpleNamespace(
        incident_id=rows[1].incident_id,
        current_version=1,
        work_order_id=ids[1],
        latest=None,
        may_submit=True,
    )
    c.repo._workspace_view = AsyncMock(
        side_effect=[ConflictError("No authenticated receipt"), view]
    )
    page = await c.repo.assigned(c.worker, limit=2)
    assert page.next_after == ids[1] and page.items == [
        AssignedRepair(rows[1].incident_id, 1, ids[1], "not_submitted", True)
    ]
    assert c.session.add.call_count == 0 and c.session.flush.await_count == 0
    sql = str(c.session.scalars.call_args.args[0])
    assert (
        "facilities_work_orders.assignee_id" in sql
        and "facilities_work_orders.assignee_membership_version" in sql
    )
    assert "facilities_grants.version = facilities_work_orders.work_grant_version" in sql
    c.session.scalars.return_value = Mock(all=Mock(return_value=[]))
    empty = await c.repo.assigned(c.worker, limit=2, after=page.next_after)
    assert empty.items == [] and empty.next_after is None


@pytest.mark.asyncio
async def test_assigned_get_is_private_default_bounded_and_actor_bound(repairs):
    c = repairs
    page = AssignedRepairPage(
        c.worker.organization_id,
        [AssignedRepair(c.incident, 1, c.order.id, "submitted", False)],
        None,
    )
    c.repo.assigned = AsyncMock(return_value=page)

    async def actor():
        return c.worker

    app = FastAPI()
    app.include_router(repair_routes(store=c.repo, get_actor=actor))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="https://fixture.example.com"
    ) as client:
        response = await client.get("/repairs/assigned")
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        data = response.json()
        assert data["actor_id"] == str(c.worker.user_id) and data["page"]["organization_id"] == str(
            c.worker.organization_id
        )
        assert set(data["page"]["items"][0]) == {
            "incident_id",
            "current_version",
            "work_order_id",
            "repair_state",
            "may_submit",
        }
        c.repo.assigned.assert_awaited_once_with(c.worker, limit=10, after=None)
        after = str(uuid4())
        assert (await client.get("/repairs/assigned?limit=2&after=" + after)).status_code == 200
        c.repo.assigned.assert_awaited_with(c.worker, limit=2, after=UUID(after))
        assert (await client.post("/repairs/assigned")).status_code == 405
        assert (await client.get("/repairs/assigned?limit=1&limit=2")).status_code == 400


@pytest.mark.parametrize(
    "limit,after", [(0, None), (11, None), (True, None), ("1", None), (1, UUID(int=0))]
)
@pytest.mark.asyncio
async def test_pending_review_queries_are_bounded_before_storage(repairs, limit, after):
    with pytest.raises(ValueError):
        await repairs.repo.pending_reviews(repairs.reviewer, limit=limit, after=after)


@pytest.mark.parametrize("state", ["ready", "changed", "unavailable"])
@pytest.mark.asyncio
async def test_pending_reviews_only_project_current_latest_verifiable_records(repairs, state):
    c = repairs
    id_ = uuid4()
    row = SimpleNamespace(id=id_, work_order_id=c.order.id, sequence=1)
    c.session.scalars = AsyncMock(return_value=Mock(all=Mock(return_value=[row])))
    c.session.get = AsyncMock(return_value=SimpleNamespace(incident_id=c.incident))
    view = SimpleNamespace(
        incident_id=c.incident,
        current_version=1,
        work_order_id=c.order.id,
        latest=SimpleNamespace(id=id_ if state == "ready" else uuid4()),
        may_verify=True,
    )
    c.repo._workspace_view = AsyncMock(
        return_value=view,
        side_effect=ConflictError("Not currently verifiable") if state == "unavailable" else None,
    )
    page = await c.repo.pending_reviews(c.reviewer)
    assert page.items == (
        [PendingRepairReview(c.incident, 1, c.order.id, id_, 1)] if state == "ready" else []
    )
    assert page.next_after is None and c.session.add.call_count == 0
    sql = str(c.session.scalars.call_args.args[0])
    assert "NOT (EXISTS" in sql and "facilities_repairs.submitted_by !=" in sql


@pytest.mark.asyncio
async def test_pending_review_get_has_private_minimal_actor_bound_shape(repairs):
    c = repairs
    c.repo.pending_reviews = AsyncMock(
        return_value=PendingRepairReviewPage(
            c.reviewer.organization_id,
            [PendingRepairReview(c.incident, 1, c.order.id, uuid4(), 1)],
            None,
        )
    )

    async def actor():
        return c.reviewer

    app = FastAPI()
    app.include_router(repair_routes(store=c.repo, get_actor=actor))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="https://fixture.example.com"
    ) as client:
        response = await client.get("/repairs/pending-reviews")
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        data = response.json()
        assert data["actor_id"] == str(c.reviewer.user_id)
        assert set(data["page"]["items"][0]) == {
            "incident_id",
            "current_version",
            "work_order_id",
            "submission_id",
            "sequence",
        }
        c.repo.pending_reviews.assert_awaited_once_with(c.reviewer, limit=10, after=None)
        assert (await client.post("/repairs/pending-reviews")).status_code == 405
