// SPDX-License-Identifier: MIT OR Apache-2.0
//! Static geographic vector map layers (`coastlines`, `borders`, `plates`),
//! ISO-2 country directory (`worlddata-assets::map::COUNTRIES_TXT`), and
//! unified multi-channel Places directory with keyword & Haversine search.

use crate::obs_tables::{
    ALL_OBS_GROUPS, ALL_WDI_GROUPS, cru_climate, daylight_cities, economies, goship_sections,
    spitzer_spectra,
};
use crate::types::*;
use std::collections::HashMap;
use std::ffi::CString;
use std::sync::OnceLock;
use worlddata_model::codec::inflate_zlib_str;
use worlddata_model::{Place, distance_km};

pub struct CsrPolylines {
    pub pts: Vec<WdGeoPt>,
    pub offsets: Vec<u32>,
}

pub struct MapLayers {
    pub coastlines: CsrPolylines,
    pub borders: CsrPolylines,
    pub plates: CsrPolylines,
}

static MAP_LAYERS: OnceLock<MapLayers> = OnceLock::new();

fn parse_tenth_deg_rings(zlib_data: &[u8], skip_leading_code: bool) -> Vec<Vec<WdGeoPt>> {
    inflate_zlib_str(zlib_data)
        .lines()
        .filter(|s| !s.is_empty() && !s.starts_with('#'))
        .map(|line| {
            let mut toks = line.split_whitespace();
            if skip_leading_code {
                let _ = toks.next();
            }
            toks.filter_map(|coord| {
                let (x, y) = coord.split_once(',')?;
                let lon = x.parse::<f32>().ok()? / 10.0;
                let lat = y.parse::<f32>().ok()? / 10.0;
                Some(WdGeoPt { lat, lon })
            })
            .collect()
        })
        .collect()
}

fn build_csr_from_rings(rings: Vec<Vec<WdGeoPt>>) -> CsrPolylines {
    let mut pts = Vec::new();
    let mut offsets = Vec::with_capacity(rings.len() + 1);
    offsets.push(0);
    for ring in rings {
        if ring.len() >= 2 {
            pts.extend_from_slice(&ring);
            offsets.push(pts.len() as u32);
        }
    }
    CsrPolylines { pts, offsets }
}

pub fn map_layers() -> &'static MapLayers {
    MAP_LAYERS.get_or_init(|| {
        let coast_rings = parse_tenth_deg_rings(worlddata_assets::map::COASTLINES_ZLIB, false);
        let border_rings = parse_tenth_deg_rings(worlddata_assets::map::BORDERS_ZLIB, true);
        let plate_rings: Vec<Vec<WdGeoPt>> = worlddata_sources::plates::chains()
            .iter()
            .map(|c| {
                c.verts
                    .iter()
                    .map(|v| WdGeoPt {
                        lat: v.lat as f32,
                        lon: v.lon as f32,
                    })
                    .collect()
            })
            .collect();
        MapLayers {
            coastlines: build_csr_from_rings(coast_rings),
            borders: build_csr_from_rings(border_rings),
            plates: build_csr_from_rings(plate_rings),
        }
    })
}

struct CountryEntry {
    _code: CString,
    _name: CString,
    view: WdCountry,
}

pub struct CountryCatalog {
    entries: Vec<CountryEntry>,
}

unsafe impl Send for CountryCatalog {}
unsafe impl Sync for CountryCatalog {}

static COUNTRIES: OnceLock<CountryCatalog> = OnceLock::new();

