//! Application-independent normalized observation payloads.
use serde::{Deserialize, Serialize};
use std::time::{SystemTime, UNIX_EPOCH};

pub fn now_unix() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_or(0, |d| d.as_secs())
}

pub fn sanitize(text: &str) -> String {
    text.chars()
        .filter(|c| !c.is_control())
        .collect::<String>()
        .trim()
        .to_owned()
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct GeoCity {
    pub name: String,
    pub lat: f64,
    pub lon: f64,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Serialize, Deserialize)]
pub struct AirSample {
    pub time: u64,
    pub us_aqi: Option<u16>,
    pub pm25: Option<f64>,
    pub pm10: Option<f64>,
}

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
pub struct AirCity {
    pub name: String,
    pub current: Option<AirSample>,
    pub hourly: Vec<AirSample>,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct TreasuryYield {
    pub date: String,
    /// Yields in integer basis points: 3M, 6M, 1Y, 2Y, 5Y, 10Y, 30Y.
    pub basis_points: [Option<i16>; 7],
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct TreasuryCurve {
    pub latest: TreasuryYield,
    pub prior: Option<TreasuryYield>,
}

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
pub struct TimeSeries {
    pub name: String,
    pub unit: String,
    pub values: Vec<Option<f64>>,
}

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
pub struct Observation {
    pub source_key: String,
    pub source_label: String,
    pub observed_unix: u64,
    pub summary: Vec<String>,
    pub series: Vec<TimeSeries>,
}
