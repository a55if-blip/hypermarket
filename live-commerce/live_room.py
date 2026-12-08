"""Live commerce room state: sellers stream, buyers watch, platform owns it.

Pure stdlib state machine with an append-only per-room event log. No media,
payments or persistence here; the event contract is what a transport (SSE /
WebSocket) and a store would consume later. See
docs/superpowers/specs/2026-12-07-live-commerce-streaming-design.md.
"""
from __future__ import annotations

from dataclasses import dataclass, field

ROLE_PLATFORM = "platform_owner"
ROLE_SELLER = "seller"
ROLE_BUYER = "buyer"

ROOM_SCHEDULED = "scheduled"
ROOM_LIVE = "live"
ROOM_ENDED = "ended"
ROOM_CANCELLED = "cancelled"
TERMINAL_STATUSES = frozenset({ROOM_ENDED, ROOM_CANCELLED})

MAX_CHAT_CHARS = 500


class LiveRoomError(ValueError):
    """A rejected live-commerce action; the message says why."""


@dataclass(frozen=True)
class ProductPin:
    listing_id: str
    unit_price_minor: int | None  # None means "not listed" and is never invented
    pinned_at_seq: int


def create_room(*, room_id: str, seller_id: str, title: str,
                actor_id: str, role: str) -> LiveRoom:
    """Open a scheduled room. The platform creates rooms; a seller only its own."""
    if not room_id.strip() or not seller_id.strip() or not title.strip():
        raise LiveRoomError("room_id, seller_id and title are required")
    if role != ROLE_PLATFORM and not (role == ROLE_SELLER and actor_id == seller_id):
        raise LiveRoomError(f"{actor_id} ({role}) cannot create a room for {seller_id}")
    return LiveRoom(room_id=room_id.strip(), seller_id=seller_id.strip(), title=title.strip())