fn extra_iso2_name(code: &str) -> Option<&'static str> {
    match code {
        "AI" => Some("Anguilla"),
        "AQ" => Some("Antarctica"),
        "AX" => Some("Aland Islands"),
        "BL" => Some("Saint Barthelemy"),
        "BQ" => Some("Caribbean Netherlands"),
        "BV" => Some("Bouvet Island"),
        "CC" => Some("Cocos (Keeling) Islands"),
        "CK" => Some("Cook Islands"),
        "CX" => Some("Christmas Island"),
        "EH" => Some("Western Sahara"),
        "FK" => Some("Falkland Islands"),
        "GF" => Some("French Guiana"),
        "GG" => Some("Guernsey"),
        "GP" => Some("Guadeloupe"),
        "GS" => Some("South Georgia"),
        "HM" => Some("Heard and McDonald Islands"),
        "IO" => Some("British Indian Ocean Territory"),
        "JE" => Some("Jersey"),
        "MF" => Some("Saint Martin"),
        "MQ" => Some("Martinique"),
        "MS" => Some("Montserrat"),
        "NC" => Some("New Caledonia"),
        "NF" => Some("Norfolk Island"),
        "NU" => Some("Niue"),
        "PM" => Some("Saint Pierre and Miquelon"),
        "PN" => Some("Pitcairn Islands"),
        "RE" => Some("Reunion"),
        "SH" => Some("Saint Helena"),
        "SJ" => Some("Svalbard and Jan Mayen"),
        "TF" => Some("French Southern Territories"),
        "TK" => Some("Tokelau"),
        "TW" => Some("Taiwan"),
        "UM" => Some("U.S. Outlying Islands"),
        "VA" => Some("Vatican City"),
        "WF" => Some("Wallis and Futuna"),
        "XK" => Some("Kosovo"),
        "YT" => Some("Mayotte"),
        _ => None,
    }
}

pub fn countries() -> &'static CountryCatalog {
    COUNTRIES.get_or_init(|| {
        let mut iso2_names: HashMap<String, String> = HashMap::new();
        for e in economies() {
            if let Some(tok) = e.aliases.split_whitespace().next()
                && tok.len() == 2
                && tok.bytes().all(|b| b.is_ascii_uppercase())
            {
                iso2_names.insert(tok.to_string(), e.name.to_string());
            }
        }
        for city in daylight_cities() {
            if let Some(tok) = city.aliases.split_whitespace().next()
                && tok.len() == 2
                && tok.bytes().all(|b| b.is_ascii_uppercase())
                && !iso2_names.contains_key(tok)
            {
                let country_name = city
                    .region
                    .rsplit_once('/')
                    .map_or(city.region, |(_, c)| c.trim());
                if !country_name.is_empty() {
                    iso2_names.insert(tok.to_string(), country_name.to_string());
                }
            }
        }

        let mut entries = Vec::new();
        for line in worlddata_assets::map::COUNTRIES_TXT.lines() {
            let mut parts = line.split_ascii_whitespace();
            let (Some(code), Some(lat_s), Some(lon_s)) = (parts.next(), parts.next(), parts.next())
            else {
                continue;
            };
            let (Ok(lat), Ok(lon)) = (lat_s.parse::<f32>(), lon_s.parse::<f32>()) else {
                continue;
            };
            let name = iso2_names
                .get(code)
                .map(String::as_str)
                .or_else(|| extra_iso2_name(code))
                .unwrap_or(code);
            let c_code = make_cstr(code);
            let c_name = make_cstr(name);
            let view = WdCountry {
                code: c_code.as_ptr(),
                name: c_name.as_ptr(),
                lat,
                lon,
            };
            entries.push(CountryEntry {
                _code: c_code,
                _name: c_name,
                view,
            });
        }
        CountryCatalog { entries }
    })
}

impl CountryCatalog {
    pub fn count(&self) -> u32 {
        self.entries.len() as u32
    }

    pub fn get(&self, idx: u32) -> Option<WdCountry> {
        self.entries.get(idx as usize).map(|e| e.view)
    }
}

struct PlaceEntry {
    _strings: [CString; 6],
    channel_key_str: &'static str,
    search_blob: String,
    view: WdPlace,
}

pub struct PlacesCatalog {
    entries: Vec<PlaceEntry>,
}

unsafe impl Send for PlacesCatalog {}
unsafe impl Sync for PlacesCatalog {}

static PLACES_CATALOG: OnceLock<PlacesCatalog> = OnceLock::new();

fn push_place_slice(out: &mut Vec<PlaceEntry>, channel_key: &'static str, slice: &[Place]) {
    for (local_idx, p) in slice.iter().enumerate() {
        push_single_place(
            out,
            channel_key,
            local_idx as i32,
            p.id,
            p.name,
            p.region,
            p.detail,
            p.url,
            p.coordinates,
            p.aliases,
        );
    }
}

