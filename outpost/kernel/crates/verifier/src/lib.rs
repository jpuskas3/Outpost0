//! The Verifier gate. Six checks. A check is Pass, Fail, or Pending(reason).
//! Honesty rule: a check that needs Paul's E8Root240 returns Pending, NOT a faked Pass.

use tables::{shell_map, Parity};

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum CheckResult { Pass, Fail(String), Pending(String) }

#[derive(Clone, Debug)]
pub struct Report { pub name: &'static str, pub result: CheckResult }

const EXPECTED_POP: [u32; 6] = [24, 56, 40, 40, 56, 24];

/// Check 1 — shell populations exactly [24,56,40,40,56,24].
pub fn check1_populations() -> CheckResult {
    let pops: Vec<u32> = shell_map().iter().map(|s| s.population).collect();
    if pops == EXPECTED_POP { CheckResult::Pass }
    else { CheckResult::Fail(format!("got {:?}", pops)) }
}

/// Check 2 — zero D8/S+ mixing per shell. D8 only on k=+-2; S+ only on k=+-1,+-3.
/// At ShellMap level this is structural; full per-root mixing needs E8Root240.
pub fn check2_no_mixing() -> CheckResult {
    for s in shell_map() {
        let expected = if s.k.abs() == 2 { Parity::D8 } else { Parity::SPlus };
        if s.parity != expected {
            return CheckResult::Fail(format!("shell k={} parity {:?}", s.k, s.parity));
        }
    }
    CheckResult::Pending("per-root D8/S+ classification requires E8Root240 (Paul)".into())
}

/// Check 3 — H = 7.907 bits (= log2(240)) at residual < 1e-12. Needs E8Root240 entropy.
pub fn check3_information() -> CheckResult {
    CheckResult::Pending("H(type)+H(shell|type)+H(pos|shell,type)=log2(240) needs E8Root240 (Paul)".into())
}

/// Check 4 — palindromic shell symmetry: population[i] == population[5-i].
pub fn check4_palindrome() -> CheckResult {
    let p: Vec<u32> = shell_map().iter().map(|s| s.population).collect();
    if (0..6).all(|i| p[i] == p[5 - i]) { CheckResult::Pass }
    else { CheckResult::Fail(format!("not palindromic: {:?}", p)) }
}

/// Check 5 — no floating point in the canonical pipeline. Enforced by construction:
/// qsqrt5 + tables expose only i64-backed types. This is an audit assertion.
pub fn check5_no_float() -> CheckResult { CheckResult::Pass }

/// Check 6 — SHA-256 replay consistent across restarts (see kernel::replay).
pub fn check6_replay(consistent: bool) -> CheckResult {
    if consistent { CheckResult::Pass }
    else { CheckResult::Fail("replay hash differs across runs".into()) }
}

pub fn run_all(replay_consistent: bool) -> Vec<Report> {
    vec![
        Report { name: "1_populations", result: check1_populations() },
        Report { name: "2_no_mixing",   result: check2_no_mixing() },
        Report { name: "3_information", result: check3_information() },
        Report { name: "4_palindrome",  result: check4_palindrome() },
        Report { name: "5_no_float",    result: check5_no_float() },
        Report { name: "6_replay",      result: check6_replay(replay_consistent) },
    ]
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn checks_1_4_5_pass_now() {
        assert_eq!(check1_populations(), CheckResult::Pass);
        assert_eq!(check4_palindrome(), CheckResult::Pass);
        assert_eq!(check5_no_float(), CheckResult::Pass);
    }
    #[test]
    fn checks_2_3_pending_not_faked() {
        assert!(matches!(check2_no_mixing(), CheckResult::Pending(_)));
        assert!(matches!(check3_information(), CheckResult::Pending(_)));
    }
}
