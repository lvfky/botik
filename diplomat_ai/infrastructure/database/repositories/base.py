from typing import Generic, TypeVar

from sqlalchemy.ext.asyncio import AsyncSession

from diplomat_ai.infrastructure.database.models import Base

ModelT = TypeVar("ModelT", bound=Base)


class BaseRepository(Generic[ModelT]):
    """Base class providing a session reference for all repositories."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
