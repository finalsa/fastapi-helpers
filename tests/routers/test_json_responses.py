from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from enum import Enum
from uuid import UUID

import databases
import ormar
import pytest
import sqlalchemy
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from fastapi_helpers import PaginateResult, get_router
from fastapi_helpers.routes._json import dumps


class Record(ormar.Model):
    class Meta:
        metadata = sqlalchemy.MetaData()
        database = databases.Database("sqlite:///:memory:")

    id: int = ormar.Integer(primary_key=True)


class State(Enum):
    READY = "listo"


class PublicRecord(BaseModel):
    id: int
    name: str
    created: datetime
    values: list


class Records:
    async def get(self, model_id):
        return {
            "id": model_id,
            "name": "café ☕",
            "created": datetime(2024, 2, 29, 12, tzinfo=timezone.utc),
            "private": "not for output",
            "values": [
                date(2024, 2, 29), time(12, 30), UUID(int=1), State.READY,
                True, 0, None, {"numbers": [float("nan"), float("inf"), -float("inf")]},
            ],
        }

    async def get_list(self, options):
        page = PaginateResult(
            items_per_page=1, total_objects=1, total_pages=1, actual_page=0,
            data=[],
        )
        page.data = [await self.get(1)]
        return page


@pytest.mark.parametrize("path", ["/1/", "/?paginate=true"])
def test_json_responses(path):
    app = FastAPI()
    router = get_router(Record, Records(), {"X-Test": "ok"}, model_out_type=PublicRecord)
    app.include_router(router.router)
    response = TestClient(app).get(path)
    assert response.status_code == 200
    assert response.headers["X-Test"] == "ok"
    record = (
        '{"id":1,"name":"café ☕","created":"2024-02-29T12:00:00+00:00",'
        '"values":["2024-02-29","12:30:00","00000000-0000-0000-0000-000000000001",'
        '"listo",true,0,null,{"numbers":[null,null,null]}]}'
    )
    if path == "/1/":
        assert response.headers["content-type"] == "application/json"
        assert response.content == record.encode("utf-8")
    else:
        assert response.content == (
            '{"items_per_page":1,"total_objects":1,"total_pages":1,"actual_page":0,'
            '"data":[' + record + ']}'
        ).encode("utf-8")


def test_ip_access():
    from fastapi_helpers.routes.middlewares.IpAccessMiddleware import IpAccessMiddleware

    app = FastAPI()
    app.add_middleware(IpAccessMiddleware, accepted_ips=["192.0.2.1"])

    @app.get("/")
    async def allowed():
        return {"allowed": True}

    client = TestClient(app)
    denied = client.get("/", headers={"x-real-ip": "192.0.2.2"})
    assert denied.status_code == 403
    assert denied.headers["content-type"] == "application/json"
    assert denied.content == b'{"status":"Access denied"}'
    assert client.get("/", headers={"x-real-ip": "192.0.2.1"}).json() == {"allowed": True}


def test_nested_dataclass_excludes_private_fields():
    @dataclass
    class Detail:
        label: str
        _private: str

    assert dumps({"items": (Detail("ok", "hidden"),)}) == b'{"items":[{"label":"ok"}]}'


@pytest.mark.parametrize("value", [object(), b"bytes", {1: "ambiguous", "1": "key"}])
def test_unsupported_values_are_not_stringified(value):
    with pytest.raises(TypeError):
        dumps({"value": value})
