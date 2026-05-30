//! outpost_kernel — ZTC Geometric Kernel (Phase 1 stub)
mod arithmetic;
mod verifier;

#[tokio::main]
async fn main() -> anyhow::Result<()> {
    tracing_subscriber::fmt::init();
    tracing::info!("outpost_kernel Phase 1 stub — tables not yet implemented");
    Ok(())
}
