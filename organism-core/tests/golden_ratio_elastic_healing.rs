use organism_core::healer::{HealingEvent, HealingReport, heal_organism};
use organism_core::orchestrator::OrganismGuide;
use organism_core::phi::{COMPLEMENT, INV_PHI, PHI, PhiLayoutState, compute_phi_split};
use organism_core::spring::{ElasticSpring, MAX_SPEED};

#[test]
fn test_elasticity_bounded() {
    let mut s = ElasticSpring::new(0.0, 100.0, 14.0);
    s.apply_neural_tuning(f64::NAN, f64::INFINITY);
    s.impulse(f64::NAN);
    s.impulse(1e300);
    for _ in 0..10_000 {
        s.step(0.05);
        assert!(s.position.is_finite());
        assert!(s.velocity.is_finite());
        assert!(s.velocity.abs() <= MAX_SPEED);
    }
}

#[test]
fn test_non_finite_and_extreme_inputs_safe() {
    let mut g = OrganismGuide::new(1000.0, 800.0).expect("valid viewport");
    g.on_pointer_move(f64::NAN, f64::INFINITY);
    g.on_scroll(f64::NAN);
    g.on_scroll(f64::INFINITY);
    g.tick(f64::NAN, f64::NAN, f64::NAN);
    g.tick(1e300, 1e300, 1e300);
    let t = g.telemetry();
    assert!(t.focal_x.is_finite() && t.focal_y.is_finite());
    assert!(t.primary_width.is_finite() && t.base_unit.is_finite());
    assert!(t.elasticity.is_finite() && t.calmness.is_finite() && t.teaching_cue.is_finite());
    assert!(t.spring_energy.is_finite());
    assert!(g.resize(f64::NAN, 800.0).is_err());
    assert!(OrganismGuide::new(f64::NAN, 800.0).is_err());
}

#[test]
fn test_autohealing_restores_readable_state() {
    let mut spring = ElasticSpring::new(f64::NAN, f64::NAN, f64::NAN);
    let mut report = HealingReport::default();
    let event = heal_organism(&mut spring, (0.0, 100.0), 12.0, 1e300, 16.67, &mut report);
    assert!(matches!(
        event,
        HealingEvent::NonFiniteSanitized | HealingEvent::FrameBudgetRecovered
    ));
    assert!(
        spring.position.is_finite() && spring.velocity.is_finite() && spring.target.is_finite()
    );
    assert!(spring.position >= 0.0 && spring.position <= 100.0);
    assert!(report.heal_count >= 1);
}

#[test]
fn test_deterministic_reset() {
    let mut g = OrganismGuide::new(1000.0, 800.0).expect("valid viewport");
    g.on_pointer_move(10.0, 10.0);
    g.on_scroll(100.0);
    g.tick(0.016, 16.0, 1.0);
    g.reset();
    let t = g.telemetry();
    assert_eq!(g.layout_state(), PhiLayoutState::SpecimenStage);
    assert!((t.primary_width - 1000.0 * INV_PHI).abs() < 1e-6);
    assert_eq!(t.last_heal_code, 5); // Reset
    assert_eq!(t.teaching_cue, 0.2); // seeded adapter
    assert!((PHI * INV_PHI - 1.0).abs() < 1e-12);
    assert!((INV_PHI + COMPLEMENT - 1.0).abs() < 1e-12);
}

#[test]
fn test_reduced_motion() {
    let mut g = OrganismGuide::new(1000.0, 800.0).expect("valid viewport");
    g.on_pointer_move(10.0, 10.0);
    g.set_reduced_motion(true);
    g.tick(0.016, 16.0, 1.0);
    let t = g.telemetry();
    assert_eq!(t.elasticity, 0.0);
    // Content/actions preserved in UI; core remains finite.
    assert!(t.focal_x.is_finite() && t.focal_y.is_finite());
}

#[test]
fn test_golden_ratio_is_flexible_not_accessibility_override() {
    let split =
        compute_phi_split(1000.0, 800.0, 0.0, PhiLayoutState::SpecimenStage).expect("split");
    assert!((split.primary.w - 1000.0 * INV_PHI).abs() < 1e-6);
    // Invalid viewports are rejected, not forced to break layout.
    assert!(compute_phi_split(1.0, 800.0, 0.0, PhiLayoutState::SpecimenStage).is_ok());
    assert!(compute_phi_split(0.0, 800.0, 0.0, PhiLayoutState::SpecimenStage).is_err());
    assert!(compute_phi_split(1000.0, f64::NAN, 0.0, PhiLayoutState::SpecimenStage).is_err());
}
