// SPDX-License-Identifier: MIT OR Apache-2.0
//! Flagship binary scientific fixtures (`MOL1` Mars MOLA 16-ppd, `CUV1` Cassini
//! Saturn UVIS occultation, `ET01` ETOPO canyons, USGS 3DEP snowpack, `RAD2`
//! Wind/WAVES solar radio, `CBF1` NASA Marshall solar butterfly, `PICE` NSIDC
//! polar sea ice, `RF09` RIMFAX Mars GPR, OVATION aurora, D-RAP HF absorption,
//! and Doppler weather radar grids).

use crate::maps_places::{CANYON_SITES, SIERRA_SITES, places};
use crate::types::*;
use std::collections::HashMap;
use std::ffi::CString;
use std::fs;
use std::path::PathBuf;
use std::sync::{Mutex, OnceLock};
use worlddata_model::astro::{MAG_NORTH, MAG_SOUTH, subsolar_vec, wrap_lon};
use worlddata_model::codec::try_inflate_zlib;
use worlddata_model::orbit::{direction, dot};
use worlddata_model::{DRAP_H, DRAP_W};
use worlddata_sources::snapshot::Snapshot;

pub fn fixtures_dir() -> PathBuf {
    if let Some(override_dir) = std::env::var_os("WORLDDATA_FIXTURES_DIR") {
        let p = PathBuf::from(override_dir);
        if p.is_dir() {
            return p;
        }
    }
    PathBuf::from(worlddata_assets::FIXTURES_DIR)
}

pub fn read_fixture_bytes(rel: &str) -> Option<Vec<u8>> {
    fs::read(fixtures_dir().join(rel)).ok()
}

pub fn read_fixture_zlib(rel: &str) -> Option<Vec<u8>> {
    let raw = read_fixture_bytes(rel)?;
    try_inflate_zlib(&raw).ok()
}

pub fn read_fixture_string(rel: &str) -> Option<String> {
    fs::read_to_string(fixtures_dir().join(rel)).ok()
}

/* =========================================================================
 * 1. Flagship Mars MOLA (`MOL1`)
 * ========================================================================= */

pub struct MolaSiteData {
    _id: CString,
    _name: CString,
    _subtitle: CString,
    _landmark_names: Vec<CString>,
    pub metres: Vec<i16>,
    _observations: Vec<u16>,
    pub view: WdMolaView,
}

unsafe impl Send for MolaSiteData {}
unsafe impl Sync for MolaSiteData {}

static MOLA_SITES: OnceLock<Vec<MolaSiteData>> = OnceLock::new();

