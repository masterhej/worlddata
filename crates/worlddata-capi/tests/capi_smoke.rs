// SPDX-License-Identifier: MIT OR Apache-2.0
//! Comprehensive C-ABI integration test suite verifying catalog metadata,
//! vector maps, global places + Haversine search, MOLA & Saturn UVIS binary
//! fixtures, 2D grid fixtures, host telemetry, and 100% 224/224 channel
//! snapshot coverage in `WD_MODE_DEMO`.

use std::ffi::{CStr, CString};
use worlddata_capi::types::*;
use worlddata_capi::*;

unsafe fn cstr_to_string(ptr: *const std::ffi::c_char) -> String {
    assert!(!ptr.is_null(), "expected non-null C string pointer");
    unsafe { CStr::from_ptr(ptr) }
        .to_str()
        .expect("valid UTF-8 C string")
        .to_string()
}

#[test]
fn catalog_counts_search_and_metadata_match_manifest() {
    assert_eq!(wd_abi_version(), 1);
    assert_eq!(wd_domain_count(), 7);
    assert_eq!(wd_topic_count(), 15);
    assert_eq!(wd_collection_count(), 70);
    assert_eq!(wd_provider_count(), 43);
    assert_eq!(wd_channel_count(), 224);

    unsafe {
        let mut dom = std::mem::zeroed::<WdDomain>();
        assert_eq!(wd_domain_get(0, &mut dom), WD_OK);
        assert!(!cstr_to_string(dom.id).is_empty());
        assert_eq!(wd_domain_get(99, &mut dom), WD_ERR);

        let mut top = std::mem::zeroed::<WdTopic>();
        assert_eq!(wd_topic_get(0, &mut top), WD_OK);
        assert!(!cstr_to_string(top.label).is_empty());

        let mut col = std::mem::zeroed::<WdCollection>();
        assert_eq!(wd_collection_get(0, &mut col), WD_OK);
        assert!(!cstr_to_string(col.id).is_empty());

        let mut prov = std::mem::zeroed::<WdProvider>();
        assert_eq!(wd_provider_get(0, &mut prov), WD_OK);
        assert!(!cstr_to_string(prov.name).is_empty());

        let radar_key = CString::new("weather_radar").unwrap();
        let radar_idx = wd_channel_find(radar_key.as_ptr());
        assert!(radar_idx >= 0);

        let mut ch = std::mem::zeroed::<WdChannel>();
        assert_eq!(wd_channel_get(radar_idx as u32, &mut ch), WD_OK);
        assert_eq!(cstr_to_string(ch.key), "weather_radar");
        assert_eq!(ch.source_kind, WD_SOURCE_FEED);
        assert_eq!(ch.tier, WD_TIER_FLAGSHIP);
        assert_eq!(ch.commercial_ok, 1);

        // Search all 224 in Logical order
        let mut indices = vec![0u32; 256];
        let empty = CString::new("").unwrap();
        let count = wd_channel_search(
            empty.as_ptr(),
            WD_FACET_ALL,
            WD_SORT_LOGICAL,
            indices.as_mut_ptr(),
            indices.len() as u32,
        );
        assert_eq!(count, 224);

        // First logical channel must be `globe`
        assert_eq!(wd_channel_get(indices[0], &mut ch), WD_OK);
        assert_eq!(cstr_to_string(ch.key), "globe");

        // Commercial-only filter must yield 220 channels
        let comm_count = wd_channel_search_ex(
            empty.as_ptr(),
            WD_FACET_ALL,
            WD_SORT_LOGICAL,
            1,
            indices.as_mut_ptr(),
            indices.len() as u32,
        );
        assert_eq!(comm_count, 220);

        // Keyword search
        let q_mola = CString::new("mola").unwrap();
        let hits = wd_channel_search(
            q_mola.as_ptr(),
            WD_FACET_ARCHIVE,
            WD_SORT_LOGICAL,
            indices.as_mut_ptr(),
            16,
        );
        assert!(hits >= 1);
        assert_eq!(wd_channel_get(indices[0], &mut ch), WD_OK);
        assert_eq!(cstr_to_string(ch.key), "mars_relief");
    }
}

