"""Agent-to-agent messages and the bus that carries them.

Every message has: sender, recipient, task_id, message_type, payload, evidence (ids), timestamp, confidence.
The bus refuses messages between unknown agents, caps the total per investigation, and stops ping-pong loops
(the same sender → recipient → type repeated too often). Every message is kept for the audit trail.
"""

import secrets
from collections import Counter
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class MessageType(StrEnum):
    TASK = "task"  # supervisor → specialist: investigate this
    FINDING = "finding"  # specialist → supervisor: what I found
    REQUEST_INFO = "request_info"  # agent → agent: need more evidence
    RESULT = "result"  # final output of a step (RCA, plan, validation)
    ERROR = "error"
    CANCEL = "cancel"


class AgentMessage(BaseModel):
    sender: str
    recipient: str
    task_id: str = Field(default_factory=lambda: f"T-{secrets.token_hex(4)}")
    message_type: MessageType
    payload: dict[str, Any] = Field(default_factory=dict)
    evidence: list[str] = Field(default_factory=list)  # evidence ids
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    confidence: float | None = Field(default=None, ge=0, le=1)


class BusLimitError(Exception):
    """A message limit was reached: the investigation must stop or escalate, not keep talking."""


class MessageBus:
    def __init__(self, agents: set[str], max_messages: int = 200, max_repeats: int = 6) -> None:
        self.agents = agents
        self.max_messages = max_messages
        self.max_repeats = max_repeats
        self.log: list[AgentMessage] = []
        self._pairs: Counter[tuple[str, str, str]] = Counter()
        self.cancelled = False

    def send(self, message: AgentMessage) -> AgentMessage:
        if self.cancelled and message.message_type is not MessageType.CANCEL:
            raise BusLimitError("Investigation cancelled")
        for who in (message.sender, message.recipient):
            if who not in self.agents:
                raise BusLimitError(f"Unknown agent {who!r}")
        if len(self.log) >= self.max_messages:
            raise BusLimitError(f"More than {self.max_messages} agent messages in one investigation")
        key = (message.sender, message.recipient, message.message_type.value)
        self._pairs[key] += 1
        if self._pairs[key] > self.max_repeats:
            raise BusLimitError(
                f"Loop stopped: {message.sender} → {message.recipient} ({message.message_type}) repeated"
            )
        self.log.append(message)
        if message.message_type is MessageType.CANCEL:
            self.cancelled = True
        return message
