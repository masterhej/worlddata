//! Application-independent data acquisition, source traits, pilot live
//! providers, and declarative archive pack loaders.

pub mod archives;
pub mod http;
pub mod providers;

use worlddata_catalog::ChannelMeta;
use worlddata_model::{AirCity, Observation, TreasuryCurve};

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SourceError {
    pub message: String,
    pub retry_after: Option<u64>,
}

impl SourceError {
    pub fn new(message: impl Into<String>) -> Self {
        Self {
            message: message.into(),
            retry_after: None,
        }
    }

    pub fn with_retry_after(mut self, seconds: Option<u64>) -> Self {
        self.retry_after = seconds;
        self
    }
}

impl std::fmt::Display for SourceError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(&self.message)
    }
}

impl std::error::Error for SourceError {}

#[derive(Debug, Clone)]
pub enum SourcePayload {
    Treasury(TreasuryCurve),
    AirQuality(Vec<AirCity>),
    Observation(Observation),
}

#[derive(Debug, Clone)]
pub struct AcquiredData {
    pub source_key: &'static str,
    pub source_label: &'static str,
    pub observed_unix: u64,
    pub lines: Vec<String>,
    pub payload: SourcePayload,
    pub retry_after: Option<u64>,
}

pub trait DataSource: Send + Sync {
    fn key(&self) -> &'static str;

    fn meta(&self) -> Option<&'static ChannelMeta> {
        worlddata_catalog::channel_by_key(self.key())
    }

    fn fetch(&self, agent: &ureq::Agent) -> Result<AcquiredData, SourceError>;
}
