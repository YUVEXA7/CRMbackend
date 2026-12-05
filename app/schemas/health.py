from pydantic import BaseModel


class LiveStatus(BaseModel):
    status: str = "alive"
    service: str
    version: str
    environment: str


class ReadyStatus(BaseModel):
    status: str
    database: str
