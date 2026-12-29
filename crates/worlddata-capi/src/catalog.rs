// SPDX-License-Identifier: MIT OR Apache-2.0
//! Zero-copy static catalog backed by `OnceLock<StaticCatalog>` for ASan/LSan-clean
//! null-terminated UTF-8 strings across all 7 domains, 15 topics, 70 collections,
//! 43 providers, and 224 channels.

use crate::types::*;
use std::collections::HashMap;
use std::ffi::CString;
use std::sync::OnceLock;
use worlddata_catalog::{
    CHANNELS, COLLECTIONS, DOMAINS, Facet, PROVIDERS, SortMode, SourceKind, TOPICS, Tier,
    search_channels,
};

struct DomainRecord {
    _strings: [CString; 4],
    view: WdDomain,
}

struct TopicRecord {
    _strings: [CString; 3],
    view: WdTopic,
}

struct CollectionRecord {
    _strings: [CString; 5],
    view: WdCollection,
}

struct ProviderRecord {
    _strings: [CString; 7],
    view: WdProvider,
}

struct ChannelRecord {
    _strings: Vec<CString>,
    view: WdChannel,
}

pub struct StaticCatalog {
    domains: Vec<DomainRecord>,
    topics: Vec<TopicRecord>,
    collections: Vec<CollectionRecord>,
    providers: Vec<ProviderRecord>,
    channels: Vec<ChannelRecord>,
    key_to_idx: HashMap<&'static str, u32>,
}

// Raw C pointers inside `view` structs point exclusively into immutable `CString`
// buffers owned inside the same `StaticCatalog` singleton.
unsafe impl Send for StaticCatalog {}
unsafe impl Sync for StaticCatalog {}

static STATIC_CATALOG: OnceLock<StaticCatalog> = OnceLock::new();

pub fn catalog() -> &'static StaticCatalog {
    STATIC_CATALOG.get_or_init(build_catalog)
}

fn source_kind_u32(kind: SourceKind) -> u32 {
    match kind {
        SourceKind::Feed => WD_SOURCE_FEED,
        SourceKind::Hybrid => WD_SOURCE_HYBRID,
        SourceKind::Local => WD_SOURCE_LOCAL,
        SourceKind::Archive => WD_SOURCE_ARCHIVE,
        SourceKind::Visual => WD_SOURCE_VISUAL,
        SourceKind::Reference => WD_SOURCE_REFERENCE,
    }
}

fn tier_u32(tier: Tier) -> u32 {
    match tier {
        Tier::Flagship => WD_TIER_FLAGSHIP,
        Tier::Standard => WD_TIER_STANDARD,
        Tier::ArchiveDeep => WD_TIER_ARCHIVE_DEEP,
        Tier::Utility => WD_TIER_UTILITY,
    }
}

pub fn parse_facet(code: u32) -> Facet {
    match code {
        WD_FACET_LIVE => Facet::Live,
        WD_FACET_LOCAL => Facet::Local,
        WD_FACET_ARCHIVE => Facet::Archive,
        WD_FACET_MAPPED => Facet::Mapped,
        WD_FACET_VISUAL => Facet::Visual,
        _ => Facet::All,
    }
}

pub fn parse_sort_mode(code: u32) -> SortMode {
    match code {
        WD_SORT_BY_DOMAIN => SortMode::ByDomain,
        WD_SORT_ALPHABETICAL => SortMode::Alphabetical,
        _ => SortMode::Logical,
    }
}

