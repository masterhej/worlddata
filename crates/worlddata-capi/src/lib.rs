// SPDX-License-Identifier: MIT OR Apache-2.0
#![allow(clippy::missing_safety_doc)]
//! Panic-safe C99 Foreign Function Interface (`worlddata-capi`) wrapping the
//! complete 224-channel WorldData catalog, static vector map layers, unified
//! places directory, host telemetry, flagship scientific fixtures, and
//! live/demo telemetry engine. Full C pointer/ownership contracts are specified
//! in `include/worlddata_capi.h`.

#[global_allocator]
static ALLOC: std::alloc::System = std::alloc::System;

mod archives;
mod archives_standalone;
mod catalog;
mod engine;
mod fixtures;
mod maps_places;
mod obs_tables;
mod snapshot_model;
mod snapshots;
pub mod types;

use crate::catalog::catalog;
use crate::engine::WdEngine;
use crate::fixtures::{grid_fixture_get, mola_sites, saturn_uvis};
use crate::maps_places::{countries, map_layers, places};
use crate::snapshot_model::WdSnapshot;
use crate::types::*;
use std::ffi::c_char;
use std::panic::{AssertUnwindSafe, catch_unwind};

fn ffi_guard<T>(fallback: T, f: impl FnOnce() -> T) -> T {
    catch_unwind(AssertUnwindSafe(f)).unwrap_or(fallback)
}

/* =========================================================================
 * 1. Engine Lifecycle & Polling
 * ========================================================================= */