fn decode_mola_site(
    rel: &str,
    id: &str,
    name: &str,
    subtitle: &str,
    named_targets: &[(&str, f32, f32)],
) -> Option<MolaSiteData> {
    let bytes = read_fixture_bytes(rel)?;
    if bytes.len() < 13 || &bytes[0..4] != b"MOL1" {
        return None;
    }
    let ppd = f32::from(bytes[4]).max(1.0);
    let row0 = u16::from_be_bytes([bytes[5], bytes[6]]);
    let col0 = u16::from_be_bytes([bytes[7], bytes[8]]);
    let rows = u16::from_be_bytes([bytes[9], bytes[10]]) as usize;
    let cols = u16::from_be_bytes([bytes[11], bytes[12]]) as usize;
    let cell_count = rows.checked_mul(cols)?;
    if bytes.len() < 13 + cell_count * 4 || cell_count == 0 {
        return None;
    }

    let mut metres = Vec::with_capacity(cell_count);
    let mut observations = Vec::with_capacity(cell_count);
    let mut min_m = i16::MAX;
    let mut max_m = i16::MIN;
    let mut min_idx = 0usize;
    let mut max_idx = 0usize;

    for i in 0..cell_count {
        let base = 13 + i * 4;
        let m = i16::from_be_bytes([bytes[base], bytes[base + 1]]);
        let obs = u16::from_be_bytes([bytes[base + 2], bytes[base + 3]]);
        if m < min_m {
            min_m = m;
            min_idx = i;
        }
        if m > max_m {
            max_m = m;
            max_idx = i;
        }
        metres.push(m);
        observations.push(obs);
    }

    let cell_lat_lon = |r: usize, c: usize| -> (f32, f32) {
        let lat = 90.0 - (f32::from(row0) + r as f32 + 0.5) / ppd;
        let lon_e = (f32::from(col0) + c as f32 + 0.5) / ppd;
        (lat, wrap_lon(f64::from(lon_e)) as f32)
    };

    let mut landmark_names = Vec::with_capacity(8);
    let mut landmarks = [WdMolaLandmark::default(); 8];
    let mut lm_count = 0usize;

    let mut push_lm = |label: &str, r: usize, c: usize| {
        if lm_count >= 8 {
            return;
        }
        let r = r.min(rows - 1);
        let c = c.min(cols - 1);
        let (lat, lon) = cell_lat_lon(r, c);
        let c_label = make_cstr(label);
        let ptr = c_label.as_ptr();
        landmark_names.push(c_label);
        landmarks[lm_count] = WdMolaLandmark {
            name: ptr,
            row: r as u16,
            col: c as u16,
            elev_m: metres[r * cols + c],
            lat,
            lon,
        };
        lm_count += 1;
    };

    push_lm("High Point", max_idx / cols, max_idx % cols);
    push_lm("Low Point", min_idx / cols, min_idx % cols);
    for &(label, target_lat, target_lon_e) in named_targets {
        let rf = ((90.0 - target_lat) * ppd - f32::from(row0)).round();
        let cf = (target_lon_e * ppd - f32::from(col0)).round();
        let r = rf.clamp(0.0, (rows - 1) as f32) as usize;
        let c = cf.clamp(0.0, (cols - 1) as f32) as usize;
        push_lm(label, r, c);
    }

    let c_id = make_cstr(id);
    let c_name = make_cstr(name);
    let c_sub = make_cstr(subtitle);
    let view = WdMolaView {
        id: c_id.as_ptr(),
        name: c_name.as_ptr(),
        subtitle: c_sub.as_ptr(),
        rows: rows as u32,
        cols: cols as u32,
        min_m,
        max_m,
        metres: metres.as_ptr(),
        observations: observations.as_ptr(),
        landmark_count: lm_count as u32,
        landmarks,
    };

    Some(MolaSiteData {
        _id: c_id,
        _name: c_name,
        _subtitle: c_sub,
        _landmark_names: landmark_names,
        metres,
        _observations: observations,
        view,
    })
}

pub fn mola_sites() -> &'static [MolaSiteData] {
    MOLA_SITES.get_or_init(|| {
        let mut out = Vec::with_capacity(2);
        if let Some(olympus) = decode_mola_site(
            "mola/olympus.mola",
            "olympus",
            "Olympus Mons",
            "NASA MGS MOLA 16-ppd MEGDR // 12-25N, 219-233E",
            &[
                ("Caldera Complex", 18.65, 226.20),
                ("NW Basal Scarp", 21.40, 223.20),
                ("SE Basal Scarp", 15.80, 229.10),
                ("Western Aureole", 19.50, 220.40),
            ],
        ) {
            out.push(olympus);
        }
        if let Some(hebes) = decode_mola_site(
            "mola/hebes.mola",
            "hebes",
            "Hebes Chasma",
            "NASA MGS MOLA 16-ppd MEGDR // 4S-2N, 280-288E",
            &[
                ("Hebes Mensa", -1.00, 283.80),
                ("Northern Rim", 0.45, 283.50),
                ("Southern Rim", -2.25, 283.80),
                ("Eastern Terminus", -1.30, 286.60),
            ],
        ) {
            out.push(hebes);
        }
        out
    })
}

/* =========================================================================
 * 2. Flagship Cassini Saturn UVIS (`CUV1`)
 * ========================================================================= */

