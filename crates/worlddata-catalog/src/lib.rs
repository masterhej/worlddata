//! Machine-readable, zero-UI data-source catalog, multi-axis ordering,
//! capability facets, provider license attribution, and ranked search.

pub mod order;
pub mod search;

pub use order::{Facet, SortMode, ordered_channels};
pub use search::search_channels;

use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::sync::LazyLock;

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum SourceKind {
    Feed,
    Hybrid,
    Local,
    Archive,
    Visual,
    Reference,
}

impl SourceKind {
    pub const fn label(self) -> &'static str {
        match self {
            Self::Feed => "LIVE",
            Self::Hybrid => "HYBRID",
            Self::Local => "LOCAL",
            Self::Archive => "ARCHIVE",
            Self::Visual => "VISUAL",
            Self::Reference => "REF",
        }
    }

    pub const fn short_badge(self) -> &'static str {
        match self {
            Self::Feed => "LIVE",
            Self::Hybrid => "LIVE+",
            Self::Local => "LOCAL",
            Self::Archive => "ARCH",
            Self::Visual => "VIS",
            Self::Reference => "REF",
        }
    }

    pub const fn order_weight(self) -> u8 {
        match self {
            Self::Feed => 0,
            Self::Hybrid => 1,
            Self::Local => 2,
            Self::Archive => 3,
            Self::Visual => 4,
            Self::Reference => 5,
        }
    }

    pub const fn is_live(self) -> bool {
        matches!(self, Self::Feed | Self::Hybrid)
    }

    pub const fn is_archive(self) -> bool {
        matches!(self, Self::Archive | Self::Hybrid)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Tier {
    Flagship = 0,
    Standard = 1,
    ArchiveDeep = 2,
    Utility = 3,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Cadence {
    Realtime,
    Hourly,
    Daily,
    Periodic,
    StaticArchive,
    LocalLive,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct DomainMeta {
    pub id: &'static str,
    pub label: &'static str,
    pub short: &'static str,
    pub order: u16,
    pub description: &'static str,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct TopicMeta {
    pub id: &'static str,
    pub rust_ident: &'static str,
    pub label: &'static str,
    pub domain: &'static str,
    pub domain_index: usize,
    pub order: u16,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct CollectionMeta {
    pub id: &'static str,
    pub rust_ident: &'static str,
    pub label: &'static str,
    pub parents: &'static [&'static str],
    pub lead: &'static str,
    pub order: u16,
    pub aliases: &'static str,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct ProviderMeta {
    pub id: &'static str,
    pub name: &'static str,
    pub url: &'static str,
    pub license: &'static str,
    pub attribution: &'static str,
    pub commercial_ok: bool,
    pub commercial_tier: &'static str,
    pub commercial_note: &'static str,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct ChannelMeta {
    pub key: &'static str,
    pub rust_ident: &'static str,
    pub title: &'static str,
    pub short: &'static str,
    pub domain: &'static str,
    pub domain_index: usize,
    pub collections: &'static [&'static str],
    pub source: SourceKind,
    pub tier: Tier,
    pub rank: u16,
    pub cadence: Cadence,
    pub mapped: bool,
    pub requires_key: bool,
    pub provider: &'static str,
    pub provider_index: usize,
    pub commercial_provider: Option<&'static str>,
    pub commercial_provider_index: Option<usize>,
    pub aliases: &'static str,
    pub description: &'static str,
}

impl ChannelMeta {
    pub fn domain_meta(&self) -> &'static DomainMeta {
        &DOMAINS[self.domain_index]
    }

    pub fn provider_meta(&self) -> &'static ProviderMeta {
        &PROVIDERS[self.provider_index]
    }

    pub fn commercial_provider_meta(&self) -> Option<&'static ProviderMeta> {
        self.commercial_provider_index.map(|i| &PROVIDERS[i])
    }

    /// Returns the active provider metadata for either Community (`false`) or
    /// Commercial (`true`) distribution profiles.
    pub fn provider_for(&self, commercial: bool) -> &'static ProviderMeta {
        if commercial {
            self.commercial_provider_meta()
                .unwrap_or_else(|| self.provider_meta())
        } else {
            self.provider_meta()
        }
    }

    /// True when the channel has a keyless/open commercial-ready provider out of the box.
    pub fn is_commercial_ready(&self) -> bool {
        self.provider_for(true).commercial_ok
    }
}

include!(concat!(env!("OUT_DIR"), "/registry.rs"));

static CHANNEL_INDEX: LazyLock<HashMap<&'static str, usize>> = LazyLock::new(|| {
    CHANNELS
        .iter()
        .enumerate()
        .map(|(i, c)| (c.key, i))
        .collect()
});

static TOPIC_IDENT_INDEX: LazyLock<HashMap<&'static str, usize>> = LazyLock::new(|| {
    TOPICS
        .iter()
        .enumerate()
        .map(|(i, t)| (t.rust_ident, i))
        .collect()
});

pub fn channel_by_key(key: &str) -> Option<&'static ChannelMeta> {
    CHANNEL_INDEX.get(key).map(|&i| &CHANNELS[i])
}

pub fn provider_for_channel(key: &str) -> Option<&'static ProviderMeta> {
    channel_by_key(key).map(ChannelMeta::provider_meta)
}

pub fn topic_by_ident(ident: &str) -> Option<&'static TopicMeta> {
    TOPIC_IDENT_INDEX.get(ident).map(|&i| &TOPICS[i])
}

pub fn domain_by_id(id: &str) -> Option<&'static DomainMeta> {
    DOMAINS.iter().find(|d| d.id == id)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn registry_contains_all_domains_topics_and_channels() {
        assert_eq!(DOMAINS.len(), 7);
        assert_eq!(TOPICS.len(), 14);
        assert_eq!(COLLECTIONS.len(), 67);
        assert!(CHANNELS.len() >= 210);
        let radar = channel_by_key("weather_radar").expect("weather_radar");
        assert_eq!(radar.tier, Tier::Flagship);
        assert_eq!(radar.source, SourceKind::Feed);
        assert!(!radar.provider_meta().commercial_ok);
        assert_eq!(radar.provider_meta().commercial_tier, "commercial_api_plan");
        assert!(radar.is_commercial_ready());
        assert_eq!(radar.provider_for(true).id, "noaa_nexrad_iem");

        let weather = channel_by_key("weather").expect("weather");
        assert!(!weather.provider_meta().commercial_ok);
        assert!(weather.is_commercial_ready());
        assert_eq!(weather.provider_for(true).id, "met_norway");

        let stocks = channel_by_key("stocks").expect("stocks");
        assert!(!stocks.is_commercial_ready());

        let yc = channel_by_key("yield_curve").expect("yield_curve");
        assert!(yc.provider_meta().commercial_ok);
        assert_eq!(yc.provider_meta().commercial_tier, "open");
    }
}