#[allow(clippy::too_many_arguments)]
fn push_single_place(
    out: &mut Vec<PlaceEntry>,
    channel_key: &'static str,
    local_idx: i32,
    id: &str,
    name: &str,
    region: &str,
    detail: &str,
    url: &str,
    coords: Option<(f64, f64)>,
    aliases: &str,
) {
    let s = [
        make_cstr(id),
        make_cstr(name),
        make_cstr(region),
        make_cstr(channel_key),
        make_cstr(detail),
        make_cstr(url),
    ];
    let (lat, lon, has_coords) = match coords {
        Some((la, lo)) if la.is_finite() && lo.is_finite() => (la, lo, 1u8),
        _ => (0.0, 0.0, 0u8),
    };
    let search_blob =
        format!("{id} {name} {region} {aliases} {detail} {channel_key}").to_lowercase();
    let view = WdPlace {
        id: s[0].as_ptr(),
        name: s[1].as_ptr(),
        region: s[2].as_ptr(),
        channel_key: s[3].as_ptr(),
        detail: s[4].as_ptr(),
        url: s[5].as_ptr(),
        lat,
        lon,
        has_coords,
        channel_place_index: local_idx,
    };
    out.push(PlaceEntry {
        _strings: s,
        channel_key_str: channel_key,
        search_blob,
        view,
    });
}

pub const CANYON_SITES: &[(&str, &str, f64, f64)] = &[
    ("monterey", "Monterey Canyon", 36.68, -122.24),
    ("hudson", "Hudson Canyon", 39.62, -72.90),
    ("astoria", "Astoria Canyon", 46.21, -124.68),
    ("zhemchug", "Zhemchug Canyon", 58.09, -174.08),
    ("gully", "The Gully", 44.25, -59.25),
    ("guayanilla", "Guayanilla Canyon", 17.72, -66.75),
    ("banderas", "Banderas Canyon", 20.52, -105.68),
    ("nazare", "Nazare Canyon", 39.61, -9.79),
    ("var", "Var Canyon", 43.48, 7.32),
    ("congo", "Congo Canyon", -5.98, 11.59),
    ("kayar", "Kayar Canyon", 15.46, -17.72),
    ("indus", "Indus Canyon", 23.22, 67.19),
    ("tenryu", "Tenryu Canyon", 34.19, 137.74),
    ("perth", "Perth Canyon", -32.00, 115.08),
    ("hokitika", "Hokitika Canyon", -42.46, 170.05),
    ("biobio", "Biobio Canyon", -36.80, -73.68),
    ("sao-francisco", "Sao Francisco Canyon", -10.74, -36.27),
    ("drygalski", "Drygalski Trough", -69.64, -11.40),
];

pub const SIERRA_SITES: &[(&str, &str, &str, f64, f64)] = &[
    (
        "sierra",
        "Sierra Nevada",
        "California & Nevada, US",
        38.725,
        -120.000,
    ),
    (
        "washington",
        "Washington Cascades",
        "Washington, US",
        47.000,
        -121.600,
    ),
    ("oregon", "Oregon Cascades", "Oregon, US", 44.500, -122.200),
    (
        "rockies",
        "Colorado Rockies",
        "Colorado, US",
        39.500,
        -106.400,
    ),
    (
        "sanjuan",
        "San Juan Mountains",
        "Colorado, US",
        37.800,
        -107.600,
    ),
    ("utah", "Wasatch & Uintas", "Utah, US", 40.800, -111.000),
    (
        "alaska",
        "Southcentral Alaska",
        "Alaska, US",
        61.250,
        -149.750,
    ),
    (
        "yellowstone",
        "Greater Yellowstone",
        "Montana & Wyoming, US",
        44.650,
        -110.350,
    ),
    ("idaho", "Central Idaho", "Idaho, US", 44.300, -114.900),
    (
        "montana",
        "Glacier to Missoula",
        "Montana, US",
        47.800,
        -113.900,
    ),
    (
        "arizona",
        "Rim & White Mountains",
        "Arizona, US",
        34.350,
        -109.750,
    ),
    (
        "newmexico",
        "Northern New Mexico",
        "New Mexico, US",
        36.000,
        -106.000,
    ),
    ("nevada", "Great Basin", "Nevada, US", 40.300, -115.700),
    (
        "blackhills",
        "Eastern WY & Black Hills",
        "Wyoming & SD, US",
        43.550,
        -105.000,
    ),
];

