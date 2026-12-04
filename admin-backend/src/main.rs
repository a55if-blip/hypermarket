use admin_backend::{config::Config, run};

#[tokio::main]
async fn main() {
    let config = match Config::from_env() {
        Ok(config) => config,
        Err(err) => {
            eprintln!("admin-backend startup error: {err}");
            std::process::exit(1);
        }
    };
    if let Err(err) = run(config).await {
        eprintln!("admin-backend error: {err}");
        std::process::exit(1);
    }
}