#[unsafe(no_mangle)]
pub extern "C" fn wd_abi_version() -> u32 {
    ffi_guard(WD_ABI_VERSION, || WD_ABI_VERSION)
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_engine_create(cfg: *const WdConfig) -> *mut WdEngine {
    ffi_guard(std::ptr::null_mut(), || {
        let cfg_val = if cfg.is_null() {
            None
        } else {
            Some(unsafe { *cfg })
        };
        Box::into_raw(Box::new(WdEngine::new(cfg_val)))
    })
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_engine_destroy(engine: *mut WdEngine) {
    ffi_guard((), || {
        if !engine.is_null() {
            drop(unsafe { Box::from_raw(engine) });
        }
    });
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_engine_set_mode(engine: *mut WdEngine, mode: u32) {
    ffi_guard((), || {
        if let Some(eng) = unsafe { engine.as_ref() } {
            eng.set_mode(mode);
        }
    });
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_engine_mode(engine: *const WdEngine) -> u32 {
    ffi_guard(WD_MODE_DEMO, || {
        unsafe { engine.as_ref() }.map_or(WD_MODE_DEMO, WdEngine::mode)
    })
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_engine_set_commercial_only(engine: *mut WdEngine, commercial_only: u8) {
    ffi_guard((), || {
        if let Some(eng) = unsafe { engine.as_ref() } {
            eng.set_commercial_only(commercial_only != 0);
        }
    });
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_engine_commercial_only(engine: *const WdEngine) -> u8 {
    ffi_guard(0, || {
        unsafe { engine.as_ref() }.map_or(0, |e| u8::from(e.commercial_only()))
    })
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_engine_subscribe(
    engine: *mut WdEngine,
    channel_key: *const c_char,
    place_index: i32,
) {
    ffi_guard((), || {
        let (Some(eng), Some(key)) = (unsafe { engine.as_ref() }, unsafe { cstr_opt(channel_key) })
        else {
            return;
        };
        eng.subscribe(key, place_index);
    });
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_engine_unsubscribe_all(engine: *mut WdEngine) {
    ffi_guard((), || {
        if let Some(eng) = unsafe { engine.as_ref() } {
            eng.unsubscribe_all();
        }
    });
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_engine_request_poll(engine: *mut WdEngine, channel_key: *const c_char) {
    ffi_guard((), || {
        let (Some(eng), Some(key)) = (unsafe { engine.as_ref() }, unsafe { cstr_opt(channel_key) })
        else {
            return;
        };
        eng.request_poll(key);
    });
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_engine_poll_dirty(
    engine: *mut WdEngine,
    out_indices: *mut u32,
    cap: u32,
) -> u32 {
    ffi_guard(0, || {
        let Some(eng) = (unsafe { engine.as_ref() }) else {
            return 0;
        };
        if out_indices.is_null() || cap == 0 {
            return 0;
        }
        let slice = unsafe { std::slice::from_raw_parts_mut(out_indices, cap as usize) };
        eng.poll_dirty(slice)
    })
}

/* =========================================================================
 * 2. Static Zero-Copy Catalog
 * ========================================================================= */

#[unsafe(no_mangle)]
pub extern "C" fn wd_domain_count() -> u32 {
    ffi_guard(0, || catalog().domain_count())
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_domain_get(idx: u32, out: *mut WdDomain) -> i32 {
    ffi_guard(WD_ERR, || {
        if out.is_null() {
            return WD_ERR;
        }
        match catalog().domain_get(idx) {
            Some(v) => {
                unsafe { *out = v };
                WD_OK
            }
            None => WD_ERR,
        }
    })
}

#[unsafe(no_mangle)]
pub extern "C" fn wd_topic_count() -> u32 {
    ffi_guard(0, || catalog().topic_count())
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_topic_get(idx: u32, out: *mut WdTopic) -> i32 {
    ffi_guard(WD_ERR, || {
        if out.is_null() {
            return WD_ERR;
        }
        match catalog().topic_get(idx) {
            Some(v) => {
                unsafe { *out = v };
                WD_OK
            }
            None => WD_ERR,
        }
    })
}

#[unsafe(no_mangle)]
pub extern "C" fn wd_collection_count() -> u32 {
    ffi_guard(0, || catalog().collection_count())
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_collection_get(idx: u32, out: *mut WdCollection) -> i32 {
    ffi_guard(WD_ERR, || {
        if out.is_null() {
            return WD_ERR;
        }
        match catalog().collection_get(idx) {
            Some(v) => {
                unsafe { *out = v };
                WD_OK
            }
            None => WD_ERR,
        }
    })
}

#[unsafe(no_mangle)]
pub extern "C" fn wd_provider_count() -> u32 {
    ffi_guard(0, || catalog().provider_count())
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_provider_get(idx: u32, out: *mut WdProvider) -> i32 {
    ffi_guard(WD_ERR, || {
        if out.is_null() {
            return WD_ERR;
        }
        match catalog().provider_get(idx) {
            Some(v) => {
                unsafe { *out = v };
                WD_OK
            }
            None => WD_ERR,
        }
    })
}

#[unsafe(no_mangle)]
pub extern "C" fn wd_channel_count() -> u32 {
    ffi_guard(0, || catalog().channel_count())
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_channel_get(idx: u32, out: *mut WdChannel) -> i32 {
    ffi_guard(WD_ERR, || {
        if out.is_null() {
            return WD_ERR;
        }
        match catalog().channel_get(idx) {
            Some(v) => {
                unsafe { *out = v };
                WD_OK
            }
            None => WD_ERR,
        }
    })
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_channel_find(key: *const c_char) -> i32 {
    ffi_guard(WD_ERR, || {
        let Some(k) = (unsafe { cstr_opt(key) }) else {
            return WD_ERR;
        };
        catalog().channel_find(k).map_or(WD_ERR, |i| i as i32)
    })
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_channel_search(
    query: *const c_char,
    facet: u32,
    sort_mode: u32,
    out_indices: *mut u32,
    cap: u32,
) -> u32 {
    unsafe { wd_channel_search_ex(query, facet, sort_mode, 0, out_indices, cap) }
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_channel_search_ex(
    query: *const c_char,
    facet: u32,
    sort_mode: u32,
    commercial_only: u8,
    out_indices: *mut u32,
    cap: u32,
) -> u32 {
    ffi_guard(0, || {
        let q = unsafe { cstr_opt(query) }.unwrap_or("");
        let hits = catalog().channel_search(q, facet, sort_mode, commercial_only != 0);
        if out_indices.is_null() {
            return if cap == 0 { hits.len() as u32 } else { 0 };
        }
        let n = hits.len().min(cap as usize);
        let dst = unsafe { std::slice::from_raw_parts_mut(out_indices, n) };
        dst.copy_from_slice(&hits[..n]);
        n as u32
    })
}

/* =========================================================================
 * 3. Static Vector Map Layers & Countries
 * ========================================================================= */

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_map_layer_get(
    layer_id: u32,
    out_pts: *mut *const WdGeoPt,
    out_pt_count: *mut u32,
    out_poly_offsets: *mut *const u32,
    out_poly_count: *mut u32,
) -> i32 {
    ffi_guard(WD_ERR, || {
        if out_pts.is_null()
            || out_pt_count.is_null()
            || out_poly_offsets.is_null()
            || out_poly_count.is_null()
        {
            return WD_ERR;
        }
        let layers = map_layers();
        let csr = match layer_id {
            WD_MAP_LAYER_COASTLINES => &layers.coastlines,
            WD_MAP_LAYER_BORDERS => &layers.borders,
            WD_MAP_LAYER_PLATES => &layers.plates,
            _ => return WD_ERR,
        };
        unsafe {
            *out_pts = csr.pts.as_ptr();
            *out_pt_count = csr.pts.len() as u32;
            *out_poly_offsets = csr.offsets.as_ptr();
            *out_poly_count = csr.offsets.len().saturating_sub(1) as u32;
        }
        WD_OK
    })
}

#[unsafe(no_mangle)]
pub extern "C" fn wd_country_count() -> u32 {
    ffi_guard(0, || countries().count())
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_country_get(idx: u32, out: *mut WdCountry) -> i32 {
    ffi_guard(WD_ERR, || {
        if out.is_null() {
            return WD_ERR;
        }
        match countries().get(idx) {
            Some(v) => {
                unsafe { *out = v };
                WD_OK
            }
            None => WD_ERR,
        }
    })
}

/* =========================================================================
 * 4. Unified Places Directory & Haversine Nearby Search
 * ========================================================================= */

#[unsafe(no_mangle)]
pub extern "C" fn wd_place_count() -> u32 {
    ffi_guard(0, || places().count())
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_place_get(idx: u32, out: *mut WdPlace) -> i32 {
    ffi_guard(WD_ERR, || {
        if out.is_null() {
            return WD_ERR;
        }
        match places().get(idx) {
            Some(v) => {
                unsafe { *out = v };
                WD_OK
            }
            None => WD_ERR,
        }
    })
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_place_search(
    channel_key_or_null: *const c_char,
    query: *const c_char,
    out_indices: *mut u32,
    cap: u32,
) -> u32 {
    ffi_guard(0, || {
        let ch = unsafe { cstr_opt(channel_key_or_null) };
        let q = unsafe { cstr_opt(query) }.unwrap_or("");
        let hits = places().search(ch, q);
        if out_indices.is_null() {
            return if cap == 0 { hits.len() as u32 } else { 0 };
        }
        let n = hits.len().min(cap as usize);
        let dst = unsafe { std::slice::from_raw_parts_mut(out_indices, n) };
        dst.copy_from_slice(&hits[..n]);
        n as u32
    })
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_place_nearby(
    lat: f64,
    lon: f64,
    max_km: f64,
    channel_key_or_null: *const c_char,
    out_indices: *mut u32,
    out_dist_km: *mut f64,
    cap: u32,
) -> u32 {
    ffi_guard(0, || {
        let ch = unsafe { cstr_opt(channel_key_or_null) };
        let hits = places().nearby(lat, lon, max_km, ch);
        if out_indices.is_null() {
            return if cap == 0 { hits.len() as u32 } else { 0 };
        }
        let n = hits.len().min(cap as usize);
        let dst_idx = unsafe { std::slice::from_raw_parts_mut(out_indices, n) };
        for (i, &(idx, _)) in hits[..n].iter().enumerate() {
            dst_idx[i] = idx;
        }
        if !out_dist_km.is_null() {
            let dst_dist = unsafe { std::slice::from_raw_parts_mut(out_dist_km, n) };
            for (i, &(_, d)) in hits[..n].iter().enumerate() {
                dst_dist[i] = d;
            }
        }
        n as u32
    })
}

/* =========================================================================
 * 5. Real Host & Hardware Telemetry
 * ========================================================================= */

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_host_metrics_get(
    engine: *mut WdEngine,
    tick: u64,
    out: *mut WdHostMetrics,
) -> i32 {
    ffi_guard(WD_ERR, || {
        if out.is_null() {
            return WD_ERR;
        }
        let out_ref = unsafe { &mut *out };
        if let Some(eng) = unsafe { engine.as_ref() } {
            eng.host_metrics(tick, out_ref)
        } else {
            let snap = worlddata_sources::metrics::demo::snapshot(
                0x98C7_BE98_2026_0001,
                1_798_574_400u64.wrapping_add(tick),
            );
            if let Some(host) = &snap.host {
                crate::snapshots::fill_host_metrics(host, out_ref);
                WD_OK
            } else {
                WD_ERR
            }
        }
    })
}

/* =========================================================================
 * 6. Flagship Scientific Binary Fixtures
 * ========================================================================= */

#[unsafe(no_mangle)]
pub extern "C" fn wd_mola_site_count() -> u32 {
    ffi_guard(0, || mola_sites().len() as u32)
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_mola_get(site_idx: u32, out: *mut WdMolaView) -> i32 {
    ffi_guard(WD_ERR, || {
        if out.is_null() {
            return WD_ERR;
        }
        match mola_sites().get(site_idx as usize) {
            Some(site) => {
                unsafe { *out = site.view };
                WD_OK
            }
            None => WD_ERR,
        }
    })
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_saturn_uvis_get(out: *mut WdSaturnView) -> i32 {
    ffi_guard(WD_ERR, || {
        if out.is_null() {
            return WD_ERR;
        }
        match saturn_uvis() {
            Some(sat) => {
                unsafe { *out = sat.view };
                WD_OK
            }
            None => WD_ERR,
        }
    })
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_grid_fixture_get(
    channel_key: *const c_char,
    place_idx: i32,
    out: *mut WdGridView,
) -> i32 {
    ffi_guard(WD_ERR, || {
        if out.is_null() {
            return WD_ERR;
        }
        let Some(key) = (unsafe { cstr_opt(channel_key) }) else {
            return WD_ERR;
        };
        match grid_fixture_get(key, place_idx) {
            Some(grid) => {
                unsafe { *out = grid.view() };
                WD_OK
            }
            None => WD_ERR,
        }
    })
}

/* =========================================================================
 * 7. Universal 224-Channel Normalized Snapshot API
 * ========================================================================= */

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_channel_snapshot_acquire(
    engine: *mut WdEngine,
    channel_key: *const c_char,
    place_idx: i32,
    tick: u64,
) -> *mut WdSnapshot {
    ffi_guard(std::ptr::null_mut(), || {
        let (Some(eng), Some(key)) = (unsafe { engine.as_ref() }, unsafe { cstr_opt(channel_key) })
        else {
            return std::ptr::null_mut();
        };
        match eng.acquire_snapshot(key, place_idx, tick) {
            Some(snap) => Box::into_raw(Box::new(snap)),
            None => std::ptr::null_mut(),
        }
    })
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_snapshot_release(snap: *mut WdSnapshot) {
    ffi_guard((), || {
        if !snap.is_null() {
            drop(unsafe { Box::from_raw(snap) });
        }
    });
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_snapshot_meta(
    snap: *const WdSnapshot,
    out: *mut WdSnapshotMeta,
) -> i32 {
    ffi_guard(WD_ERR, || {
        let (Some(s), false) = (unsafe { snap.as_ref() }, out.is_null()) else {
            return WD_ERR;
        };
        unsafe { *out = s.meta() };
        WD_OK
    })
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_snapshot_line(snap: *const WdSnapshot, idx: u32) -> *const c_char {
    ffi_guard(std::ptr::null(), || {
        let Some(s) = (unsafe { snap.as_ref() }) else {
            return std::ptr::null();
        };
        s.lines_c
            .get(idx as usize)
            .map_or(std::ptr::null(), |cs| cs.as_ptr())
    })
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_snapshot_marker(
    snap: *const WdSnapshot,
    idx: u32,
    out: *mut WdGeoMarker,
) -> i32 {
    ffi_guard(WD_ERR, || {
        let (Some(s), false) = (unsafe { snap.as_ref() }, out.is_null()) else {
            return WD_ERR;
        };
        match s.markers.get(idx as usize) {
            Some(&m) => {
                unsafe { *out = m };
                WD_OK
            }
            None => WD_ERR,
        }
    })
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn wd_snapshot_series(
    snap: *const WdSnapshot,
    idx: u32,
    out: *mut WdSeriesView,
) -> i32 {
    ffi_guard(WD_ERR, || {
        let (Some(s), false) = (unsafe { snap.as_ref() }, out.is_null()) else {
            return WD_ERR;
        };
        match s.series.get(idx as usize) {
            Some(ser) => {
                unsafe { *out = ser.view() };
                WD_OK
            }
            None => WD_ERR,
        }
    })
}