pub struct SaturnUvisData {
    pub samples: Vec<WdSaturnSample>,
    pub view: WdSaturnView,
}

unsafe impl Send for SaturnUvisData {}
unsafe impl Sync for SaturnUvisData {}

static SATURN_UVIS: OnceLock<Option<SaturnUvisData>> = OnceLock::new();

pub fn saturn_uvis() -> Option<&'static SaturnUvisData> {
    SATURN_UVIS
        .get_or_init(|| {
            let bytes = read_fixture_bytes("saturn_uvis/2008-111-ingress.cuv")?;
            if bytes.len() < 6 || &bytes[0..4] != b"CUV1" {
                return None;
            }
            let count = u16::from_le_bytes([bytes[4], bytes[5]]) as usize;
            if count == 0 || bytes.len() < 6 + count * 25 {
                return None;
            }
            let mut samples = Vec::with_capacity(count);
            let mut inner_m = u32::MAX;
            let mut outer_m = 0u32;
            for i in 0..count {
                let b = &bytes[6 + i * 25..6 + (i + 1) * 25];
                let tdb_us = i64::from_le_bytes(b[0..8].try_into().ok()?);
                let radius_m = u32::from_le_bytes(b[8..12].try_into().ok()?);
                let solar_diam_m = u32::from_le_bytes(b[12..16].try_into().ok()?);
                let transparency_milli = i32::from_le_bytes(b[16..20].try_into().ok()?);
                let tau_e5 = i32::from_le_bytes(b[20..24].try_into().ok()?);
                inner_m = inner_m.min(radius_m);
                outer_m = outer_m.max(radius_m);
                samples.push(WdSaturnSample {
                    tdb_us,
                    radius_m,
                    solar_diam_m,
                    transparency_milli,
                    tau_e5,
                });
            }
            let view = WdSaturnView {
                count: count as u32,
                inner_m,
                outer_m,
                samples: samples.as_ptr(),
            };
            Some(SaturnUvisData { samples, view })
        })
        .as_ref()
}

/* =========================================================================
 * 3. Universal 2D Scientific Grid Fixtures (`wd_grid_fixture_get`)
 * ========================================================================= */

pub struct CachedGrid {
    _title: CString,
    _unit: CString,
    pub title_str: String,
    _unit_str: String,
    pub rows: u32,
    pub cols: u32,
    pub min_val: f32,
    pub max_val: f32,
    pub values: Vec<f32>,
}

impl CachedGrid {
    pub fn new(
        title: impl Into<String>,
        unit: impl Into<String>,
        rows: usize,
        cols: usize,
        values: Vec<f32>,
    ) -> Option<Self> {
        if rows == 0 || cols == 0 || values.len() != rows * cols {
            return None;
        }
        let mut min_val = f32::INFINITY;
        let mut max_val = f32::NEG_INFINITY;
        for &v in &values {
            if v.is_finite() {
                min_val = min_val.min(v);
                max_val = max_val.max(v);
            }
        }
        if !min_val.is_finite() {
            min_val = 0.0;
            max_val = 1.0;
        }
        let title_str = title.into();
        let unit_str = unit.into();
        let c_title = make_cstr(&title_str);
        let c_unit = make_cstr(&unit_str);
        Some(Self {
            _title: c_title,
            _unit: c_unit,
            title_str,
            _unit_str: unit_str,
            rows: rows as u32,
            cols: cols as u32,
            min_val,
            max_val,
            values,
        })
    }

    pub fn view(&self) -> WdGridView {
        WdGridView {
            title: self._title.as_ptr(),
            unit: self._unit.as_ptr(),
            rows: self.rows,
            cols: self.cols,
            min_val: self.min_val,
            max_val: self.max_val,
            values: self.values.as_ptr(),
        }
    }
}

