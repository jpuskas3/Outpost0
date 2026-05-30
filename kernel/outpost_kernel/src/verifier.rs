//! Verifier — built first, used as gate. All 6 checks must pass.
pub const SHELL_POPULATIONS: [u8;6] = [24,56,40,40,56,24];
pub const D8_COUNT: usize = 112;
pub const SP_COUNT: usize = 128;
pub const H_TOTAL:  f64   = 7.906_890_595_961_841; // log₂(240)
pub const H_RESIDUAL_MAX: f64 = 1e-12;

pub fn check_palindrome(p:&[u8])->bool{let n=p.len();(0..n/2).all(|i|p[i]==p[n-1-i])}
pub fn check_populations(a:&[u8])->bool{a==SHELL_POPULATIONS}
pub fn check_separation(d8:&[u8],sp:&[u8])->bool{
    d8.iter().all(|&s|s%2==0)&&sp.iter().all(|&s|s%2==1)
    &&d8.len()==D8_COUNT&&sp.len()==SP_COUNT
}
