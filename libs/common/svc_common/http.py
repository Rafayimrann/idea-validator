"""Typed JSON calls between services: send a contract model, get a contract model back."""

import httpx
from pydantic import BaseModel


class ServiceError(RuntimeError):
    def __init__(self, service: str, status: int, body: str) -> None:
        super().__init__(f"{service} returned {status}: {body[:500]}")
        self.service = service
        self.status = status


async def post_model[T: BaseModel](
    client: httpx.AsyncClient, url: str, body: BaseModel, out: type[T], service: str = ""
) -> T:
    resp = await client.post(url, content=body.model_dump_json(), headers={"content-type": "application/json"})
    if resp.status_code >= 400:
        raise ServiceError(service or url, resp.status_code, resp.text)
    return out.model_validate_json(resp.content)
