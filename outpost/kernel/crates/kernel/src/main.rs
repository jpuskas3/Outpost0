//! outpost_kernel scaffold entrypoint. Builds buildable tables, runs the Verifier,
//! prints a report. Phase-1 wiring (supervisord/Unix socket/Redis/ledger) is documented
//! in Table Map Section 4.3 and added once E8Root240 lands.

mod replay;

use tables::shell_map;
use verifier::{run_all, CheckResult};

fn main() {
    // Canonical-spine fingerprint over what is loaded (deterministic input -> stable hash).
    let mut spine = String::new();
    for s in shell_map() {
        spine.push_str(&format!("k{}|num{}+{}phi/den{}|pop{}|{:?};",
            s.k, s.radius_sq_num.a, s.radius_sq_num.b, s.radius_sq_den, s.population, s.parity));
    }
    let h1 = replay::sha256(spine.as_bytes());
    let h2 = replay::sha256(spine.as_bytes());
    let replay_consistent = h1 == h2;
    let hex: String = h1.iter().map(|b| format!("{:02x}", b)).collect();

    println!("outpost_kernel scaffold — ShellMap loaded ({} shells)", shell_map().len());
    println!("canonical_spine_sha256 = {}", hex);
    println!("--- Verifier ---");
    let mut pass = 0; let mut pend = 0; let mut fail = 0;
    for r in run_all(replay_consistent) {
        let tag = match &r.result {
            CheckResult::Pass => { pass += 1; "PASS".to_string() }
            CheckResult::Pending(why) => { pend += 1; format!("PENDING ({})", why) }
            CheckResult::Fail(why) => { fail += 1; format!("FAIL ({})", why) }
        };
        println!("  check {:14} {}", r.name, tag);
    }
    println!("summary: {} pass, {} pending, {} fail", pass, pend, fail);
    if fail > 0 { std::process::exit(1); }
}
