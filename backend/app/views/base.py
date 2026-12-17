"""모든 응답 DTO 의 기반. 알 수 없는 필드 금지, 값이 None 인 필드는 직렬화에서 키째 제거한다
(예: 시작 전에는 characterId 키 자체가 없어야 한다)."""
from typing import Any

from pydantic import BaseModel, ConfigDict, model_serializer


class DTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @model_serializer(mode="wrap")
    def _drop_none(self, handler) -> dict[str, Any]:
        data = handler(self)
        return {k: v for k, v in data.items() if v is not None}
