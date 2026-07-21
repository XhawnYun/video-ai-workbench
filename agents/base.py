"""Base agent protocol and message bus.

All agents implement this protocol. Agents communicate exclusively
through AgentMessage objects — never through direct module imports.
This enables:
    - Agent hot-swapping (local LLM ↔ cloud API)
    - Parallel agent execution
    - Traceable decision history via message log
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol


# ═══════════════════════════════════════════════════════════════════════════
# Agent Message Protocol
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class AgentMessage:
    """Universal message envelope for inter-agent communication.

    All data flowing between agents uses this format.
    Messages are immutable after creation (frozen=True would be ideal
    but conflicts with mutable metadata dict).

    Attributes:
        source: Originating agent name (e.g. 'discovery', 'creative').
        target: Destination agent name or 'broadcast'.
        intent: Action intent ('query', 'instruct', 'respond', 'publish').
        payload: Structured data payload (dict or dataclass).
        metadata: Extension fields (trace_id, priority, ttl, etc.).
        timestamp: Message creation time.
    """

    source: str
    target: str = "broadcast"
    intent: str = "query"
    payload: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())


# ═══════════════════════════════════════════════════════════════════════════
# Agent Capability Registry
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class AgentCapability:
    """Declares what an agent can do — used for discovery and routing.

    Attributes:
        name: Capability identifier (e.g. 'crawl_douyin', 'generate_script').
        description: Human-readable description.
        input_schema: Expected input fields.
        output_schema: Expected output fields.
    """

    name: str
    description: str = ""
    input_schema: dict[str, str] = field(default_factory=dict)
    output_schema: dict[str, str] = field(default_factory=dict)


# ═══════════════════════════════════════════════════════════════════════════
# Base Agent
# ═══════════════════════════════════════════════════════════════════════════

class BaseAgent(ABC):
    """Abstract base for all agents in the system.

    Subclasses must implement:
        - capabilities: list what this agent can do
        - handle(message): process incoming messages and return response

    Lifecycle:
        1. __init__()        — load config, connect to backends
        2. capabilities()    — register with system
        3. handle(msg)       — main loop entry
        4. shutdown()        — cleanup

    Usage:
        class DiscoveryAgent(BaseAgent):
            @property
            def capabilities(self) -> list[AgentCapability]:
                return [AgentCapability(name="crawl_trends", ...)]

            def handle(self, message: AgentMessage) -> AgentMessage:
                if message.intent == "query":
                    return self._search_hotspots(message.payload)
                ...
    """

    def __init__(self, name: str, config: Any = None) -> None:
        """Initialize agent.

        Args:
            name: Unique agent identifier.
            config: Optional configuration dict/dataclass.
        """
        self.name = name
        self.config = config
        self._message_log: list[AgentMessage] = []

    # ── Abstract interface ──────────────────────────────────────

    @property
    @abstractmethod
    def capabilities(self) -> list[AgentCapability]:
        """Return the list of capabilities this agent provides."""
        ...

    @abstractmethod
    def handle(self, message: AgentMessage) -> AgentMessage:
        """Process an incoming message and return a response.

        Args:
            message: Incoming AgentMessage.

        Returns:
            Response AgentMessage (source=self.name).
        """
        ...

    # ── Concrete helpers ────────────────────────────────────────

    def respond(
        self,
        target: str,
        intent: str = "respond",
        payload: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> AgentMessage:
        """Create a response message from this agent.

        Args:
            target: Destination agent name.
            intent: Response intent.
            payload: Response data.
            metadata: Extra metadata.

        Returns:
            AgentMessage with source=self.name.
        """
        msg = AgentMessage(
            source=self.name,
            target=target,
            intent=intent,
            payload=payload or {},
            metadata=metadata or {},
        )
        self._message_log.append(msg)
        return msg

    def log_message(self, msg: AgentMessage) -> None:
        """Record a message in the agent's log."""
        self._message_log.append(msg)

    @property
    def message_history(self) -> list[AgentMessage]:
        """Return the full message log for this agent."""
        return self._message_log

    def shutdown(self) -> None:
        """Cleanup resources. Override in subclasses if needed."""
        pass
