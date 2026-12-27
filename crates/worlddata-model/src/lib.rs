//! Normalized, zero-UI data models and shared asset decoders for WorldData.

pub mod codec;
pub mod place;
pub mod snapshot;

pub use place::Place;
pub use snapshot::{
    AirCity, AirSample, GeoCity, Observation, TimeSeries, TreasuryCurve, TreasuryYield, now_unix,
    sanitize,
};
