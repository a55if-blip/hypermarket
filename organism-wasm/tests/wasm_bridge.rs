use organism_wasm::{
    PartnerDashboardBridge, TELEMETRY_SLOTS, WasmOrganismBridge, default_spring_response,
    momentum_projection, rubber_band_offset,
};

#[test]
fn wasm_exposes_spring_motion_helpers() {
    assert_eq!(default_spring_response(), 0.4);

    let forward = momentum_projection(0.0, 1000.0, 0.998);
    let backward = momentum_projection(0.0, -1000.0, 0.998);
    assert!(forward > 0.0 && forward.is_finite());
    assert!((forward + backward).abs() < 1e-9);
    assert_eq!(momentum_projection(0.0, 1000.0, f64::NAN), 0.0);

    assert!(rubber_band_offset(10.0, 100.0, 0.55) < 10.0);
    assert_eq!(rubber_band_offset(10.0, 0.0, 0.55), 0.0);
}

#[test]
fn bridge_exposes_aligned_10_slot_finite_telemetry() {
    let mut bridge = WasmOrganismBridge::new(1000.0, 800.0).expect("valid viewport");
    bridge.on_pointer_move(640.0, 320.0);
    bridge.on_scroll(120.0);

    let ptr = bridge.tick_ptr(0.016, 16.0, 900.0);
    assert_ne!(ptr, 0);
    assert_eq!(ptr % std::mem::align_of::<f64>(), 0);

    let slots = bridge.telemetry_slice();
    assert_eq!(slots.len(), TELEMETRY_SLOTS);
    for (idx, val) in slots.iter().enumerate() {
        assert!(val.is_finite(), "slot {idx} was not finite: {val}");
    }

    assert!(bridge.spring_energy().is_finite());
    assert!(bridge.last_heal_code() <= 5);
    assert!(bridge.layout_state_code() <= 3);
}

#[test]
fn bridge_handles_invalid_inputs_and_reset_without_panicking() {
    let mut bridge = WasmOrganismBridge::new(1200.0, 900.0).expect("valid viewport");
    bridge.on_pointer_move(f64::NAN, f64::INFINITY);
    bridge.on_scroll(f64::NAN);
    let _ptr = bridge.tick_ptr(f64::NAN, f64::INFINITY, f64::NAN);

    for val in bridge.telemetry_slice() {
        assert!(val.is_finite());
    }

    bridge.set_reduced_motion(true);
    bridge.set_user_pause(true);
    bridge.clear_profile();
    assert_eq!(bridge.last_heal_code(), 5);
    assert!(bridge.telemetry_slice()[8] >= 1.0);
}

#[test]
fn partner_dashboard_bridge_tracks_atolls_and_unlisted_prices() {
    let mut dash = PartnerDashboardBridge::new();
    dash.add_property(1, "K", 3.94, 73.49, 5, 1, 1800.0, 0)
        .expect("valid");
    dash.add_property(2, "AA", 4.26, 72.99, 0, 4, f64::NAN, 1)
        .expect("valid");

    assert_eq!(dash.total_properties(), 2);
    assert_eq!(dash.active_properties(), 1);
    assert_eq!(dash.total_listed_offers(), 5);
    assert_eq!(dash.total_unlisted_offers(), 5);
    assert_eq!(dash.mean_listed_mvr(), 1800.0);

    dash.select_atoll("AA");
    assert_eq!(dash.selected_atoll_properties(), 1);
    assert!(dash.mean_listed_mvr().is_nan());

    let x = dash
        .project_x(73.49, 3.94, 72.6, 73.8, 3.2, 5.0, 600.0, 400.0, 24.0)
        .expect("valid");
    let y = dash
        .project_y(73.49, 3.94, 72.6, 73.8, 3.2, 5.0, 600.0, 400.0, 24.0)
        .expect("valid");
    assert!(x.is_finite() && y.is_finite());
}