fn build_catalog() -> StaticCatalog {
    let domains = DOMAINS
        .iter()
        .map(|d| {
            let s = [
                make_cstr(d.id),
                make_cstr(d.label),
                make_cstr(d.short),
                make_cstr(d.description),
            ];
            let view = WdDomain {
                id: s[0].as_ptr(),
                label: s[1].as_ptr(),
                short_name: s[2].as_ptr(),
                order: d.order,
                description: s[3].as_ptr(),
            };
            DomainRecord { _strings: s, view }
        })
        .collect();

    let topics = TOPICS
        .iter()
        .map(|t| {
            let s = [make_cstr(t.id), make_cstr(t.label), make_cstr(t.domain)];
            let view = WdTopic {
                id: s[0].as_ptr(),
                label: s[1].as_ptr(),
                domain: s[2].as_ptr(),
                domain_index: t.domain_index as u32,
                order: t.order,
            };
            TopicRecord { _strings: s, view }
        })
        .collect();

    let collections = COLLECTIONS
        .iter()
        .map(|c| {
            let s = [
                make_cstr(c.id),
                make_cstr(c.label),
                make_cstr(&c.parents.join(",")),
                make_cstr(c.lead),
                make_cstr(c.aliases),
            ];
            let view = WdCollection {
                id: s[0].as_ptr(),
                label: s[1].as_ptr(),
                parents_csv: s[2].as_ptr(),
                lead: s[3].as_ptr(),
                order: c.order,
                aliases: s[4].as_ptr(),
            };
            CollectionRecord { _strings: s, view }
        })
        .collect();

    let providers = PROVIDERS
        .iter()
        .map(|p| {
            let s = [
                make_cstr(p.id),
                make_cstr(p.name),
                make_cstr(p.url),
                make_cstr(p.license),
                make_cstr(p.attribution),
                make_cstr(p.commercial_tier),
                make_cstr(p.commercial_note),
            ];
            let view = WdProvider {
                id: s[0].as_ptr(),
                name: s[1].as_ptr(),
                url: s[2].as_ptr(),
                license: s[3].as_ptr(),
                attribution: s[4].as_ptr(),
                commercial_ok: u8::from(p.commercial_ok),
                commercial_tier: s[5].as_ptr(),
                commercial_note: s[6].as_ptr(),
            };
            ProviderRecord { _strings: s, view }
        })
        .collect();

    let mut key_to_idx = HashMap::with_capacity(CHANNELS.len());
    let channels = CHANNELS
        .iter()
        .enumerate()
        .map(|(idx, ch)| {
            key_to_idx.insert(ch.key, idx as u32);
            let prov = ch.provider_meta();
            let primary_col = ch.collections.first().copied().unwrap_or("");
            let s = vec![
                make_cstr(ch.key),
                make_cstr(ch.title),
                make_cstr(ch.short),
                make_cstr(ch.domain),
                make_cstr(primary_col),
                make_cstr(&ch.collections.join(",")),
                make_cstr(ch.source.short_badge()),
                make_cstr(prov.id),
                make_cstr(prov.name),
                make_cstr(prov.license),
                make_cstr(prov.url),
                make_cstr(prov.attribution),
                make_cstr(ch.aliases),
                make_cstr(ch.description),
                make_cstr(ch.measurement_note),
                make_cstr(ch.reference_period),
                make_cstr(ch.source_edition),
                make_cstr(&ch.atlas_ids.join(",")),
            ];
            let view = WdChannel {
                key: s[0].as_ptr(),
                title: s[1].as_ptr(),
                short_name: s[2].as_ptr(),
                domain: s[3].as_ptr(),
                domain_index: ch.domain_index as u32,
                primary_collection: s[4].as_ptr(),
                collections_csv: s[5].as_ptr(),
                source_kind: source_kind_u32(ch.source),
                source_badge: s[6].as_ptr(),
                tier: tier_u32(ch.tier),
                rank: ch.rank,
                mapped: u8::from(ch.mapped),
                requires_key: u8::from(ch.requires_key),
                commercial_ok: u8::from(ch.is_commercial_ok()),
                provider_id: s[7].as_ptr(),
                provider_name: s[8].as_ptr(),
                provider_license: s[9].as_ptr(),
                provider_url: s[10].as_ptr(),
                provider_attribution: s[11].as_ptr(),
                aliases: s[12].as_ptr(),
                description: s[13].as_ptr(),
                measurement_note: s[14].as_ptr(),
                reference_period: s[15].as_ptr(),
                source_edition: s[16].as_ptr(),
                atlas_ids_csv: s[17].as_ptr(),
            };
            ChannelRecord { _strings: s, view }
        })
        .collect();

    StaticCatalog {
        domains,
        topics,
        collections,
        providers,
        channels,
        key_to_idx,
    }
}

impl StaticCatalog {
    pub fn domain_count(&self) -> u32 {
        self.domains.len() as u32
    }

    pub fn domain_get(&self, idx: u32) -> Option<WdDomain> {
        self.domains.get(idx as usize).map(|r| r.view)
    }

    pub fn topic_count(&self) -> u32 {
        self.topics.len() as u32
    }

    pub fn topic_get(&self, idx: u32) -> Option<WdTopic> {
        self.topics.get(idx as usize).map(|r| r.view)
    }

    pub fn collection_count(&self) -> u32 {
        self.collections.len() as u32
    }

    pub fn collection_get(&self, idx: u32) -> Option<WdCollection> {
        self.collections.get(idx as usize).map(|r| r.view)
    }

    pub fn provider_count(&self) -> u32 {
        self.providers.len() as u32
    }

    pub fn provider_get(&self, idx: u32) -> Option<WdProvider> {
        self.providers.get(idx as usize).map(|r| r.view)
    }

    pub fn channel_count(&self) -> u32 {
        self.channels.len() as u32
    }

    pub fn channel_get(&self, idx: u32) -> Option<WdChannel> {
        self.channels.get(idx as usize).map(|r| r.view)
    }

    pub fn channel_find(&self, key: &str) -> Option<u32> {
        self.key_to_idx.get(key).copied()
    }

    pub fn channel_search(
        &self,
        query: &str,
        facet: u32,
        sort_mode: u32,
        commercial_only: bool,
    ) -> Vec<u32> {
        let hits = search_channels(
            query,
            parse_sort_mode(sort_mode),
            parse_facet(facet),
            commercial_only,
        );
        hits.into_iter()
            .filter_map(|meta| self.key_to_idx.get(meta.key).copied())
            .collect()
    }
}
