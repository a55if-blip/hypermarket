use admin_backend::{audit, config::Config, store::Registry, store::Store};

#[tokio::main]
async fn main() {
    let config = match Config::from_env() {
        Ok(config) => config,
        Err(err) => {
            eprintln!("admin-backend startup error: {err}");
            std::process::exit(1);
        }
    };
    let registry = Registry::from_config(&config);
    let conn = match registry.connect(Store::Tracking) {
        Ok(conn) => conn,
        Err(err) => {
            eprintln!("admin-backend startup error: {err}");
            std::process::exit(1);
        }
    };
    if let Err(err) = audit::ensure_audit_table(&conn) {
        eprintln!("admin-backend startup error: {err}");
        std::process::exit(1);
    }
    drop(conn);

    if let Err(err) = admin_backend::run(config).await {
        eprintln!("admin-backend error: {err}");
        std::process::exit(1);
    }
}
