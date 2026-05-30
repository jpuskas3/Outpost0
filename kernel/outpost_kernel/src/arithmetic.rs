//! Q(√5) exact arithmetic — NO floating point in canonical pipeline
#[derive(Debug,Clone,Copy,PartialEq,Eq,serde::Serialize,serde::Deserialize)]
pub struct QSqrt5 { pub a: i64, pub b: i64 }

impl QSqrt5 {
    pub const ZERO: Self = Self { a:0, b:0 };
    pub const ONE:  Self = Self { a:1, b:0 };
    pub const PHI:  Self = Self { a:0, b:1 }; // φ=(1+√5)/2

    pub fn new(a:i64,b:i64)->Self{Self{a,b}}
    /// φ²=φ+1 ⟹ (a₁+b₁φ)(a₂+b₂φ) = (a₁a₂+b₁b₂)+(a₁b₂+a₂b₁+b₁b₂)φ
    pub fn mul(self,r:Self)->Self{Self{a:self.a*r.a+self.b*r.b,b:self.a*r.b+r.a*self.b+self.b*r.b}}
    pub fn add(self,r:Self)->Self{Self{a:self.a+r.a,b:self.b+r.b}}
    pub fn neg(self)->Self{Self{a:-self.a,b:-self.b}}
    pub fn sub(self,r:Self)->Self{self.add(r.neg())}
    pub fn phi6()->Self{Self{a:4,b:5}} // φ⁶=4+5φ
    /// Float approx — DISPLAY ONLY
    pub fn approx(self)->f64{self.a as f64+self.b as f64*1.618_033_988_749_895}
}