pub const EHT_STATIONS: &[(&str, &str, &str, f64, f64, f64)] = &[
    (
        "ALMA",
        "ALMA Chajnantor",
        "Atacama, Chile",
        -23.029,
        -67.755,
        5.058,
    ),
    (
        "APEX",
        "APEX Chajnantor",
        "Atacama, Chile",
        -23.005,
        -67.759,
        5.105,
    ),
    (
        "IRAM",
        "IRAM 30m Pico Veleta",
        "Sierra Nevada, Spain",
        37.066,
        -3.393,
        2.850,
    ),
    (
        "JCMT",
        "JCMT Mauna Kea",
        "Hawaii, US",
        19.823,
        -155.477,
        4.092,
    ),
    (
        "LMT",
        "LMT Volcan Sierra Negra",
        "Puebla, Mexico",
        18.986,
        -97.315,
        4.600,
    ),
    (
        "SMA",
        "Submillimeter Array",
        "Hawaii, US",
        19.824,
        -155.478,
        4.080,
    ),
    (
        "SMT",
        "SMT Mount Graham",
        "Arizona, US",
        32.702,
        -109.891,
        3.185,
    ),
    (
        "SPT",
        "South Pole Telescope",
        "Amundsen-Scott, Antarctica",
        -90.000,
        0.000,
        2.835,
    ),
];

pub fn places() -> &'static PlacesCatalog {
    PLACES_CATALOG.get_or_init(|| {
        let mut entries = Vec::with_capacity(8192);

        // 1. Upstream live station catalogs
        push_place_slice(
            &mut entries,
            "coastal",
            worlddata_sources::places::coastal::PLACES,
        );
        push_place_slice(
            &mut entries,
            "wave_watch",
            worlddata_sources::places::wave::PLACES,
        );
        push_place_slice(
            &mut entries,
            "magnetometer",
            worlddata_sources::places::magnetometer::PLACES,
        );
        push_place_slice(
            &mut entries,
            "ocean_drifters",
            worlddata_sources::providers::drifters::regions::PLACES,
        );
        push_place_slice(
            &mut entries,
            "grid_pulse",
            worlddata_sources::providers::grid::PLACES,
        );
        push_place_slice(
            &mut entries,
            "sea_level_record",
            worlddata_sources::places::coastal::HISTORY,
        );

        // 2. Flagship MOLA sites, ETOPO canyons, 3DEP Sierra snowpack, EHT VLBI observatories
        push_single_place(
            &mut entries,
            "mars_relief",
            0,
            "olympus",
            "Olympus Mons",
            "Tharsis Montes, Mars",
            "NASA MGS MOLA 16-ppd MEGDR (12-25N, 219-233E)",
            "https://pds-geosciences.wustl.edu/missions/mgs/megdr.html",
            Some((18.65, -133.8)),
            "mars volcano caldera scarp",
        );
        push_single_place(
            &mut entries,
            "mars_relief",
            1,
            "hebes",
            "Hebes Chasma",
            "Valles Marineris, Mars",
            "NASA MGS MOLA 16-ppd MEGDR (4S-2N, 280-288E)",
            "https://pds-geosciences.wustl.edu/missions/mgs/megdr.html",
            Some((-1.02, -76.1)),
            "mars canyon mensa chasma",
        );
        for (idx, &(id, name, lat, lon)) in CANYON_SITES.iter().enumerate() {
            push_single_place(
                &mut entries,
                "canyon_relief",
                idx as i32,
                id,
                name,
                "Submarine Canyon / ETOPO 2022",
                "NOAA NCEI ETOPO 2022 15-arcsec bathymetry",
                "https://doi.org/10.25921/fd45-gt74",
                Some((lat, lon)),
                "bathymetry canyon seafloor",
            );
        }
        for (idx, &(id, name, region, lat, lon)) in SIERRA_SITES.iter().enumerate() {
            push_single_place(
                &mut entries,
                "sierra_snow",
                idx as i32,
                id,
                name,
                region,
                "USGS 3DEP 96x96 + 4 NRCS SNOTEL sites (WY2022-23)",
                "https://www.usgs.gov/3d-elevation-program",
                Some((lat, lon)),
                "snotel snowpack 3dep",
            );
        }
        for (idx, &(id, name, region, lat, lon, _alt)) in EHT_STATIONS.iter().enumerate() {
            push_single_place(
                &mut entries,
                "eht_array",
                idx as i32,
                id,
                name,
                region,
                "Event Horizon Telescope 1.3 mm (230 GHz) VLBI station",
                "https://eventhorizontelescope.org",
                Some((lat, lon)),
                "vlbi radio telescope m87",
            );
        }

        // 3. Atlas binary packs (CRU-CY country climate, GO-SHIP ocean sections, Spitzer IRS spectra)
        push_place_slice(&mut entries, "country_climate", cru_climate::areas());
        push_place_slice(&mut entries, "ocean_sections", goship_sections::places());
        push_place_slice(&mut entries, "stellar_spectra", spitzer_spectra::places());

        // 4. All 68 Observation Book channels (stations, floats, glaciers, wells, stars, regions)
        for &(ch_key, group) in ALL_OBS_GROUPS {
            push_place_slice(&mut entries, ch_key, group.places);
        }

        // 5. WDI economy directory (register once under population_atlas so we don't repeat 217*33 times,
        // while keeping global country search crisp and fast!)
        if let Some(&(_, pop_group)) = ALL_WDI_GROUPS
            .iter()
            .find(|&&(k, _)| k == "population_atlas")
        {
            push_place_slice(&mut entries, "population_atlas", pop_group.places);
        }

        // 6. Daylight GeoNames world cities & observatories (3,048 cities with coordinates!)
        push_place_slice(&mut entries, "daylight", daylight_cities());

        PlacesCatalog { entries }
    })
}

