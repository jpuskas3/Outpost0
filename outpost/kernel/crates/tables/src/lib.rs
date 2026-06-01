//! Tables buildable WITHOUT Paul's private files. Currently: ShellMap.
//! radius^2_k = 1 + k*(sqrt5/10), k in {-3,-2,-1,+1,+2,+3}.
//! Exact form, sqrt5 = 2*phi - 1, so radius^2_k = ((10 - k) + 2k*phi)/10.
//! Stored as exact rational (num: Z[phi], den: i64).

use qsqrt5::Qsqrt5;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Parity { D8, SPlus }

#[derive(Clone, Copy, Debug)]
pub struct Shell {
    pub k: i64,
    pub radius_sq_num: Qsqrt5, // numerator over den
    pub radius_sq_den: i64,
    pub population: u32,
    pub parity: Parity,
}

/// The six E8 shells in ascending k order: k = -3,-2,-1,+1,+2,+3.
pub fn shell_map() -> Vec<Shell> {
    const KS: [i64; 6] = [-3, -2, -1, 1, 2, 3];
    const POP: [u32; 6] = [24, 56, 40, 40, 56, 24];
    KS.iter().zip(POP.iter()).map(|(&k, &pop)| {
        // numerator = (10 - k) + 2k*phi, denominator = 10
        let num = Qsqrt5::new(10 - k, 2 * k);
        let parity = if k.abs() == 2 { Parity::D8 } else { Parity::SPlus };
        Shell { k, radius_sq_num: num, radius_sq_den: 10, population: pop, parity }
    }).collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn six_shells() { assert_eq!(shell_map().len(), 6); }
    #[test]
    fn populations_total_240() {
        assert_eq!(shell_map().iter().map(|s| s.population).sum::<u32>(), 240);
    }
    #[test]
    fn d8_is_112_splus_is_128() {
        let d8: u32 = shell_map().iter().filter(|s| s.parity == Parity::D8).map(|s| s.population).sum();
        let sp: u32 = shell_map().iter().filter(|s| s.parity == Parity::SPlus).map(|s| s.population).sum();
        assert_eq!((d8, sp), (112, 128));
    }
}
