use admin_backend::escrow_state as state;
use admin_backend::escrow_store as store;

const STATUSES: [&str; 7] = [
    "pending_acceptance",
    "accepted",
    "disputed",
    "checker_approved",
    "instruction_sent",
    "settled",
    "refunded",
];

#[test]
fn pure_step_matches_sqlite_graph_for_every_pair() {
    for from in STATUSES {
        for to in STATUSES {
            let pure = state::step(from, to, false).is_some();
            let sqlite = store::allowed(from, to);
            assert_eq!(
                pure, sqlite,
                "divergence at {from} -> {to}: pure={pure} sqlite={sqlite}"
            );
        }
    }
}

#[test]
fn caller_cannot_stage_jump_to_settled() {
    // The design-doc snippet trusted the caller's expected mask; ours does not.
    assert_eq!(state::step("accepted", "settled", false), None);
    assert_eq!(state::step("pending_acceptance", "settled", false), None);
    assert_eq!(state::step("pending_acceptance", "instruction_sent", false), None);
}

#[test]
fn same_actor_checker_is_rejected() {
    assert_eq!(state::step("accepted", "checker_approved", true), None);
    assert_eq!(state::step("accepted", "checker_approved", false), Some(0b0011));
}

#[test]
fn masks_accumulate_forward_and_disputed_is_orthogonal() {
    assert_eq!(state::mask_of("pending_acceptance"), Some(0));
    assert_eq!(state::mask_of("accepted"), Some(0b0001));
    assert_eq!(state::mask_of("checker_approved"), Some(0b0011));
    assert_eq!(state::mask_of("instruction_sent"), Some(0b0111));
    assert_eq!(state::mask_of("settled"), Some(0b1111));
    let disputed = state::mask_of("disputed").expect("disputed mask");
    assert_eq!(disputed & state::MASK_4BIT, 0b0001, "same stage as accepted");
    assert_ne!(disputed & state::FLAG_DISPUTED, 0, "flag lives outside 0x0F");
    let refunded = state::mask_of("refunded").expect("refunded mask");
    assert_eq!(
        refunded & state::MASK_4BIT,
        0b0001,
        "refund keeps accepted stage"
    );
    assert_ne!(
        refunded & state::FLAG_REFUNDED,
        0,
        "refund flag set outside 0x0F"
    );
    assert!(state::mask_of("released").is_none(), "no released state exists");
}

#[test]
fn refund_resolves_from_dispute_and_is_terminal() {
    // Slice-1 scope: disputed -> refunded (terminal refund outcome).
    assert_eq!(
        state::step("disputed", "refunded", false),
        Some(0b0001 | state::FLAG_DISPUTED | state::FLAG_REFUNDED)
    );
    // Refund is only reachable from dispute context in this slice.
    assert_eq!(state::step("accepted", "refunded", false), None);
    assert_eq!(state::step("pending_acceptance", "refunded", false), None);
    // refunded is terminal: no forward edge out.
    for to in [
        "pending_acceptance",
        "accepted",
        "disputed",
        "checker_approved",
        "instruction_sent",
        "settled",
        "refunded",
    ] {
        assert_eq!(
            state::step("refunded", to, false),
            None,
            "refunded -> {to} must be rejected"
        );
    }
}

#[test]
fn scan_topics_never_route_to_release() {
    assert_eq!(state::route_release_intent("scan.delivered"), None);
    assert_eq!(state::route_release_intent("scan.picked_up"), None);
    assert_eq!(
        state::route_release_intent("escrow.intent.accept"),
        Some("release.accept")
    );
    assert_eq!(state::route_release_intent("escrow.settle.instruct"), Some("release.instruct"));
    assert_eq!(state::route_release_intent("unknown.topic"), None);
}