static GRID_CACHE: OnceLock<Mutex<HashMap<(String, usize), &'static CachedGrid>>> = OnceLock::new();
// `Box<CachedGrid>` preserves stable heap addresses for `&'static CachedGrid` when the arena grows.
#[allow(clippy::vec_box)]
static GRID_ARENA: OnceLock<Mutex<Vec<Box<CachedGrid>>>> = OnceLock::new();

pub fn grid_fixture_get(channel_key: &str, place_idx: i32) -> Option<&'static CachedGrid> {
    let norm_place = canonical_grid_place(channel_key, place_idx);
    let cache = GRID_CACHE.get_or_init(|| Mutex::new(HashMap::new()));
    if let Ok(guard) = cache.lock()
        && let Some(&hit) = guard.get(&(channel_key.to_string(), norm_place))
    {
        return Some(hit);
    }

    let built = Box::new(decode_grid_fixture(channel_key, norm_place)?);
    let ptr: *const CachedGrid = &*built;
    // Keep the Box alive inside a static `OnceLock<Mutex<Vec<Box<CachedGrid>>>>` so LSan
    // traces every byte as rooted global memory while `ptr` remains immutable forever.
    let arena = GRID_ARENA.get_or_init(|| Mutex::new(Vec::new()));
    if let Ok(mut ag) = arena.lock() {
        ag.push(built);
    } else {
        return None;
    }
    let static_ref: &'static CachedGrid = unsafe { &*ptr };
    if let Ok(mut guard) = cache.lock() {
        guard.insert((channel_key.to_string(), norm_place), static_ref);
    }
    Some(static_ref)
}

fn canonical_grid_place(channel_key: &str, place_idx: i32) -> usize {
    let count = match channel_key {
        "canyon_relief" => CANYON_SITES.len(),
        "sierra_snow" => SIERRA_SITES.len(),
        "mars_relief" => 2,
        "solar_radio" | "wave_spectrum" => 2,
        "polar_ice" => 6,
        "kilauea_pressure" => 8,
        "enso_replay" => 3,
        _ => 1,
    };
    places().resolve_local_place(channel_key, place_idx, count)
}

fn decode_i16le_slice(bytes: &[u8], scale: f32, offset: f32, sentinel: Option<i16>) -> Vec<f32> {
    bytes
        .as_chunks::<2>()
        .0
        .iter()
        .map(|&c| {
            let v = i16::from_le_bytes(c);
            if sentinel == Some(v) {
                0.0
            } else {
                offset + f32::from(v) * scale
            }
        })
        .collect()
}

