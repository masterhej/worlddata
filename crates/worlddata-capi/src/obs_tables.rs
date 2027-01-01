// SPDX-License-Identifier: MIT OR Apache-2.0
#![allow(dead_code)]
//! Zero-duplication compile-time index tables included directly from WorldData's
//! `fixtures/observations/*.inc` and `fixtures/atlas/*.inc` manifests.

use worlddata_model::Place;

pub struct ObsBook {
    pub rel_path: &'static str,
    pub offsets: &'static [usize],
}

#[derive(Clone, Copy)]
pub struct ObsGroup {
    pub book: &'static ObsBook,
    pub browse: Option<&'static str>,
    pub first: usize,
    pub places: &'static [Place],
    pub sources: &'static [&'static str],
}

#[allow(dead_code)]
mod obs_books_raw {
    use super::{ObsBook, ObsGroup as Group};
    use worlddata_model::Place;

    static BOOK: ObsBook = ObsBook {
        rel_path: "observations/records.z",
        offsets: OFFSETS,
    };
    static ATLAS_BOOK: ObsBook = ObsBook {
        rel_path: "observations/atlas.z",
        offsets: ATLAS_OFFSETS,
    };
    static HORIZON_BOOK: ObsBook = ObsBook {
        rel_path: "observations/horizon.z",
        offsets: HORIZON_OFFSETS,
    };
    static PULSE_BOOK: ObsBook = ObsBook {
        rel_path: "observations/pulse.z",
        offsets: PULSE_OFFSETS,
    };
    static CURRENTS_BOOK: ObsBook = ObsBook {
        rel_path: "observations/currents.z",
        offsets: CURRENTS_OFFSETS,
    };
    static BALANCES_BOOK: ObsBook = ObsBook {
        rel_path: "observations/balances.z",
        offsets: BALANCES_OFFSETS,
    };

    include!(concat!(
        env!("WORLDDATA_FIXTURES_DIR"),
        "/observations/records.inc"
    ));
    include!(concat!(
        env!("WORLDDATA_FIXTURES_DIR"),
        "/observations/atlas.inc"
    ));
    include!(concat!(
        env!("WORLDDATA_FIXTURES_DIR"),
        "/observations/horizon.inc"
    ));
    include!(concat!(
        env!("WORLDDATA_FIXTURES_DIR"),
        "/observations/pulse.inc"
    ));
    include!(concat!(
        env!("WORLDDATA_FIXTURES_DIR"),
        "/observations/currents.inc"
    ));
    include!(concat!(
        env!("WORLDDATA_FIXTURES_DIR"),
        "/observations/balances.inc"
    ));
}