impl PlacesCatalog {
    pub fn count(&self) -> u32 {
        self.entries.len() as u32
    }

    pub fn get(&self, idx: u32) -> Option<WdPlace> {
        self.entries.get(idx as usize).map(|e| e.view)
    }

    pub fn resolve_local_place(
        &self,
        channel_key: &str,
        place_idx: i32,
        local_count: usize,
    ) -> usize {
        if local_count == 0 || place_idx < 0 {
            return 0;
        }
        let idx = place_idx as usize;
        if idx < local_count {
            return idx;
        }
        if let Some(entry) = self.entries.get(idx)
            && entry.channel_key_str == channel_key
            && entry.view.channel_place_index >= 0
        {
            return (entry.view.channel_place_index as usize) % local_count;
        }
        idx % local_count
    }

    pub fn search(&self, channel_filter: Option<&str>, query: &str) -> Vec<u32> {
        let q = query.trim().to_lowercase();
        let terms: Vec<&str> = q.split_whitespace().collect();

        // If a WDI channel other than `population_atlas` is queried directly, synthesize indices
        // against `population_atlas` or matching places so every channel filter works smoothly.
        let effective_filter = match channel_filter {
            Some(ch) if !ch.is_empty() => {
                if self.entries.iter().any(|e| e.channel_key_str == ch) {
                    Some(ch)
                } else if ALL_WDI_GROUPS.iter().any(|&(k, _)| k == ch) {
                    Some("population_atlas")
                } else {
                    Some(ch)
                }
            }
            _ => None,
        };

        let mut hits = Vec::new();
        for (idx, entry) in self.entries.iter().enumerate() {
            if let Some(ch) = effective_filter
                && entry.channel_key_str != ch
            {
                continue;
            }
            if terms.is_empty() || terms.iter().all(|t| entry.search_blob.contains(t)) {
                hits.push(idx as u32);
            }
        }
        hits
    }

    pub fn nearby(
        &self,
        lat: f64,
        lon: f64,
        max_km: f64,
        channel_filter: Option<&str>,
    ) -> Vec<(u32, f64)> {
        if !lat.is_finite() || !lon.is_finite() || !max_km.is_finite() || max_km < 0.0 {
            return Vec::new();
        }
        let filter = channel_filter.filter(|s| !s.is_empty());
        let mut hits = Vec::new();
        for (idx, entry) in self.entries.iter().enumerate() {
            if entry.view.has_coords == 0 {
                continue;
            }
            if let Some(ch) = filter
                && entry.channel_key_str != ch
            {
                continue;
            }
            let d = distance_km((lat, lon), (entry.view.lat, entry.view.lon));
            if d <= max_km {
                hits.push((idx as u32, d));
            }
        }
        hits.sort_by(|a, b| a.1.total_cmp(&b.1).then_with(|| a.0.cmp(&b.0)));
        hits
    }
}