#[test]
fn vector_maps_countries_and_places_directory_work() {
    unsafe {
        for layer_id in [
            WD_MAP_LAYER_COASTLINES,
            WD_MAP_LAYER_BORDERS,
            WD_MAP_LAYER_PLATES,
        ] {
            let mut pts: *const WdGeoPt = std::ptr::null();
            let mut pt_count = 0u32;
            let mut offsets: *const u32 = std::ptr::null();
            let mut poly_count = 0u32;
            assert_eq!(
                wd_map_layer_get(
                    layer_id,
                    &mut pts,
                    &mut pt_count,
                    &mut offsets,
                    &mut poly_count
                ),
                WD_OK
            );
            assert!(!pts.is_null() && !offsets.is_null());
            assert!(pt_count > 1000, "layer {layer_id} pt_count={pt_count}");
            assert!(poly_count > 100, "layer {layer_id} poly_count={poly_count}");
            let off_slice = std::slice::from_raw_parts(offsets, poly_count as usize + 1);
            assert_eq!(off_slice[0], 0);
            assert_eq!(off_slice[poly_count as usize], pt_count);
            let pt_slice = std::slice::from_raw_parts(pts, pt_count as usize);
            let mut min_lon = f32::INFINITY;
            let mut max_lon = f32::NEG_INFINITY;
            for p in pt_slice {
                assert!(
                    (-90.5..=90.5).contains(&p.lat) && (-180.5..=180.5).contains(&p.lon),
                    "layer {layer_id} out-of-range pt ({}, {})",
                    p.lat,
                    p.lon
                );
                min_lon = min_lon.min(p.lon);
                max_lon = max_lon.max(p.lon);
            }
            assert!(
                max_lon - min_lon > 300.0,
                "layer {layer_id} expected global longitude span, got {min_lon}..{max_lon}"
            );
        }

        let n_countries = wd_country_count();
        assert!(n_countries > 150, "got {n_countries} countries");
        let mut country = std::mem::zeroed::<WdCountry>();
        assert_eq!(wd_country_get(0, &mut country), WD_OK);
        assert_eq!(cstr_to_string(country.code).len(), 2);
        assert!(!cstr_to_string(country.name).is_empty());

        let n_places = wd_place_count();
        assert!(n_places >= 500, "got {n_places} places");
        let mut pl = std::mem::zeroed::<WdPlace>();
        assert_eq!(wd_place_get(0, &mut pl), WD_OK);
        assert!(!cstr_to_string(pl.name).is_empty());

        // Keyword search & Haversine nearby around San Francisco (37.7749, -122.4194)
        let q_sf = CString::new("San Francisco").unwrap();
        let mut hits = [0u32; 32];
        let found = wd_place_search(std::ptr::null(), q_sf.as_ptr(), hits.as_mut_ptr(), 32);
        assert!(found >= 1);

        let mut nearby_idx = [0u32; 16];
        let mut nearby_km = [0.0f64; 16];
        let near = wd_place_nearby(
            37.7749,
            -122.4194,
            150.0,
            std::ptr::null(),
            nearby_idx.as_mut_ptr(),
            nearby_km.as_mut_ptr(),
            16,
        );
        assert!(
            near >= 3,
            "expected >=3 places within 150km of SF, got {near}"
        );
        assert!(nearby_km[0] <= nearby_km[1]);
        assert!(nearby_km[0] < 30.0);
    }
}

#[test]
fn flagship_mola_saturn_uvis_and_2d_grid_fixtures_decode_cleanly() {
    assert_eq!(wd_mola_site_count(), 2);
    unsafe {
        for site_idx in 0..2u32 {
            let mut mola = std::mem::zeroed::<WdMolaView>();
            assert_eq!(wd_mola_get(site_idx, &mut mola), WD_OK);
            assert!(mola.rows >= 96 && mola.cols >= 128);
            assert!(mola.max_m > mola.min_m);
            assert!(!mola.metres.is_null() && !mola.observations.is_null());
            assert!(mola.landmark_count >= 4);
        }

        let mut sat = std::mem::zeroed::<WdSaturnView>();
        assert_eq!(wd_saturn_uvis_get(&mut sat), WD_OK);
        assert_eq!(sat.count, 1811);
        assert!(sat.inner_m > 80_000_000 && sat.outer_m > 200_000_000);
        assert!(!sat.samples.is_null());
        let samples = std::slice::from_raw_parts(sat.samples, sat.count as usize);
        assert!(samples.iter().any(|s| s.tau_e5 > 50_000));

        for key in [
            "canyon_relief",
            "sierra_snow",
            "mars_impact",
            "solar_radio",
            "solar_butterfly",
            "polar_ice",
            "auroral_oval",
            "radio_absorption",
            "weather_radar",
        ] {
            let c_key = CString::new(key).unwrap();
            let mut grid = std::mem::zeroed::<WdGridView>();
            assert_eq!(
                wd_grid_fixture_get(c_key.as_ptr(), 0, &mut grid),
                WD_OK,
                "grid fixture failed for {key}"
            );
            assert!(
                grid.rows >= 16 && grid.cols >= 16,
                "{key} dims {}x{}",
                grid.rows,
                grid.cols
            );
            assert!(!grid.values.is_null());
            assert!(
                grid.max_val > grid.min_val,
                "{key} min={} max={}",
                grid.min_val,
                grid.max_val
            );
        }
    }
}