pub const ALL_OBS_GROUPS: &[(&str, &ObsGroup)] = &[
    // records.z (34)
    ("climate_assessment", &obs_books_raw::ASSESSMENT),
    ("argo_profiles", &obs_books_raw::FLOATS),
    ("stellar_standards", &obs_books_raw::STANDARDS),
    ("weather_diary", &obs_books_raw::DAILY),
    ("potomac_gauges", &obs_books_raw::POTOMAC),
    ("waterway_levels", &obs_books_raw::STRAITS),
    ("canadian_snow", &obs_books_raw::SNOW),
    ("coastal_history", &obs_books_raw::RELATIVE),
    ("island_soil", &obs_books_raw::ISLANDS),
    ("river_seasons", &obs_books_raw::SEASONS),
    ("pacific_magnetics", &obs_books_raw::FIELDS),
    ("barge_passages", &obs_books_raw::BARGES),
    ("border_calendar", &obs_books_raw::ENTRIES),
    ("rail_recovery", &obs_books_raw::STOPS),
    ("state_output", &obs_books_raw::PRODUCTION),
    ("finnish_ports", &obs_books_raw::FINNISH),
    ("port_partners", &obs_books_raw::PARTNERS),
    ("pacific_wavefront", &obs_books_raw::WAVEFRONT),
    ("wave_compass", &obs_books_raw::COMPASS),
    ("byron_spectra", &obs_books_raw::BYRON),
    ("canyon_current", &obs_books_raw::MOORING),
    ("reef_heat", &obs_books_raw::REEFS),
    ("lake_seasons", &obs_books_raw::WINTERS),
    ("pavlof_array", &obs_books_raw::ARRAY),
    ("fault_geometry", &obs_books_raw::PLANES),
    ("radar_displacement", &obs_books_raw::NOTO),
    ("station_motion", &obs_books_raw::GPS),
    ("zenith_delay", &obs_books_raw::TROP),
    ("grid_week", &obs_books_raw::ENERGY),
    ("migration_seasons", &obs_books_raw::MIGRATION),
    ("upper_winds", &obs_books_raw::WINDS),
    ("polar_chronology", &obs_books_raw::CORES),
    ("atlantic_carbon", &obs_books_raw::FLASKS),
    ("smoke_spectra", &obs_books_raw::SMOKE),
    // atlas.z (14)
    ("guest_nights", &obs_books_raw::NIGHTS),
    ("rail_volumes", &obs_books_raw::PASSENGERS),
    ("travel_modes", &obs_books_raw::TRAVEL),
    ("freight_modes", &obs_books_raw::FREIGHT),
    ("home_heating", &obs_books_raw::HEATING),
    ("material_cycles", &obs_books_raw::REUSE),
    ("commodity_prices", &obs_books_raw::BENCHMARKS),
    ("groundwater", &obs_books_raw::WELLS),
    ("glacier_balance", &obs_books_raw::GLACIERS),
    ("pacific_bands", &obs_books_raw::BASINS),
    ("ocean_production", &obs_books_raw::BATS),
    ("particle_flux", &obs_books_raw::TRAPS),
    ("atomic_lines", &obs_books_raw::ELEMENTS),
    ("merger_waves", &obs_books_raw::CHIRPS),
    // horizon.z (9)
    ("ocean_heat", &obs_books_raw::OCEAN_HEAT),
    ("glacier_regions", &obs_books_raw::GLACIER_REGIONS),
    ("snow_cover", &obs_books_raw::SNOW_COVER),
    ("common_era", &obs_books_raw::COMMON_ERA),
    ("deep_time_oceans", &obs_books_raw::DEEP_TIME),
    ("consumer_prices", &obs_books_raw::CONSUMER_PRICES),
    ("housing_space", &obs_books_raw::HOUSING_SPACE),
    ("green_economy", &obs_books_raw::GREEN_ECONOMY),
    ("cultural_work", &obs_books_raw::CULTURAL_WORK),
    // pulse.z (8)
    ("temp_benchmarks", &obs_books_raw::TEMP_BENCHMARKS),
    ("ghg_forcing", &obs_books_raw::GHG_FORCING),
    ("sea_ice_index", &obs_books_raw::SEA_ICE_INDEX),
    ("ocean_chemistry", &obs_books_raw::OCEAN_CHEMISTRY),
    ("renewable_shares", &obs_books_raw::RENEWABLE_SHARES),
    ("municipal_waste", &obs_books_raw::MUNICIPAL_WASTE),
    ("rd_intensity", &obs_books_raw::RD_INTENSITY),
    ("business_dynamics", &obs_books_raw::BUSINESS_DYNAMICS),
    // currents.z (3)
    ("energy_prices", &obs_books_raw::ENERGY_PRICES),
    ("air_transport", &obs_books_raw::AIR_TRANSPORT),
    ("methane_nitrous", &obs_books_raw::METHANE_NITROUS),
    // balances.z (4)
    ("fiscal_balance", &obs_books_raw::FISCAL_BALANCE),
    ("tax_receipts", &obs_books_raw::TAX_RECEIPTS),
    ("treasury_debt", &obs_books_raw::TREASURY_DEBT),
    ("euro_exchange", &obs_books_raw::EURO_EXCHANGE),
];

pub fn find_obs_group(channel_key: &str) -> Option<&'static ObsGroup> {
    ALL_OBS_GROUPS
        .iter()
        .find_map(|&(k, g)| (k == channel_key).then_some(g))
}

#[derive(Clone, Copy)]
pub struct Economy {
    pub code: &'static str,
    pub name: &'static str,
    pub region: &'static str,
    pub aliases: &'static str,
    pub lat: f64,
    pub lon: f64,
}

