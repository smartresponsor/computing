//! Independent unit-scale ternary integration prototype. No new numerical kernel.
#![forbid(unsafe_code)]
pub mod contract;
pub mod executor;
mod kernel;
mod planner;
pub use contract::{Backend, ExecutedBackend, Failure, Request, ResultMatrix};
pub use executor::{
    execute, profile_quintrit, validate_activations, validate_dimensions, validate_request,
    validate_weights,
};
pub use kernel::{PhaseTimes, PreparedQuintrit};
