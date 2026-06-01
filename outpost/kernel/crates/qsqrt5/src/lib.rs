//! Exact arithmetic in Z[phi], the ring of integers of Q(sqrt 5).
//! value = a + b*phi, phi = (1+sqrt5)/2, phi^2 = phi + 1.
//! NO FLOATING POINT (Verifier Check 5). All ops are exact i64.

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub struct Qsqrt5 { pub a: i64, pub b: i64 }

impl Qsqrt5 {
    pub const fn new(a: i64, b: i64) -> Self { Self { a, b } }
    pub const ZERO: Self = Self { a: 0, b: 0 };
    pub const ONE:  Self = Self { a: 1, b: 0 };
    /// phi itself.
    pub const PHI:  Self = Self { a: 0, b: 1 };

    pub fn add(self, o: Self) -> Self { Self::new(self.a + o.a, self.b + o.b) }
    pub fn sub(self, o: Self) -> Self { Self::new(self.a - o.a, self.b - o.b) }
    pub fn neg(self) -> Self { Self::new(-self.a, -self.b) }

    /// (a1+b1 phi)(a2+b2 phi) = (a1 a2 + b1 b2) + (a1 b2 + a2 b1 + b1 b2) phi
    /// using phi^2 = phi + 1.
    pub fn mul(self, o: Self) -> Self {
        Self::new(
            self.a * o.a + self.b * o.b,
            self.a * o.b + o.a * self.b + self.b * o.b,
        )
    }

    /// Galois conjugate: phi -> 1 - phi  (sends sqrt5 -> -sqrt5).
    /// a + b phi  ->  (a + b) - b phi.
    pub fn conjugate(self) -> Self { Self::new(self.a + self.b, -self.b) }

    /// Field norm N(a+b phi) = (a+b phi)(conjugate) = a^2 + a b - b^2  (a rational integer).
    pub fn norm(self) -> i64 { self.a * self.a + self.a * self.b - self.b * self.b }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn phi_squared_is_phi_plus_one() {
        // phi^2 == phi + 1
        assert_eq!(Qsqrt5::PHI.mul(Qsqrt5::PHI), Qsqrt5::PHI.add(Qsqrt5::ONE));
    }
    #[test]
    fn norm_of_phi_is_minus_one() {
        // N(phi) = 0 + 0 - 1 = -1  (phi is a unit)
        assert_eq!(Qsqrt5::PHI.norm(), -1);
    }
    #[test]
    fn norm_is_multiplicative() {
        let x = Qsqrt5::new(2, 3);
        let y = Qsqrt5::new(-1, 4);
        assert_eq!(x.mul(y).norm(), x.norm() * y.norm());
    }
    #[test]
    fn conjugate_times_self_equals_norm() {
        let x = Qsqrt5::new(5, -2);
        assert_eq!(x.mul(x.conjugate()), Qsqrt5::new(x.norm(), 0));
    }
    #[test]
    fn ring_axioms() {
        let x = Qsqrt5::new(3, 1);
        assert_eq!(x.add(Qsqrt5::ZERO), x);
        assert_eq!(x.mul(Qsqrt5::ONE), x);
        assert_eq!(x.sub(x), Qsqrt5::ZERO);
        assert_eq!(x.add(x.neg()), Qsqrt5::ZERO);
    }
}
