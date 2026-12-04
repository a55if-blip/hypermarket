use organism_stage::ruffle::RuffleStageAdapter;
use organism_stage::{StageAdapter, StageError, is_trusted_message, validate_local_swf_url};

#[test]
fn test_untrusted_content_blocked() {
    assert_eq!(
        validate_local_swf_url("https://evil.example/a.swf"),
        Err(StageError::ExternalNetworkBlocked)
    );
    assert_eq!(
        validate_local_swf_url("http://evil.example/a.swf"),
        Err(StageError::ExternalNetworkBlocked)
    );
    assert_eq!(
        validate_local_swf_url("//evil.example/a.swf"),
        Err(StageError::ExternalNetworkBlocked)
    );
    assert_eq!(
        validate_local_swf_url("javascript:alert(1)"),
        Err(StageError::UntrustedUrl)
    );
    assert_eq!(
        validate_local_swf_url("data:text/html,x"),
        Err(StageError::UntrustedUrl)
    );
    assert_eq!(
        validate_local_swf_url("../secret.swf"),
        Err(StageError::UntrustedUrl)
    );
    assert_eq!(validate_local_swf_url(""), Err(StageError::UntrustedUrl));
    assert!(!is_trusted_message("https://localhost"));
    assert!(!is_trusted_message("null"));

    let mut adapter = RuffleStageAdapter::new(true);
    assert!(adapter.load_swf("https://evil.example/a.swf").is_err());
    assert!(!adapter.accept_post_message("https://localhost"));
}