@dataclass
class LiveRoom:
    room_id: str
    seller_id: str
    title: str
    status: str = ROOM_SCHEDULED
    seq: int = 0
    pins: tuple[ProductPin, ...] = ()
    banned: frozenset[str] = frozenset()
    events: list[dict] = field(default_factory=list)

    # -- helpers ---------------------------------------------------------
    def _require_room_open(self) -> None:
        if self.status in TERMINAL_STATUSES:
            raise LiveRoomError(f"room is {self.status}; it cannot be reopened")

    def _require_host(self, actor_id: str, role: str) -> None:
        """Host control: the platform owner, or the seller that owns the room."""
        if role == ROLE_PLATFORM:
            return
        if role == ROLE_SELLER and actor_id == self.seller_id:
            return
        raise LiveRoomError(
            f"{actor_id} ({role}) cannot control room {self.room_id}"
        )

    def _emit(self, event_type: str, actor_id: str, payload: dict | None = None) -> dict:
        self.seq += 1
        event = {"seq": self.seq, "type": event_type, "actor_id": actor_id,
                 "room_id": self.room_id, "payload": payload or {}}
        self.events.append(event)
        return event

    def pin(self, listing_id: str) -> ProductPin | None:
        return next((p for p in self.pins if p.listing_id == listing_id), None)

    # -- commands --------------------------------------------------------
    def start_stream(self, actor_id: str, role: str) -> dict:
        self._require_room_open()
        self._require_host(actor_id, role)
        if self.status != ROOM_SCHEDULED:
            raise LiveRoomError(f"cannot start a stream from {self.status}")
        self.status = ROOM_LIVE
        return self._emit("stream.started", actor_id)

    def end_stream(self, actor_id: str, role: str) -> dict:
        self._require_room_open()
        self._require_host(actor_id, role)
        if self.status != ROOM_LIVE:
            raise LiveRoomError(f"cannot end a stream from {self.status}")
        self.status = ROOM_ENDED
        return self._emit("stream.ended", actor_id)

    def cancel(self, actor_id: str, role: str) -> dict:
        if role != ROLE_PLATFORM:
            raise LiveRoomError("only the platform owner can cancel a room")
        if self.status != ROOM_SCHEDULED:
            raise LiveRoomError(f"cannot cancel a room from {self.status}")
        self.status = ROOM_CANCELLED
        return self._emit("room.cancelled", actor_id)

    def pin_product(self, actor_id: str, role: str, listing_id: str,
                    unit_price_minor: int | None) -> dict:
        self._require_room_open()
        self._require_host(actor_id, role)
        if self.status != ROOM_LIVE:
            raise LiveRoomError("products can only be pinned while live")
        if not listing_id or not listing_id.strip():
            raise LiveRoomError("listing_id is required")
        if unit_price_minor is not None and unit_price_minor <= 0:
            raise LiveRoomError("a pinned price must be positive or None")
        if self.pin(listing_id):
            raise LiveRoomError(f"{listing_id} is already pinned")
        self.pins = self.pins + (ProductPin(listing_id, unit_price_minor, self.seq + 1),)
        return self._emit("product.pinned", actor_id,
                          {"listing_id": listing_id, "unit_price_minor": unit_price_minor})

    def unpin_product(self, actor_id: str, role: str, listing_id: str) -> dict:
        self._require_room_open()
        self._require_host(actor_id, role)
        if not self.pin(listing_id):
            raise LiveRoomError(f"{listing_id} is not pinned")
        self.pins = tuple(p for p in self.pins if p.listing_id != listing_id)
        return self._emit("product.unpinned", actor_id, {"listing_id": listing_id})

    def join(self, viewer_id: str) -> dict:
        self._require_room_open()
        if viewer_id in self.banned:
            raise LiveRoomError(f"{viewer_id} is banned from room {self.room_id}")
        return self._emit("viewer.joined", viewer_id)

    def post_chat(self, actor_id: str, text: str) -> dict:
        self._require_room_open()
        if actor_id in self.banned:
            raise LiveRoomError(f"{actor_id} is banned from room {self.room_id}")
        text = (text or "").strip()
        if not text:
            raise LiveRoomError("chat text is required")
        if len(text) > MAX_CHAT_CHARS:
            raise LiveRoomError(f"chat text exceeds {MAX_CHAT_CHARS} characters")
        return self._emit("chat.posted", actor_id, {"text": text})

    def ban_viewer(self, actor_id: str, role: str, viewer_id: str) -> dict:
        self._require_room_open()
        if role not in (ROLE_PLATFORM, ROLE_SELLER) or (
            role == ROLE_SELLER and actor_id != self.seller_id
        ):
            raise LiveRoomError("only the platform owner or the host seller can ban")
        if viewer_id == self.seller_id:
            raise LiveRoomError("cannot ban the host seller")
        self.banned = self.banned | {viewer_id}
        return self._emit("viewer.banned", actor_id, {"viewer_id": viewer_id})

    def purchase_intent(self, buyer_id: str, listing_id: str, qty: int) -> dict:
        self._require_room_open()
        if self.status != ROOM_LIVE:
            raise LiveRoomError("purchase intent requires a live stream")
        if buyer_id in self.banned:
            raise LiveRoomError(f"{buyer_id} is banned from room {self.room_id}")
        if not isinstance(qty, int) or isinstance(qty, bool) or qty <= 0:
            raise LiveRoomError("qty must be a positive integer")
        pin = self.pin(listing_id)
        if pin is None:
            raise LiveRoomError(f"{listing_id} is not pinned in this room")
        intent = {"listing_id": listing_id, "qty": qty,
                  "unit_price_minor": pin.unit_price_minor,
                  "amount_minor": None if pin.unit_price_minor is None
                  else pin.unit_price_minor * qty}
        self._emit("purchase.intent", buyer_id, intent)
        return intent

    # -- read side -------------------------------------------------------
    def events_since(self, seq: int) -> list[dict]:
        """Replay feed for SSE/WebSocket: events with seq > the last seen seq."""
        return [event for event in self.events if event["seq"] > seq]
