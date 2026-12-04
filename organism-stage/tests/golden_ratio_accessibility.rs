use organism_stage::{AccessibilitySettings, MIN_HIT_TARGET_PX};

#[test]
fn test_golden_ratio_does_not_override_accessibility() {
    let settings = AccessibilitySettings {
        min_hit_target_px: 1.0,
        high_contrast: true,
        screen_reader_live: true,
        reduced_motion: true,
    }
    .sanitized();

    assert!(settings.min_hit_target_px >= MIN_HIT_TARGET_PX);
    assert_eq!(settings.min_hit_target_px, 44.0);
    assert!(settings.high_contrast);
    assert!(settings.screen_reader_live);
    assert!(settings.reduced_motion);
}
