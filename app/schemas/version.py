from pydantic import BaseModel


class VersionResponse(BaseModel):
    service: str
    version: str
    environment: str
    api_version: str