#[derive(Clone, Copy)]
pub struct WdiMetric {
    pub label: &'static str,
    pub short: &'static str,
    pub unit: &'static str,
    pub signed: bool,
    pub offset: usize,
}

#[derive(Clone, Copy)]
pub struct WdiGroup {
    pub provider: &'static str,
    pub sites: &'static [usize],
    pub places: &'static [Place],
    pub metrics: &'static [WdiMetric],
    pub sources: &'static [&'static str],
}

#[allow(dead_code)]
mod wdi_books_raw {
    use super::{Economy, WdiGroup as Group, WdiMetric as Metric};
    use worlddata_model::Place;

    const CREDIT: &str =
        "World Bank / World Development Indicators, December 2026. CC BY 4.0. Annual 1990-2025.";
    const COVERAGE: &str = "Missing reporting years remain NaN gaps.";
    const COLOR_KEY: &str = "World aggregate or reporting-economy median shown for reference.";
    const MAP: &str = "Natural Earth 1:50m Admin 0 country centroids (Public Domain).";
    const WDI_URL: &str = "https://databank.worldbank.org/source/world-development-indicators";

    macro_rules! economy {
        ($code:literal, $name:literal, $region:literal, $aliases:literal, $lat:expr, $lon:expr) => {
            Economy {
                code: $code,
                name: $name,
                region: $region,
                aliases: $aliases,
                lat: $lat,
                lon: $lon,
            }
        };
    }

    const fn external_places<const N: usize>(
        sites: [usize; N],
        detail: &'static str,
        url: &'static str,
    ) -> [Place; N] {
        let mut out = [Place::new("", "", "", "", ""); N];
        let mut i = 0;
        while i < N {
            let e = ECONOMIES[sites[i]];
            out[i] = Place::new(e.code, e.name, e.region, detail, url)
                .coords(e.lat, e.lon)
                .aliases(e.aliases);
            i += 1;
        }
        out
    }

    const fn places<const N: usize>(sites: [usize; N]) -> [Place; N] {
        external_places(sites, "World Bank / annual indicators", WDI_URL)
    }

    include!(concat!(env!("WORLDDATA_FIXTURES_DIR"), "/atlas/world.inc"));
    include!(concat!(
        env!("WORLDDATA_FIXTURES_DIR"),
        "/observations/economic.inc"
    ));
    include!(concat!(
        env!("WORLDDATA_FIXTURES_DIR"),
        "/observations/indicators.inc"
    ));
    include!(concat!(
        env!("WORLDDATA_FIXTURES_DIR"),
        "/observations/prices.inc"
    ));
    include!(concat!(
        env!("WORLDDATA_FIXTURES_DIR"),
        "/observations/pulse-world.inc"
    ));
    include!(concat!(
        env!("WORLDDATA_FIXTURES_DIR"),
        "/observations/currents-world.inc"
    ));

    pub(super) const ALL_ECONOMIES: &[Economy] = ECONOMIES;
}

pub fn economies() -> &'static [Economy] {
    wdi_books_raw::ALL_ECONOMIES
}