#[test]
fn all_224_channels_return_rich_valid_snapshots_and_host_metrics_in_demo_mode() {
    unsafe {
        let cfg = WdConfig {
            mode: WD_MODE_DEMO,
            seed: 0x1234_5678_9ABC_DEF0,
            demo_epoch_unix: 1_798_574_400,
            commercial_only: 0,
            on_wake: None,
            on_wake_user: std::ptr::null_mut(),
        };
        let engine = wd_engine_create(&cfg);
        assert!(!engine.is_null());
        assert_eq!(wd_engine_mode(engine), WD_MODE_DEMO);

        let mut hm = WdHostMetrics::default();
        assert_eq!(wd_host_metrics_get(engine, 10, &mut hm), WD_OK);
        assert!(hm.cpu_pct > 0.0 && hm.cpu_pct <= 100.0);
        assert!(hm.core_count >= 4);
        assert!(hm.mem_total_mb > 1024.0 && hm.mem_used_mb > 0.0);
        assert!(hm.process_count > 10);
        assert!(!cstr_to_string(hm.hostname.as_ptr()).is_empty());

        let total = wd_channel_count();
        assert_eq!(total, 224);

        for idx in 0..total {
            let mut ch = std::mem::zeroed::<WdChannel>();
            assert_eq!(wd_channel_get(idx, &mut ch), WD_OK);
            let key = cstr_to_string(ch.key);

            let snap = wd_channel_snapshot_acquire(engine, ch.key, 0, 42);
            assert!(!snap.is_null(), "null snapshot for channel #{idx} '{key}'");

            let mut meta = std::mem::zeroed::<WdSnapshotMeta>();
            assert_eq!(wd_snapshot_meta(snap, &mut meta), WD_OK);
            assert_eq!(cstr_to_string(meta.channel_key), key);
            assert!(!cstr_to_string(meta.source_label).is_empty());
            assert!(!cstr_to_string(meta.status_badge).is_empty());
            assert!(meta.archetype <= WD_ARCHETYPE_WORLD_ATLAS);
            assert!(meta.line_count >= 1, "channel '{key}' returned 0 lines");

            let line0 = cstr_to_string(wd_snapshot_line(snap, 0));
            assert!(!line0.trim().is_empty(), "channel '{key}' had blank line 0");

            let has_grid = meta.grid_rows > 0 && meta.grid_cols > 0 && !meta.grid_vals.is_null();
            assert!(
                meta.series_count > 0 || meta.marker_count > 0 || has_grid,
                "channel '{key}' has no series, markers, or grid!"
            );

            for s_idx in 0..meta.series_count {
                let mut sv = std::mem::zeroed::<WdSeriesView>();
                assert_eq!(wd_snapshot_series(snap, s_idx, &mut sv), WD_OK);
                assert!(sv.count >= 1, "channel '{key}' series #{s_idx} is empty");
                assert!(!sv.x.is_null() && !sv.y.is_null());
                let xs = std::slice::from_raw_parts(sv.x, sv.count as usize);
                let ys = std::slice::from_raw_parts(sv.y, sv.count as usize);
                assert!(xs.iter().all(|v| v.is_finite()), "non-finite X in '{key}'");
                assert!(ys.iter().all(|v| v.is_finite()), "non-finite Y in '{key}'");
                assert!(sv.min_y <= sv.max_y);
            }

            for m_idx in 0..meta.marker_count.min(8) {
                let mut mk = WdGeoMarker::default();
                assert_eq!(wd_snapshot_marker(snap, m_idx, &mut mk), WD_OK);
                assert!(
                    (-90.0..=90.0).contains(&mk.lat),
                    "bad lat in '{key}': {}",
                    mk.lat
                );
                assert!(
                    (-180.0..=180.0).contains(&mk.lon),
                    "bad lon in '{key}': {}",
                    mk.lon
                );
            }

            if has_grid {
                let gslice = std::slice::from_raw_parts(
                    meta.grid_vals,
                    (meta.grid_rows as usize) * (meta.grid_cols as usize),
                );
                assert!(
                    gslice.iter().all(|v| v.is_finite()),
                    "non-finite grid cell in '{key}'"
                );
            }

            wd_snapshot_release(snap);
        }

        wd_engine_destroy(engine);
    }
}

