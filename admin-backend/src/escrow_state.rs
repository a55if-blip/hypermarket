//! Pure 4-bit escrow state encoding — no I/O, no heap allocation in the
//! transition path. Mirrors `escrow_store`'s SQLite graph exactly: both gate
//! on `escrow_store::allowed`, so the lock-free view can never diverge from
//! the durable one. The `expected_4bit`-caller pattern from the design doc is
//! rejected here on purpose: the graph check runs inside `step`, so a caller
//! cannot jump `accepted -> settled` by supplying its own expected mask.

/// Accumulating stage bits (design doc Layer 2).
pub const BIT_ACCEPTED: u8 = 0b0001;
pub const BIT_CHECKER: u8 = 0b0010;
pub const BIT_INSTRUCT: u8 = 0b0100;
pub const BIT_SETTLED: u8 = 0b1000;
/// Orthogonal flag outside the 4-bit mask: disputed is not a stage.
pub const FLAG_DISPUTED: u8 = 0b0001_0000;
pub const FLAG_REFUNDED: u8 = 0b0010_0000;
pub const MASK_4BIT: u8 = 0x0F;

use crate::escrow_store as store;

/// Durable status -> bit mask. `disputed` = stage-1 bit + orthogonal flag.
/// `refunded` is a terminal dispute resolution (orthogonal flag) from disputed context.
pub fn mask_of(status: &str) -> Option<u8> {
    match status {
        "pending_acceptance" => Some(0),
        "accepted" => Some(BIT_ACCEPTED),
        "disputed" => Some(BIT_ACCEPTED | FLAG_DISPUTED),
        "checker_approved" => Some(BIT_ACCEPTED | BIT_CHECKER),
        "instruction_sent" => Some(BIT_ACCEPTED | BIT_CHECKER | BIT_INSTRUCT),
        "settled" => Some(BIT_ACCEPTED | BIT_CHECKER | BIT_INSTRUCT | BIT_SETTLED),
        "refunded" => Some(BIT_ACCEPTED | FLAG_DISPUTED | FLAG_REFUNDED),
        _ => None,
    }
}

/// One forward transition. Returns the new mask, or `None` for an unknown
/// status, an edge outside the graph, or a same-actor checker approval (A8).
#[inline]
pub fn step(from_status: &str, to_status: &str, same_actor: bool) -> Option<u8> {
    mask_of(from_status)?;
    let to = mask_of(to_status)?;
    if !store::allowed(from_status, to_status) {
        return None;
    }
    if to_status == "checker_approved" && same_actor {
        return None; // A8 / FR-011
    }
    if to_status == "refunded" && from_status != "disputed" {
        return None; // slice-1: refund only from dispute resolution context
    }
    Some(to)
}

/// A7 invariant at the routing boundary: physical scan topics never map to
/// a release intent, whatever the caller hopes.
pub fn route_release_intent(topic: &str) -> Option<&'static str> {
    if topic.starts_with("scan.") {
        return None;
    }
    match topic {
        "escrow.intent.accept" => Some("release.accept"),
        "escrow.intent.dispute" => Some("release.dispute"),
        "escrow.intent.refund" => Some("release.refund"),
        "escrow.checker.approve" => Some("release.checker_approve"),
        "escrow.settle.instruct" => Some("release.instruct"),
        _ => None,
    }
}