pub const ALL_WDI_GROUPS: &[(&str, &WdiGroup)] = &[
    // annual.z (14)
    ("population_atlas", &wdi_books_raw::PEOPLE),
    ("basic_services", &wdi_books_raw::ACCESS),
    ("health_atlas", &wdi_books_raw::HEALTH),
    ("national_accounts", &wdi_books_raw::ECONOMY),
    ("energy_mix", &wdi_books_raw::ENERGY),
    ("land_use", &wdi_books_raw::LAND),
    ("water_use", &wdi_books_raw::WATER),
    ("transport_atlas", &wdi_books_raw::TRANSIT),
    ("employment", &wdi_books_raw::WORK),
    ("education", &wdi_books_raw::SCHOOL),
    ("research", &wdi_books_raw::SCIENCE),
    ("fisheries", &wdi_books_raw::FISH),
    ("emissions", &wdi_books_raw::GASES),
    ("capital_flows", &wdi_books_raw::CAPITAL),
    // economic.z (2)
    ("crop_harvest", &wdi_books_raw::CROPS),
    ("international_tourism", &wdi_books_raw::TOURISM),
    // indicators.z (13)
    ("population_flows", &wdi_books_raw::DEMOGRAPHY),
    ("city_growth", &wdi_books_raw::CITIES),
    ("safe_water", &wdi_books_raw::SANITATION),
    ("nutrition", &wdi_books_raw::NUTRITION),
    ("income_shares", &wdi_books_raw::INCOMES),
    ("bank_access", &wdi_books_raw::BANKING),
    ("public_finance", &wdi_books_raw::FISCAL),
    ("income_finance", &wdi_books_raw::FUNDING),
    ("goods_trade", &wdi_books_raw::GOODS),
    ("energy_balance", &wdi_books_raw::DEPENDENCE),
    ("resource_rents", &wdi_books_raw::RENTS),
    ("farm_inputs", &wdi_books_raw::FARMS),
    ("digital_access", &wdi_books_raw::CONNECTED),
    // prices.z (1)
    ("price_levels", &wdi_books_raw::PRICES),
    // pulse-world.z (2)
    ("health_spending", &wdi_books_raw::HEALTH_SPENDING),
    ("age_dependency", &wdi_books_raw::AGE_DEPENDENCY),
    // currents-world.z (1)
    ("gender_parity", &wdi_books_raw::GENDER_PARITY),
];

pub fn find_wdi_group(channel_key: &str) -> Option<&'static WdiGroup> {
    ALL_WDI_GROUPS
        .iter()
        .find_map(|&(k, g)| (k == channel_key).then_some(g))
}

mod cities_raw {
    use worlddata_model::Place;
    include!(concat!(
        env!("WORLDDATA_FIXTURES_DIR"),
        "/observations/cities.inc"
    ));
}

pub fn daylight_cities() -> &'static [Place] {
    cities_raw::SITES
}

pub mod cru_climate {
    use worlddata_model::Place;
    const CRU: &str = "https://crudata.uea.ac.uk/cru/data/hrg/cru_ts_4.10/";
    include!(concat!(
        env!("WORLDDATA_FIXTURES_DIR"),
        "/atlas/climate.inc"
    ));
    pub fn areas() -> &'static [Place] {
        AREAS
    }
    pub fn offsets() -> &'static [usize] {
        OFFSET
    }
}

pub mod goship_sections {
    use std::ops::Range;
    use worlddata_model::Place;

    const LINK: &str = "https://zenodo.org/records/16991635";

    pub struct Section {
        pub start: f64,
        pub fixed: f64,
        pub along_lat: bool,
        pub step: f64,
        pub width: usize,
        pub span: Range<usize>,
        pub scales: [f64; 6],
    }

    pub struct Cast {
        pub repeat: u8,
        pub start: &'static str,
        pub end: &'static str,
        pub mid: &'static str,
        pub mask: u8,
        pub range: Range<usize>,
    }

    impl Cast {
        const fn new(
            repeat: u8,
            start: &'static str,
            end: &'static str,
            mid: &'static str,
            mask: u8,
            range: Range<usize>,
        ) -> Self {
            Self {
                repeat,
                start,
                end,
                mid,
                mask,
                range,
            }
        }
    }

    include!(concat!(
        env!("WORLDDATA_FIXTURES_DIR"),
        "/atlas/sections.inc"
    ));

    pub fn places() -> &'static [Place] {
        PLACES
    }
    pub fn sections() -> &'static [Section] {
        SECTIONS
    }
    pub fn pressures() -> &'static [u16] {
        PRESSURES
    }
    pub fn casts() -> &'static [Cast] {
        &CASTS
    }
}

pub mod spitzer_spectra {
    use std::ops::Range;
    use worlddata_model::Place;

    pub struct Target {
        pub range: Range<usize>,
        pub observed: &'static str,
    }

    include!(concat!(
        env!("WORLDDATA_FIXTURES_DIR"),
        "/atlas/spectra.inc"
    ));

    pub fn places() -> &'static [Place] {
        PLACES
    }
    pub fn targets() -> &'static [Target] {
        TARGETS
    }
}
