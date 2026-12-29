// SPDX-License-Identifier: MIT OR Apache-2.0
//! Exact `#[repr(C)]` FFI types matching `include/worlddata_capi.h`.

use std::ffi::{CStr, CString, c_char, c_void};

pub const WD_ABI_VERSION: u32 = 1;
pub const WD_OK: i32 = 0;
pub const WD_ERR: i32 = -1;

pub const WD_MODE_DEMO: u32 = 0;
pub const WD_MODE_LIVE: u32 = 1;

pub const WD_SOURCE_FEED: u32 = 0;
pub const WD_SOURCE_HYBRID: u32 = 1;
pub const WD_SOURCE_LOCAL: u32 = 2;
pub const WD_SOURCE_ARCHIVE: u32 = 3;
pub const WD_SOURCE_VISUAL: u32 = 4;
pub const WD_SOURCE_REFERENCE: u32 = 5;

pub const WD_TIER_FLAGSHIP: u32 = 0;
pub const WD_TIER_STANDARD: u32 = 1;
pub const WD_TIER_ARCHIVE_DEEP: u32 = 2;
pub const WD_TIER_UTILITY: u32 = 3;

pub const WD_FACET_ALL: u32 = 0;
pub const WD_FACET_LIVE: u32 = 1;
pub const WD_FACET_LOCAL: u32 = 2;
pub const WD_FACET_ARCHIVE: u32 = 3;
pub const WD_FACET_MAPPED: u32 = 4;
pub const WD_FACET_VISUAL: u32 = 5;

pub const WD_SORT_LOGICAL: u32 = 0;
pub const WD_SORT_BY_DOMAIN: u32 = 1;
pub const WD_SORT_ALPHABETICAL: u32 = 2;

pub const WD_MAP_LAYER_COASTLINES: u32 = 0;
pub const WD_MAP_LAYER_BORDERS: u32 = 1;
pub const WD_MAP_LAYER_PLATES: u32 = 2;

pub const WD_ARCHETYPE_GLOBE_GEO: u32 = 0;
pub const WD_ARCHETYPE_TIME_SERIES: u32 = 1;
pub const WD_ARCHETYPE_TERRAIN_3D: u32 = 2;
pub const WD_ARCHETYPE_SPECTROGRAM: u32 = 3;
pub const WD_ARCHETYPE_POLAR_DUAL: u32 = 4;
pub const WD_ARCHETYPE_SCATTER_ASTRO: u32 = 5;
pub const WD_ARCHETYPE_MARKET_FINANCE: u32 = 6;
pub const WD_ARCHETYPE_OPS_TELEMETRY: u32 = 7;
pub const WD_ARCHETYPE_WORLD_ATLAS: u32 = 8;

pub type WdWakeFn = Option<unsafe extern "C" fn(*mut c_void)>;

#[repr(C)]
#[derive(Clone, Copy)]
pub struct WdConfig {
    pub mode: u32,
    pub seed: u64,
    pub demo_epoch_unix: u64,
    pub commercial_only: u8,
    pub on_wake: WdWakeFn,
    pub on_wake_user: *mut c_void,
}

#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct WdDomain {
    pub id: *const c_char,
    pub label: *const c_char,
    pub short_name: *const c_char,
    pub order: u16,
    pub description: *const c_char,
}

#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct WdTopic {
    pub id: *const c_char,
    pub label: *const c_char,
    pub domain: *const c_char,
    pub domain_index: u32,
    pub order: u16,
}

#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct WdCollection {
    pub id: *const c_char,
    pub label: *const c_char,
    pub parents_csv: *const c_char,
    pub lead: *const c_char,
    pub order: u16,
    pub aliases: *const c_char,
}

#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct WdProvider {
    pub id: *const c_char,
    pub name: *const c_char,
    pub url: *const c_char,
    pub license: *const c_char,
    pub attribution: *const c_char,
    pub commercial_ok: u8,
    pub commercial_tier: *const c_char,
    pub commercial_note: *const c_char,
}

#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct WdChannel {
    pub key: *const c_char,
    pub title: *const c_char,
    pub short_name: *const c_char,
    pub domain: *const c_char,
    pub domain_index: u32,
    pub primary_collection: *const c_char,
    pub collections_csv: *const c_char,
    pub source_kind: u32,
    pub source_badge: *const c_char,
    pub tier: u32,
    pub rank: u16,
    pub mapped: u8,
    pub requires_key: u8,
    pub commercial_ok: u8,
    pub provider_id: *const c_char,
    pub provider_name: *const c_char,
    pub provider_license: *const c_char,
    pub provider_url: *const c_char,
    pub provider_attribution: *const c_char,
    pub aliases: *const c_char,
    pub description: *const c_char,
    pub measurement_note: *const c_char,
    pub reference_period: *const c_char,
    pub source_edition: *const c_char,
    pub atlas_ids_csv: *const c_char,
}

#[repr(C)]
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct WdGeoPt {
    pub lat: f32,
    pub lon: f32,
}

#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct WdCountry {
    pub code: *const c_char,
    pub name: *const c_char,
    pub lat: f32,
    pub lon: f32,
}

#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct WdPlace {
    pub id: *const c_char,
    pub name: *const c_char,
    pub region: *const c_char,
    pub channel_key: *const c_char,
    pub detail: *const c_char,
    pub url: *const c_char,
    pub lat: f64,
    pub lon: f64,
    pub has_coords: u8,
    pub channel_place_index: i32,
}

