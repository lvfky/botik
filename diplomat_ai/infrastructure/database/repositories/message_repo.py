import uuid

from sqlalchemy import select

from diplomat_ai.infrastructure.database.models import Message, MessageRole
from diplomat_ai.infrastructure.database.repositories.base import BaseRepository


class MessageRepository(BaseRepository[Message]):
    """CRUD operations for the messages table."""

    async def create(
        self,
        dialog_id: uuid.UUID,
        role: MessageRole,
        content: str,
        turn_number: int,
    ) -> Message:
        message = Message(
            id=uuid.uuid4(),
            dialog_id=dialog_id,
            role=role,
            content=content,
            turn_number=turn_number,
        )
        self._session.add(message)
        await self._session.flush()
        return message

    async def get_dialog_messages(self, dialog_id: uuid.UUID) -> list[Message]:
        """Return all messages for a dialog ordered by turn_number."""
        result = await self._session.execute(
            select(Message)
            .where(Message.dialog_id == dialog_id)
            .order_by(Message.turn_number)
        )
        return list(result.scalars().all())

    async def get_last_turn_number(self, dialog_id: uuid.UUID) -> int:
        """Return the highest turn_number in a dialog, or 0 if no messages yet."""
        messages = await self.get_dialog_messages(dialog_id)
        if not messages:
            return 0
        return max(m.turn_number for m in messages)