#[test]
fn demo_determinism_commercial_guardrails_polling_and_null_safety() {
    unsafe {
        // Null-pointer safety across FFI entrypoints
        wd_engine_destroy(std::ptr::null_mut());
        wd_snapshot_release(std::ptr::null_mut());
        assert_eq!(wd_channel_find(std::ptr::null()), WD_ERR);
        assert!(wd_snapshot_line(std::ptr::null(), 0).is_null());
        assert_eq!(wd_domain_get(0, std::ptr::null_mut()), WD_ERR);
        assert_eq!(wd_mola_get(0, std::ptr::null_mut()), WD_ERR);
        assert_eq!(wd_saturn_uvis_get(std::ptr::null_mut()), WD_ERR);

        let cfg = WdConfig {
            mode: WD_MODE_DEMO,
            seed: 0xCAFE_BABE_2026_9898,
            demo_epoch_unix: 1_798_574_400,
            commercial_only: 0,
            on_wake: None,
            on_wake_user: std::ptr::null_mut(),
        };
        let engine = wd_engine_create(&cfg);
        assert!(!engine.is_null());

        // Determinism check on live-demo feed channel (`seismology`)
        let quakes_key = CString::new("seismology").unwrap();
        let s1 = wd_channel_snapshot_acquire(engine, quakes_key.as_ptr(), 0, 77);
        let s2 = wd_channel_snapshot_acquire(engine, quakes_key.as_ptr(), 0, 77);
        assert!(!s1.is_null() && !s2.is_null());
        assert_eq!(
            cstr_to_string(wd_snapshot_line(s1, 0)),
            cstr_to_string(wd_snapshot_line(s2, 0))
        );
        let mut sv1 = std::mem::zeroed::<WdSeriesView>();
        let mut sv2 = std::mem::zeroed::<WdSeriesView>();
        assert_eq!(wd_snapshot_series(s1, 0, &mut sv1), WD_OK);
        assert_eq!(wd_snapshot_series(s2, 0, &mut sv2), WD_OK);
        assert_eq!(sv1.count, sv2.count);
        assert_eq!(
            std::slice::from_raw_parts(sv1.y, sv1.count as usize),
            std::slice::from_raw_parts(sv2.y, sv2.count as usize)
        );
        wd_snapshot_release(s1);
        wd_snapshot_release(s2);

        // Subscription & dirty notification queue in DEMO mode
        wd_engine_subscribe(engine, quakes_key.as_ptr(), 0);
        let mut dirty = [0u32; 8];
        let n_dirty = wd_engine_poll_dirty(engine, dirty.as_mut_ptr(), 8);
        assert_eq!(n_dirty, 1);
        assert_eq!(wd_engine_poll_dirty(engine, dirty.as_mut_ptr(), 8), 0);
        wd_engine_request_poll(engine, quakes_key.as_ptr());
        assert_eq!(wd_engine_poll_dirty(engine, dirty.as_mut_ptr(), 8), 1);
        wd_engine_unsubscribe_all(engine);

        // Commercial-only guardrail check
        wd_engine_set_commercial_only(engine, 1);
        assert_eq!(wd_engine_commercial_only(engine), 1);

        for blocked in ["stocks", "air_quality", "flights"] {
            let ck = CString::new(blocked).unwrap();
            let snap = wd_channel_snapshot_acquire(engine, ck.as_ptr(), 0, 1);
            assert!(!snap.is_null());
            let mut meta = std::mem::zeroed::<WdSnapshotMeta>();
            assert_eq!(wd_snapshot_meta(snap, &mut meta), WD_OK);
            assert_eq!(cstr_to_string(meta.status_badge), "ERR");
            assert!(!cstr_to_string(meta.error_msg).is_empty());
            wd_snapshot_release(snap);
        }

        for allowed in ["weather", "weather_radar", "mars_relief"] {
            let ck = CString::new(allowed).unwrap();
            let snap = wd_channel_snapshot_acquire(engine, ck.as_ptr(), 0, 1);
            assert!(!snap.is_null());
            let mut meta = std::mem::zeroed::<WdSnapshotMeta>();
            assert_eq!(wd_snapshot_meta(snap, &mut meta), WD_OK);
            assert_ne!(cstr_to_string(meta.status_badge), "ERR");
            wd_snapshot_release(snap);
        }

        wd_engine_destroy(engine);
    }
}