#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct WdHostMetrics {
    pub cpu_pct: f32,
    pub core_count: u32,
    pub core_pct: [f32; 64],
    pub mem_used_mb: f64,
    pub mem_total_mb: f64,
    pub swap_used_mb: f64,
    pub swap_total_mb: f64,
    pub gpu_load_pct: f32,
    pub gpu_vram_pct: f32,
    pub gpu_power_w: f32,
    pub gpu_temp_c: f32,
    pub net_rx_kbs: f64,
    pub net_tx_kbs: f64,
    pub disk_read_mbs: f64,
    pub disk_write_mbs: f64,
    pub load1: f32,
    pub load5: f32,
    pub load15: f32,
    pub process_count: u32,
    pub hostname: [c_char; 64],
    pub gpu_name: [c_char; 64],
}

impl Default for WdHostMetrics {
    fn default() -> Self {
        Self {
            cpu_pct: 0.0,
            core_count: 0,
            core_pct: [0.0; 64],
            mem_used_mb: 0.0,
            mem_total_mb: 0.0,
            swap_used_mb: 0.0,
            swap_total_mb: 0.0,
            gpu_load_pct: 0.0,
            gpu_vram_pct: 0.0,
            gpu_power_w: 0.0,
            gpu_temp_c: 0.0,
            net_rx_kbs: 0.0,
            net_tx_kbs: 0.0,
            disk_read_mbs: 0.0,
            disk_write_mbs: 0.0,
            load1: 0.0,
            load5: 0.0,
            load15: 0.0,
            process_count: 0,
            hostname: [0; 64],
            gpu_name: [0; 64],
        }
    }
}

#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct WdMolaLandmark {
    pub name: *const c_char,
    pub row: u16,
    pub col: u16,
    pub elev_m: i16,
    pub lat: f32,
    pub lon: f32,
}

impl Default for WdMolaLandmark {
    fn default() -> Self {
        Self {
            name: std::ptr::null(),
            row: 0,
            col: 0,
            elev_m: 0,
            lat: 0.0,
            lon: 0.0,
        }
    }
}

#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct WdMolaView {
    pub id: *const c_char,
    pub name: *const c_char,
    pub subtitle: *const c_char,
    pub rows: u32,
    pub cols: u32,
    pub min_m: i16,
    pub max_m: i16,
    pub metres: *const i16,
    pub observations: *const u16,
    pub landmark_count: u32,
    pub landmarks: [WdMolaLandmark; 8],
}

#[repr(C)]
#[derive(Clone, Copy, Debug, Default)]
pub struct WdSaturnSample {
    pub tdb_us: i64,
    pub radius_m: u32,
    pub solar_diam_m: u32,
    pub transparency_milli: i32,
    pub tau_e5: i32,
}

#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct WdSaturnView {
    pub count: u32,
    pub inner_m: u32,
    pub outer_m: u32,
    pub samples: *const WdSaturnSample,
}

#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct WdGridView {
    pub title: *const c_char,
    pub unit: *const c_char,
    pub rows: u32,
    pub cols: u32,
    pub min_val: f32,
    pub max_val: f32,
    pub values: *const f32,
}

#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct WdSnapshotMeta {
    pub channel_key: *const c_char,
    pub source_label: *const c_char,
    pub status_badge: *const c_char,
    pub error_msg: *const c_char,
    pub observed_unix: u64,
    pub archetype: u32,
    pub shape: *const c_char,
    pub line_count: u32,
    pub marker_count: u32,
    pub series_count: u32,
    pub grid_rows: u32,
    pub grid_cols: u32,
    pub grid_min: f32,
    pub grid_max: f32,
    pub grid_vals: *const f32,
}

#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct WdGeoMarker {
    pub lat: f32,
    pub lon: f32,
    pub alt_km: f32,
    pub value: f32,
    pub category: u32,
    pub label: [c_char; 64],
}

impl Default for WdGeoMarker {
    fn default() -> Self {
        Self {
            lat: 0.0,
            lon: 0.0,
            alt_km: 0.0,
            value: 0.0,
            category: 0,
            label: [0; 64],
        }
    }
}

impl WdGeoMarker {
    pub fn new(lat: f32, lon: f32, alt_km: f32, value: f32, category: u32, label: &str) -> Self {
        let mut out = Self {
            lat,
            lon,
            alt_km,
            value,
            category,
            label: [0; 64],
        };
        copy_cstr_buf(&mut out.label, label);
        out
    }
}

#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct WdSeriesView {
    pub name: *const c_char,
    pub unit: *const c_char,
    pub count: u32,
    pub x: *const f64,
    pub y: *const f64,
    pub min_y: f64,
    pub max_y: f64,
    pub latest_y: f64,
}

pub fn make_cstr(s: &str) -> CString {
    if s.as_bytes().contains(&0) {
        let clean: String = s.chars().filter(|&c| c != '\0').collect();
        CString::new(clean).unwrap_or_default()
    } else {
        CString::new(s).unwrap_or_default()
    }
}

/// Borrows a nullable C string pointer as UTF-8.
///
/// # Safety
/// If `ptr` is non-null, it must point to a valid NUL-terminated C string that
/// remains immutable for the lifetime `'a`.
pub unsafe fn cstr_opt<'a>(ptr: *const c_char) -> Option<&'a str> {
    if ptr.is_null() {
        None
    } else {
        unsafe { CStr::from_ptr(ptr) }.to_str().ok()
    }
}

pub fn copy_cstr_buf<const N: usize>(dst: &mut [c_char; N], src: &str) {
    dst.fill(0);
    if N == 0 {
        return;
    }
    let max_bytes = N - 1;
    let mut end = src.len().min(max_bytes);
    while end > 0 && !src.is_char_boundary(end) {
        end -= 1;
    }
    for (i, &b) in src.as_bytes()[..end].iter().enumerate() {
        dst[i] = if b == 0 { b' ' as c_char } else { b as c_char };
    }
}
