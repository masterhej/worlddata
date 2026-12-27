//! Standalone application-independent registry of live `DataSource` providers.
//! Any Rust application (CyberCenter, WorldCenter, CLI, server) can resolve and
//! execute live sources purely by their canonical WorldData channel key.
use crate::{AcquiredData, DataSource, SourceError, SourcePayload, providers};
use std::collections::BTreeMap;

macro_rules! simple_source {
    ($name:ident, $key:literal, $fetch:path) => {
        pub struct $name;
        impl DataSource for $name {
            fn key(&self) -> &'static str {
                $key
            }

            fn fetch(&self, agent: &ureq::Agent) -> Result<AcquiredData, SourceError> {
                let acq = $fetch(agent)?;
                Ok(AcquiredData {
                    source_key: $key,
                    source_label: worlddata_catalog::channel_by_key($key)
                        .map_or($key, |m| m.title),
                    observed_unix: acq.snapshot.observed,
                    lines: acq.snapshot.lines.clone(),
                    payload: SourcePayload::Snapshot(Box::new(acq.snapshot)),
                    retry_after: acq.retry_after,
                })
            }
        }
    };
}

simple_source!(TreasurySource, "yield_curve", providers::treasury::fetch);
simple_source!(RadarSource, "weather_radar", providers::radar::fetch);
simple_source!(ThreatsSource, "threats", providers::threats::fetch);
simple_source!(SeismologySource, "seismology", providers::seismology::fetch);
simple_source!(SolarSource, "solar", providers::solar::fetch);
simple_source!(AuroraSource, "auroral_oval", providers::aurora::fetch);
simple_source!(DrapSource, "radio_absorption", providers::drap::fetch);
simple_source!(EarthEpicSource, "earth_contact_sheet", providers::earth_epic::fetch);
simple_source!(EarthRotationSource, "earth_rotation", providers::earth_rotation::fetch);
simple_source!(ExoplanetsSource, "exoplanet_atlas", providers::exoplanets::fetch);
simple_source!(FireballsSource, "fireball_archive", providers::fireballs::fetch);
simple_source!(FlybySource, "flyby_desk", providers::close_approaches::fetch);

pub struct SourceRegistry {
    sources: BTreeMap<&'static str, Box<dyn DataSource>>,
}

impl Default for SourceRegistry {
    fn default() -> Self {
        Self::builtin()
    }
}

impl SourceRegistry {
    pub fn builtin() -> Self {
        let mut reg = Self {
            sources: BTreeMap::new(),
        };
        reg.register(Box::new(TreasurySource));
        reg.register(Box::new(RadarSource));
        reg.register(Box::new(ThreatsSource));
        reg.register(Box::new(SeismologySource));
        reg.register(Box::new(SolarSource));
        reg.register(Box::new(AuroraSource));
        reg.register(Box::new(DrapSource));
        reg.register(Box::new(EarthEpicSource));
        reg.register(Box::new(EarthRotationSource));
        reg.register(Box::new(ExoplanetsSource));
        reg.register(Box::new(FireballsSource));
        reg.register(Box::new(FlybySource));
        reg
    }

    pub fn register(&mut self, source: Box<dyn DataSource>) {
        self.sources.insert(source.key(), source);
    }

    pub fn get(&self, key: &str) -> Option<&dyn DataSource> {
        self.sources.get(key).map(Box::as_ref)
    }

    pub fn keys(&self) -> Vec<&'static str> {
        self.sources.keys().copied().collect()
    }

    /// Filter registered standalone sources down to commercial-safe open providers.
    pub fn commercial_keys(&self) -> Vec<&'static str> {
        self.sources
            .values()
            .filter(|s| s.meta().is_some_and(|m| m.provider_meta().commercial_ok))
            .map(|s| s.key())
            .collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn builtin_registry_links_every_source_to_catalog_and_commercial_policy() {
        let reg = SourceRegistry::builtin();
        assert!(reg.keys().len() >= 12);
        for key in reg.keys() {
            let src = reg.get(key).expect("registered source");
            assert!(src.meta().is_some(), "missing catalog entry for {key}");
        }
        let comm = reg.commercial_keys();
        assert!(comm.contains(&"yield_curve"));
        assert!(comm.contains(&"solar"));
        assert!(!comm.contains(&"weather_radar"));
    }
}