fn decode_grid_fixture(channel_key: &str, place: usize) -> Option<CachedGrid> {
    match channel_key {
        "canyon_relief" => {
            let bytes = read_fixture_bytes("canyon_relief/etopo.bin")?;
            if bytes.len() < 8 || &bytes[0..4] != b"ET01" {
                return None;
            }
            let cols = u16::from_le_bytes([bytes[4], bytes[5]]) as usize;
            let rows = u16::from_le_bytes([bytes[6], bytes[7]]) as usize;
            let tile_bytes = rows * cols * 2;
            let idx = place % CANYON_SITES.len();
            let start = 8 + idx * tile_bytes;
            let slice = bytes.get(start..start + tile_bytes)?;
            let vals = decode_i16le_slice(slice, 1.0, 0.0, None);
            CachedGrid::new(
                format!("{} // ETOPO 2022 Bathymetry", CANYON_SITES[idx].1),
                "m",
                rows,
                cols,
                vals,
            )
        }
        "sierra_snow" => {
            let bytes = read_fixture_bytes("sierra_snow/sierra-3dep-96.i16le")?;
            let (rows, cols) = (96usize, 96usize);
            let tile_bytes = rows * cols * 2;
            let idx = place % SIERRA_SITES.len();
            let start = idx * tile_bytes;
            let slice = bytes.get(start..start + tile_bytes)?;
            let vals = decode_i16le_slice(slice, 1.0, 0.0, None);
            CachedGrid::new(
                format!("{} // USGS 3DEP Terrain", SIERRA_SITES[idx].1),
                "m",
                rows,
                cols,
                vals,
            )
        }
        "mars_relief" => {
            let site = mola_sites().get(place % 2)?;
            let vals: Vec<f32> = site.metres.iter().map(|&m| f32::from(m)).collect();
            let title = if place.is_multiple_of(2) {
                "Olympus Mons // MOLA 16-ppd"
            } else {
                "Hebes Chasma // MOLA 16-ppd"
            };
            CachedGrid::new(
                title,
                "m",
                site.view.rows as usize,
                site.view.cols as usize,
                vals,
            )
        }
        "mars_impact" => {
            let bytes = read_fixture_bytes("mars_impact/crater-3m.i16le")?;
            let (rows, cols) = (144usize, 144usize);
            if bytes.len() < rows * cols * 2 {
                return None;
            }
            let vals = decode_i16le_slice(&bytes[..rows * cols * 2], 0.01, -3940.0, None);
            CachedGrid::new(
                "S1094b Impact Crater // MRO HiRISE 3m DTM",
                "m",
                rows,
                cols,
                vals,
            )
        }
        "merced" => {
            let bytes = read_fixture_bytes("merced/merced-3dep-120x60.i16le")?;
            let (rows, cols) = (60usize, 120usize);
            if bytes.len() < rows * cols * 2 {
                return None;
            }
            let vals = decode_i16le_slice(&bytes[..rows * cols * 2], 1.0, 0.0, None);
            CachedGrid::new("Yosemite Merced Valley // USGS 3DEP", "m", rows, cols, vals)
        }
        "solar_radio" => {
            let rel = if place.is_multiple_of(2) {
                "solar_radio/rad2-20240515.bin"
            } else {
                "solar_radio/rad2-20240511.bin"
            };
            let bytes = read_fixture_bytes(rel)?;
            if bytes.len() < 16 || &bytes[0..4] != b"RAD2" {
                return None;
            }
            let minutes = u16::from_le_bytes([bytes[4], bytes[5]]) as usize;
            let channels = u16::from_le_bytes([bytes[6], bytes[7]]) as usize;
            let bg_off = 16 + channels * 4;
            let data_off = bg_off + channels * 4;
            if bytes.len() < data_off + minutes * channels * 5 {
                return None;
            }
            let bg: Vec<f32> = bytes[bg_off..data_off]
                .as_chunks::<4>()
                .0
                .iter()
                .map(|&c| f32::from_le_bytes(c))
                .collect();
            let mut vals = Vec::with_capacity(minutes * channels);
            for m in 0..minutes {
                for (ch, &bg_val) in bg.iter().enumerate().take(channels) {
                    let off = data_off + (m * channels + ch) * 5;
                    let med = f32::from_le_bytes([
                        bytes[off],
                        bytes[off + 1],
                        bytes[off + 2],
                        bytes[off + 3],
                    ]);
                    let cnt = bytes[off + 4];
                    let db = if cnt > 0 && med > 0.0 && bg_val > 0.0 {
                        (10.0 * (med / bg_val).log10()).clamp(-3.0, 28.0)
                    } else {
                        0.0
                    };
                    vals.push(db);
                }
            }
            let label = if place.is_multiple_of(2) {
                "Wind/WAVES RAD2 // 2024-05-15 X-Flare Type II"
            } else {
                "Wind/WAVES RAD2 // 2024-05-11 G5 Storm"
            };
            CachedGrid::new(label, "dB", minutes, channels, vals)
        }
        "solar_butterfly" => {
            let bytes = read_fixture_bytes("solar_butterfly/solar-butterfly.cbf")?;
            if bytes.len() < 10 || &bytes[0..4] != b"CBF1" {
                return None;
            }
            let rot_count = u16::from_le_bytes([bytes[6], bytes[7]]) as usize;
            let bins = u16::from_le_bytes([bytes[8], bytes[9]]) as usize;
            if bytes.len() < 10 + rot_count * bins * 2 {
                return None;
            }
            // Transpose to rows = 50 latitude bins (north-to-south), cols = 477 4-rotation bins
            // so spectrogram aspect ratio is crisp and immediately renderable in 2D and 3D!
            let step = 4usize;
            let cols = rot_count.div_ceil(step);
            let mut vals = vec![0.0f32; bins * cols];
            for rot in 0..rot_count {
                let col = rot / step;
                for b in 0..bins {
                    let off = 10 + (rot * bins + b) * 2;
                    let raw = u16::from_le_bytes([bytes[off], bytes[off + 1]]) as f32;
                    let row = bins - 1 - b;
                    vals[row * cols + col] = vals[row * cols + col].max(raw);
                }
            }
            CachedGrid::new(
                "NASA Marshall Carrington Sunspot Butterfly (1874-2016)",
                "uHem",
                bins,
                cols,
                vals,
            )
        }
        "polar_ice" => {
            const FILES: &[(&str, &str)] = &[
                (
                    "polar_ice/N-20230501.pice",
                    "Arctic Sea Ice Concentration (2023-05-01)",
                ),
                (
                    "polar_ice/S-20230501.pice",
                    "Antarctic Sea Ice Concentration (2023-05-01)",
                ),
                (
                    "polar_ice/N-20230916.pice",
                    "Arctic Minimum Concentration (2023-09-16)",
                ),
                (
                    "polar_ice/S-20230916.pice",
                    "Antarctic Maximum Concentration (2023-09-16)",
                ),
                (
                    "polar_ice/N-20120916.pice",
                    "Arctic Record Minimum (2012-09-16)",
                ),
                (
                    "polar_ice/S-20120916.pice",
                    "Antarctic Concentration (2012-09-16)",
                ),
            ];
            let (rel, label) = FILES[place % FILES.len()];
            let compressed = read_fixture_bytes(rel)?;
            if compressed.len() < 6 || &compressed[0..5] != b"PICE\x01" {
                return None;
            }
            let raw = try_inflate_zlib(&compressed[5..]).ok()?;
            if raw.len() < 14 {
                return None;
            }
            let full_cols = u16::from_le_bytes([raw[0], raw[1]]) as usize;
            let full_rows = u16::from_le_bytes([raw[2], raw[3]]) as usize;
            if raw.len() < 14 + full_cols * full_rows * 2 {
                return None;
            }
            // Downsample 2x2 (max ice concentration) to ~224x152 for crisp real-time 3D/2D rendering
            let rows = full_rows / 2;
            let cols = full_cols / 2;
            let mut vals = Vec::with_capacity(rows * cols);
            for r in 0..rows {
                for c in 0..cols {
                    let mut best = 0.0f32;
                    for dr in 0..2 {
                        for dc in 0..2 {
                            let idx = (r * 2 + dr) * full_cols + (c * 2 + dc);
                            let off = 14 + idx * 2;
                            let code = u16::from_le_bytes([raw[off], raw[off + 1]]);
                            if code <= 1000 {
                                best = best.max(f32::from(code) * 0.1);
                            }
                        }
                    }
                    vals.push(best);
                }
            }
            CachedGrid::new(label, "%", rows, cols, vals)
        }
        "auroral_oval" => {
            let (rows, cols) = (91usize, 180usize);
            let sun = subsolar_vec(1_798_574_400);
            let north_pole = direction(MAG_NORTH.0, MAG_NORTH.1);
            let south_pole = direction(MAG_SOUTH.0, MAG_SOUTH.1);
            let mut vals = Vec::with_capacity(rows * cols);
            for r in 0..rows {
                let lat = 90.0 - (r as f64) * 2.0;
                for c in 0..cols {
                    let lon = -180.0 + (c as f64) * 2.0;
                    let p = direction(lat, lon);
                    let night_boost = (-dot(p, sun)).clamp(-0.3, 1.0);
                    let colat_n = dot(p, north_pole).clamp(-1.0, 1.0).acos().to_degrees();
                    let colat_s = dot(p, south_pole).clamp(-1.0, 1.0).acos().to_degrees();
                    let center = 21.5 + 3.2 * night_boost;
                    let band_n = (-0.5 * ((colat_n - center) / 4.2).powi(2)).exp();
                    let band_s = (-0.5 * ((colat_s - center) / 4.4).powi(2)).exp();
                    let amp = 58.0 + 34.0 * night_boost.max(0.0);
                    vals.push(((band_n.max(band_s)) * amp) as f32);
                }
            }
            CachedGrid::new(
                "NOAA OVATION Geomagnetic Aurora Probability",
                "%",
                rows,
                cols,
                vals,
            )
        }
        "radio_absorption" => {
            let mut snap = Snapshot::default();
            worlddata_sources::providers::demo_drap(&mut snap, 0x98C7_2026);
            let drap = snap.drap?;
            let vals: Vec<f32> = drap.cells.iter().map(|&v| f32::from(v) * 0.1).collect();
            CachedGrid::new(
                "NOAA SWPC D-RAP Global HF Absorption",
                "MHz",
                DRAP_H,
                DRAP_W,
                vals,
            )
        }
        "weather_radar" => {
            let (rows, cols) = (90usize, 180usize);
            let centers = [
                (23.5f64, -71.0f64, 58.0f64, 9.5f64),
                (17.8, 129.5, 62.0, 10.5),
                (44.0, -34.0, 44.0, 14.0),
                (-19.5, 74.0, 51.0, 9.0),
                (36.5, -94.0, 47.0, 8.0),
            ];
            let mut vals = Vec::with_capacity(rows * cols);
            for r in 0..rows {
                let lat = 89.0 - (r as f64) * 2.0;
                for c in 0..cols {
                    let lon = -179.0 + (c as f64) * 2.0;
                    let mut dbz = 0.0f64;
                    for &(clat, clon, peak, rad) in &centers {
                        let dlat = lat - clat;
                        let dlon = wrap_lon(lon - clon) * lat.to_radians().cos().max(0.25);
                        let dist = (dlat * dlat + dlon * dlon).sqrt();
                        let spiral = ((dlon.atan2(dlat) * 2.0 + dist * 0.55).sin() * 0.25 + 0.75)
                            .clamp(0.2, 1.0);
                        let ring = if dist < 1.8 {
                            0.35
                        } else {
                            (-0.5 * ((dist - 2.4) / rad).powi(2)).exp()
                        };
                        dbz = dbz.max(peak * ring * spiral);
                    }
                    vals.push(if dbz >= 5.0 { dbz as f32 } else { 0.0 });
                }
            }
            CachedGrid::new(
                "Global Composite Doppler Reflectivity",
                "dBZ",
                rows,
                cols,
                vals,
            )
        }
        "kilauea_pressure" => {
            let bytes = read_fixture_bytes("kilauea_pressure/pressure-db10.i16le")?;
            let (rows, cols) = (96usize, 116usize);
            let tile = rows * cols * 2;
            let idx = place % 8;
            let slice = bytes.get(idx * tile..(idx + 1) * tile)?;
            let vals = decode_i16le_slice(slice, 0.01, 0.0, Some(i16::MIN));
            CachedGrid::new(
                "Volcano Infrasound Power Spectrum",
                "dB Pa^2/Hz",
                rows,
                cols,
                vals,
            )
        }
        "enso_replay" => {
            let year_file = [
                "enso_replay/2023.bin",
                "enso_replay/2015.bin",
                "enso_replay/1997.bin",
            ][place % 3];
            let obs = read_fixture_bytes(year_file)?;
            let clim = read_fixture_bytes("enso_replay/climatology.bin")?;
            let (months, rows, cols) = (7usize, 29usize, 84usize);
            let plane = rows * cols;
            if obs.len() < months * plane * 2 || clim.len() < months * plane * 2 {
                return None;
            }
            // Peak winter month index 3 (December) SST anomaly
            let m_off = 3 * plane * 2;
            let mut vals = Vec::with_capacity(plane);
            for i in 0..plane {
                let a = i16::from_le_bytes([obs[m_off + i * 2], obs[m_off + i * 2 + 1]]);
                let b = i16::from_le_bytes([clim[m_off + i * 2], clim[m_off + i * 2 + 1]]);
                if a == i16::MIN || b == i16::MIN {
                    vals.push(0.0);
                } else {
                    vals.push(f32::from(a - b) * 0.01);
                }
            }
            CachedGrid::new(
                "NOAA ERSSTv6 Tropical Pacific SST Anomaly",
                "deg C",
                rows,
                cols,
                vals,
            )
        }
        "subsurface_lab" => {
            let bytes = read_fixture_bytes("rimfax/sol-00909.rf09")?;
            if bytes.len() < 8 || &bytes[0..4] != b"RF09" {
                return None;
            }
            let cols = u16::from_le_bytes([bytes[4], bytes[5]]) as usize;
            let rows = u16::from_le_bytes([bytes[6], bytes[7]]) as usize;
            let raw = try_inflate_zlib(&bytes[8..]).ok()?;
            if raw.len() < rows * cols {
                return None;
            }
            let vals: Vec<f32> = raw[..rows * cols]
                .iter()
                .map(|&b| f32::from(b >> 4) + f32::from(b & 0x0f) * 0.25)
                .collect();
            CachedGrid::new(
                "Perseverance RIMFAX Sol 909 Jezero GPR Radargram",
                "dB-rel",
                rows,
                cols,
                vals,
            )
        }
        "tortugas_cutaway" => {
            let raw = read_fixture_zlib("tortugas_cutaway/surface-stats.z")?;
            // 3 classes x 3600 cells (60x60) x 4 i16 (count, p10, p50, p90 cm)
            let (rows, cols) = (60usize, 60usize);
            let class_bytes = rows * cols * 8;
            if raw.len() < class_bytes * 3 {
                return None;
            }
            let mut vals = Vec::with_capacity(rows * cols);
            for i in 0..(rows * cols) {
                // Blend ground (class 0) and bathymetric seafloor (class 1) p50 height in metres
                let mut h = 0.0f32;
                for cl in [0usize, 1, 2] {
                    let base = cl * class_bytes + i * 8;
                    let cnt = u16::from_le_bytes([raw[base], raw[base + 1]]);
                    if cnt > 0 {
                        let p50_cm = i16::from_le_bytes([raw[base + 4], raw[base + 5]]);
                        h = f32::from(p50_cm) * 0.01;
                        break;
                    }
                }
                vals.push(h);
            }
            CachedGrid::new(
                "Dry Tortugas Garden Key Topobathymetric Lidar",
                "m NAVD88",
                rows,
                cols,
                vals,
            )
        }
        "wave_spectrum" => {
            let rel = if place.is_multiple_of(2) {
                "wave_spectrum/wind.csv"
            } else {
                "wave_spectrum/swell.csv"
            };
            let text = read_fixture_string(rel)?;
            let mut lines = text.lines();
            let header: Vec<&str> = lines.next()?.split(',').collect();
            if header.len() <= 8 {
                return None;
            }
            let cols = header.len() - 8;
            let mut vals = Vec::new();
            let mut rows = 0usize;
            for line in lines {
                let fields: Vec<&str> = line.split(',').collect();
                if fields.len() < header.len() {
                    continue;
                }
                for f in &fields[8..8 + cols] {
                    vals.push(f.parse::<f32>().unwrap_or(0.0));
                }
                rows += 1;
            }
            CachedGrid::new(
                "NDBC 46026 Wave Variance Spectral Density",
                "m^2/Hz",
                rows,
                cols,
                vals,
            )
        }
        _ => None,
    }
}
