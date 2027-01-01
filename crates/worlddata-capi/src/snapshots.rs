// SPDX-License-Identifier: MIT OR Apache-2.0
//! Universal normalizer from `worlddata_sources::snapshot::Snapshot` (+ all 21
//! `ExtPayload` variants) into `WdSnapshot`, deterministic `WD_MODE_DEMO`
//! generators (zero network threads, zero sockets), local host/ephemeris
//! channels, and `WdHostMetrics` conversion.

use crate::fixtures::{grid_fixture_get, read_fixture_zlib};
use crate::maps_places::places;
use crate::obs_tables::daylight_cities;
use crate::snapshot_model::{SnapshotBuilder, WdSnapshot};
use crate::types::*;
use std::collections::BTreeMap;
use std::sync::{Arc, OnceLock};
use worlddata_model::astro::{
    lunar_look_angles, point_altitude_km, solar_elevation_deg, subsolar, terminator_points,
};
use worlddata_model::{
    City, DRAP_BANDS, DRAP_H, DRAP_W, DeclaredStatus, RELEASE_DEFAULT_REPOS, ServiceId,
    SourceConfig, WaveReport, mix64,
};
use worlddata_sources::metrics::Host;
use worlddata_sources::providers;
use worlddata_sources::snapshot::{ExtPayload, Snapshot};

pub fn default_source_config(place: usize) -> SourceConfig {
    let cities: Vec<City> = [
        ("San Francisco", 37.7749, -122.4194),
        ("New York", 40.7128, -74.0060),
        ("London", 51.5074, -0.1278),
        ("Tokyo", 35.6762, 139.6503),
        ("Sydney", -33.8688, 151.2093),
        ("Berlin", 52.5200, 13.4050),
        ("Sao Paulo", -23.5505, -46.6333),
        ("Singapore", 1.3521, 103.8198),
        ("Reykjavik", 64.1466, -21.9426),
        ("Nairobi", -1.2921, 36.8219),
        ("Zurich", 47.3769, 8.5417),
        ("Seoul", 37.5665, 126.9780),
    ]
    .into_iter()
    .map(|(name, lat, lon)| City {
        name: name.to_string(),
        lat,
        lon,
    })
    .collect();
    SourceConfig {
        air_cities: cities.clone(),
        cities,
        symbols: [
            "NVDA", "MSFT", "AAPL", "GOOGL", "AMZN", "SPY", "QQQ", "BTC-USD",
        ]
        .into_iter()
        .map(str::to_string)
        .collect(),
        satellites: [
            "ISS (ZARYA)",
            "HST",
            "CSS (TIANHE)",
            "NOAA 19",
            "TERRA",
            "AQUA",
        ]
        .into_iter()
        .map(str::to_string)
        .collect(),
        release_repos: RELEASE_DEFAULT_REPOS
            .into_iter()
            .map(str::to_string)
            .collect(),
        provider_place: place,
        ..SourceConfig::default()
    }
}

/* =========================================================================
 * 1. Host & Hardware Telemetry Conversion (`metrics::Host` -> `WdHostMetrics`)
 * ========================================================================= */

pub fn fill_host_metrics(host: &Host, out: &mut WdHostMetrics) {
    *out = WdHostMetrics::default();
    let last_opt = host.latest();
    if let Some(last) = last_opt {
        out.cpu_pct = last.cpu.map_or(0.0, |c| c.busy as f32);
        let n_cores = last.cores.len().min(64);
        out.core_count = n_cores as u32;
        for (i, core) in last.cores.iter().take(n_cores).enumerate() {
            out.core_pct[i] = core.busy.unwrap_or(0.0) as f32;
        }
        out.net_rx_kbs = last.network.incoming.unwrap_or(0.0) / 1024.0;
        out.net_tx_kbs = last.network.outgoing.unwrap_or(0.0) / 1024.0;
        out.disk_read_mbs = last.disk.incoming.unwrap_or(0.0) / (1024.0 * 1024.0);
        out.disk_write_mbs = last.disk.outgoing.unwrap_or(0.0) / (1024.0 * 1024.0);

        if let Some(gs) = last.gpus.first() {
            out.gpu_load_pct = gs.busy_pct.unwrap_or(0.0) as f32;
            out.gpu_vram_pct = gs.vram_pct.unwrap_or(0.0) as f32;
            out.gpu_power_w = gs.power_w.unwrap_or(0.0) as f32;
            out.gpu_temp_c = gs.temp_c.unwrap_or(0.0) as f32;
        }
    }

    const MIB: f64 = 1048576.0;
    out.mem_used_mb = host.memory.used().unwrap_or(0) as f64 / MIB;
    out.mem_total_mb = host.memory.total.unwrap_or(0) as f64 / MIB;
    out.swap_used_mb = host.memory.swap_used().unwrap_or(0) as f64 / MIB;
    out.swap_total_mb = host.memory.swap_total.unwrap_or(0) as f64 / MIB;

    if let Some(g0) = host.gpus.first() {
        if out.gpu_load_pct <= 0.0 {
            out.gpu_load_pct = g0.busy_pct.unwrap_or(0.0) as f32;
        }
        if out.gpu_vram_pct <= 0.0
            && let (Some(u), Some(t)) = (g0.vram_used, g0.vram_total)
            && t > 0
        {
            out.gpu_vram_pct = (100.0 * u as f64 / t as f64) as f32;
        }
        if out.gpu_power_w <= 0.0 {
            out.gpu_power_w = g0.power_w.unwrap_or(0.0) as f32;
        }
        if out.gpu_temp_c <= 0.0 {
            out.gpu_temp_c = g0.temp_edge_c.unwrap_or(0.0) as f32;
        }
        copy_cstr_buf(&mut out.gpu_name, &g0.name);
    } else {
        copy_cstr_buf(&mut out.gpu_name, "Integrated Graphics");
    }

    if let Some([l1, l5, l15]) = host.load {
        out.load1 = l1 as f32;
        out.load5 = l5 as f32;
        out.load15 = l15 as f32;
    }
    out.process_count = host.processes.unwrap_or(host.tasks.len()) as u32;
    let hname = if host.identity.hostname.is_empty() {
        "workstation"
    } else {
        host.identity.hostname.as_str()
    };
    copy_cstr_buf(&mut out.hostname, hname);
}

/* =========================================================================
 * 2. Universal `worlddata_sources::Snapshot` -> `WdSnapshot` Normalizer
 * ========================================================================= */

pub fn normalize_upstream_snapshot(
    channel_key: &str,
    badge: &'static str,
    snap: &Snapshot,
    fallback_epoch: u64,
) -> WdSnapshot {
    let label = if snap.source.is_empty() {
        worlddata_catalog::channel_by_key(channel_key)
            .map_or_else(|| channel_key.to_string(), |c| c.title.to_string())
    } else {
        snap.source.clone()
    };
    let mut b = SnapshotBuilder::new(channel_key, label, badge);
    b.observed_unix = if snap.observed > 0 {
        snap.observed
    } else {
        fallback_epoch
    };
    if let Some(err) = &snap.error {
        b.error_msg = err.clone();
    }
    for line in &snap.lines {
        b.push_line(line.clone());
    }

    // Generic geo points (satellites, flights, stocks/probes)
    for (idx, pt) in snap.points.iter().enumerate() {
        if pt.lat != 0.0 || pt.lon != 0.0 || pt.orbit.is_some() || pt.aircraft.is_some() {
            let alt = point_altitude_km(pt);
            let cat = if pt.orbit.is_some() {
                1
            } else if pt.aircraft.is_some() {
                2
            } else {
                (idx % 4) as u32
            };
            b.push_marker(pt.lat, pt.lon, alt, pt.value, cat, &pt.label);
        }
    }
    if !snap.points.is_empty() && snap.histories.is_empty() {
        let vals: Vec<f64> = snap.points.iter().take(120).map(|p| p.value).collect();
        let unit = match channel_key {
            "satellites" => "km",
            "flights" => "m/s",
            "stocks" => "USD",
            _ => "val",
        };
        b.push_series_y("Tracked Values", unit, vals);
    }

    for (hname, hvals) in &snap.histories {
        b.push_series_y(hname, "val", hvals.clone());
    }
    if !snap.values.is_empty() && b.series.is_empty() {
        b.push_series_y("Values", "val", snap.values.clone());
    }

    normalize_typed_reports(&mut b, snap);
    if let Some(ext) = &snap.ext {
        normalize_ext_payload(&mut b, ext);
    }
    if let Some(host) = &snap.host {
        normalize_host_payload(&mut b, channel_key, host);
    }

    b.finish()
}

fn normalize_typed_reports(b: &mut SnapshotBuilder, snap: &Snapshot) {
    if !snap.weather.is_empty() {
        let cfg = SourceConfig::default();
        for (i, cw) in snap.weather.iter().enumerate() {
            b.push_line(format!(
                "{}: {:.1} C (wind {:.1} m/s, humidity {:.0}%)",
                cw.city,
                cw.temperature,
                cw.wind_ms.unwrap_or(0.0),
                cw.humidity.unwrap_or(0.0)
            ));
            if let Some(city_cfg) = cfg.cities.get(i) {
                b.push_marker(city_cfg.lat, city_cfg.lon, 0.0, cw.temperature, 1, &cw.city);
            }
            let temps: Vec<f64> = cw.hours.iter().filter_map(|h| h.temperature).collect();
            if !temps.is_empty() && i < 3 {
                b.push_series_y(&format!("{} 48h Temp", cw.city), "deg C", temps);
            } else if !cw.days.is_empty() && i < 3 {
                let highs: Vec<f64> = cw.days.iter().filter_map(|d| d.high).collect();
                b.push_series_y(&format!("{} 7d High", cw.city), "deg C", highs);
            }
        }
    }

    if let Some(air) = &snap.air {
        let cfg = SourceConfig::default();
        for (i, city) in air.iter().enumerate() {
            let cur_aqi = city.current.and_then(|c| c.us_aqi).map_or(0.0, f64::from);
            b.push_line(format!("{}: US AQI {:.0}", city.name, cur_aqi));
            if let Some(c) = cfg.cities.get(i) {
                b.push_marker(c.lat, c.lon, 0.0, cur_aqi, 1, &city.name);
            }
            if i == 0 {
                let pm25: Vec<f64> = city.hourly.iter().filter_map(|s| s.pm25).collect();
                let pm10: Vec<f64> = city.hourly.iter().filter_map(|s| s.pm10).collect();
                b.push_series_y(&format!("{} PM2.5", city.name), "ug/m3", pm25);
                b.push_series_y(&format!("{} PM10", city.name), "ug/m3", pm10);
            }
        }
    }

    if let Some(th) = &snap.threats {
        if let Some(srcs) = &th.sources {
            let counts: Vec<f64> = srcs.iter().take(48).map(|s| s.reports as f64).collect();
            b.push_series_y("Top Source Reports", "reports", counts);
        }
        if let Some(ind) = &th.indicators {
            b.push_line(format!(
                "Threat Indicators: {} total ({} online)",
                ind.total, ind.online
            ));
            let mut fam_vals = Vec::new();
            for (fam, &cnt) in ind.families.iter().take(16) {
                b.push_line(format!("{fam}: {cnt}"));
                fam_vals.push(cnt as f64);
            }
            b.push_series_y("Threat Family Counts", "IOCs", fam_vals);
            for (cc, &cnt) in ind.countries.iter().take(90) {
                if let Some((lat, lon)) = worlddata_sources::geo::country_position(cc) {
                    b.push_marker(lat, lon, 0.0, cnt as f64, 1, cc);
                }
            }
        }
    }

    if let Some(seis) = &snap.seismic {
        b.push_line(format!(
            "Quakes: {} | Volcanoes: {} | Max M{:.1}",
            seis.quake_count, seis.volcano_count, seis.max_magnitude
        ));
        let mut mags = Vec::new();
        for ev in seis.events.iter().take(180) {
            let cat = ev.kind as u32;
            b.push_marker(ev.lat, ev.lon, -ev.depth_km, ev.magnitude, cat, &ev.name);
            mags.push(ev.magnitude);
        }
        b.push_series_y("Event Magnitudes", "Mw", mags);
    }

    if let Some(rad) = &snap.radar {
        b.push_line(format!("Active Tropical Cyclones: {}", rad.active_count));
        if rad.global_w > 0
            && rad.global_h > 0
            && rad.global_grid.len() == (rad.global_w as usize) * (rad.global_h as usize)
        {
            let vals: Vec<f32> = rad.global_grid.iter().map(|&v| f32::from(v)).collect();
            b.set_grid(rad.global_h as usize, rad.global_w as usize, vals);
        }
        for cyc in &rad.cyclones {
            b.push_marker(
                cyc.lat,
                cyc.lon,
                0.0,
                cyc.wind_kt,
                u32::from(cyc.saffir_level),
                &cyc.name,
            );
            let winds: Vec<f64> = cyc.track.iter().map(|p| p.wind_kt).collect();
            b.push_series_y(&format!("{} Track Wind", cyc.name), "kt", winds);
        }
    }

    if let Some(coast) = &snap.coastal {
        b.push_line(format!(
            "{} — {} ({})",
            coast.station,
            coast.datum.label(),
            coast.datum.agency()
        ));
        let mut obs_x = Vec::new();
        let mut obs_y = Vec::new();
        let mut pred_x = Vec::new();
        let mut pred_y = Vec::new();
        let t0 = coast.start as f64;
        for s in &coast.samples {
            let h = (s.time as f64 - t0) / 3600.0;
            if let Some(o) = s.observed {
                obs_x.push(h);
                obs_y.push(o);
            }
            if let Some(p) = s.predicted {
                pred_x.push(h);
                pred_y.push(p);
            }
        }
        b.push_series("Observed Water Level", "m", obs_x, obs_y);
        b.push_series("Astronomical Tide Prediction", "m", pred_x, pred_y);
    }

    if let Some(grid) = &snap.grid {
        let xs: Vec<f64> = (0..grid.periods.len()).map(|i| i as f64 * 0.5).collect();
        let fc: Vec<f64> = grid
            .periods
            .iter()
            .map(|p| f64::from(p.actual.or(p.forecast).unwrap_or(0)))
            .collect();
        b.push_series("Carbon Intensity", "gCO2/kWh", xs, fc);
        if let Some(mix) = &grid.mix {
            for f in &mix.fuels {
                b.push_line(format!("Fuel {}: {:.1}%", f.name, f.percent));
            }
            let pcts: Vec<f64> = mix.fuels.iter().map(|f| f.percent).collect();
            b.push_series_y("Generation Fuel Mix", "%", pcts);
        }
    }

    if let Some(riv) = &snap.river {
        b.push_line(format!("Gauge Site: {}", riv.site));
        if !riv.flow.is_empty() {
            let t0 = riv.flow[0].time as f64;
            let xs: Vec<f64> = riv
                .flow
                .iter()
                .map(|s| (s.time as f64 - t0) / 3600.0)
                .collect();
            let ys: Vec<f64> = riv.flow.iter().map(|s| s.value).collect();
            b.push_series("River Discharge", "flow", xs, ys);
        }
        if !riv.height.is_empty() {
            let t0 = riv.height[0].time as f64;
            let xs: Vec<f64> = riv
                .height
                .iter()
                .map(|s| (s.time as f64 - t0) / 3600.0)
                .collect();
            let ys: Vec<f64> = riv.height.iter().map(|s| s.value).collect();
            b.push_series("Stage / Elevation", "m", xs, ys);
        }
    }

    if let Some(st) = &snap.service_status {
        let mut scores = Vec::new();
        for r in st.iter() {
            let code = match r.state {
                DeclaredStatus::Operational => 100.0,
                DeclaredStatus::Maintenance => 75.0,
                DeclaredStatus::Degraded => 50.0,
                DeclaredStatus::MajorImpact => 10.0,
                DeclaredStatus::Unknown => 0.0,
            };
            b.push_line(format!(
                "{}: {:?} — {}",
                r.id.name(),
                r.state,
                r.description
            ));
            scores.push(code);
        }
        b.push_series_y("Service Health Score", "%", scores);
    }

    if let Some(wav) = &snap.wave {
        b.push_line(format!("NDBC Buoy {} — 24h Wave Summary", wav.station));
        let mut xs = Vec::new();
        let mut hs = Vec::new();
        let mut dp = Vec::new();
        for (h_idx, slot) in wav.hours.iter().enumerate() {
            if let Some(s) = slot {
                xs.push(h_idx as f64 - 23.0);
                hs.push(f64::from(s.meters));
                if let Some(p) = s.dom_period {
                    dp.push(f64::from(p));
                }
            }
        }
        b.push_series("Significant Wave Height", "m", xs, hs);
        if !dp.is_empty() {
            b.push_series_y("Dominant Wave Period", "s", dp);
        }
    }

    if let Some(tr) = &snap.treasury {
        const MAT_YEARS: [f64; 7] = [0.25, 0.5, 1.0, 2.0, 5.0, 10.0, 30.0];
        b.push_line(format!(
            "U.S. Treasury Par Yield Curve ({})",
            tr.latest.date
        ));
        let mut xs = Vec::new();
        let mut ys = Vec::new();
        for (i, bp_opt) in tr.latest.basis_points.iter().enumerate() {
            if let Some(bp) = bp_opt {
                xs.push(MAT_YEARS[i]);
                ys.push(f64::from(*bp) * 0.01);
            }
        }
        b.push_series("Latest Par Yield", "%", xs, ys);
        if let Some(prior) = &tr.prior {
            let mut pxs = Vec::new();
            let mut pys = Vec::new();
            for (i, bp_opt) in prior.basis_points.iter().enumerate() {
                if let Some(bp) = bp_opt {
                    pxs.push(MAT_YEARS[i]);
                    pys.push(f64::from(*bp) * 0.01);
                }
            }
            b.push_series("Prior Session Yield", "%", pxs, pys);
        }
    }

    if let Some(rel) = &snap.release_radar {
        let mut ages = Vec::new();
        for r in &rel.releases {
            b.push_line(format!("{} -> {}", r.repo, r.tag));
            let age_days = (b.observed_unix.saturating_sub(r.published)) as f64 / 86400.0;
            ages.push(age_days.min(365.0));
        }
        b.push_series_y("Days Since Latest Release", "days", ages);
    }

    if let Some(kp) = &snap.solar_kp {
        let vals: Vec<f64> = kp.iter().map(|p| p.index).collect();
        b.push_series_y("Planetary Kp Index", "Kp", vals);
    }
    if let Some(sw) = &snap.solar_wind {
        let bz: Vec<f64> = sw.minutes.iter().filter_map(|m| m.bz_nt).collect();
        let pr: Vec<f64> = sw.minutes.iter().filter_map(|m| m.pressure_npa).collect();
        b.push_series_y("IMF Bz", "nT", bz);
        b.push_series_y("Dynamic Pressure", "nPa", pr);
    }

    if let Some(aur) = &snap.aurora {
        b.push_line(format!(
            "OVATION Aurora Peak: North {}% ({:.2} M km2) | South {}% ({:.2} M km2)",
            aur.peaks[0], aur.area_mkm2[0], aur.peaks[1], aur.area_mkm2[1]
        ));
        // Downsample 181x360 to 91x180 for fast 3D/2D rendering
        let mut vals = Vec::with_capacity(91 * 180);
        for r in 0..91i32 {
            let lat = 90 - r * 2;
            for c in 0..180i32 {
                let lon = -180 + c * 2;
                vals.push(aur.at(lon, lat));
            }
        }
        b.set_grid(91, 180, vals);
        let meridian: Vec<f64> = (-90..=90)
            .step_by(2)
            .map(|lat| f64::from(aur.at(0, lat)))
            .collect();
        b.push_series_y("Prime Meridian Aurora Probability", "%", meridian);
    }

    if let Some(epic) = &snap.earth_epic {
        b.push_line(format!(
            "DSCOVR L1 EPIC Contact Sheet: {} sunlit Earth exposures",
            epic.frames.len()
        ));
        let mut dists = Vec::new();
        for (i, f) in epic.frames.iter().enumerate() {
            b.push_marker(
                f.latitude,
                f.longitude,
                f.spacecraft_km,
                f.spacecraft_km,
                1,
                &format!("EPIC #{}", i + 1),
            );
            dists.push(f.spacecraft_km);
        }
        b.push_series_y("DSCOVR L1 Spacecraft Range", "km", dists);
    }

    if let Some(drap) = &snap.drap {
        let (plat, plon) = drap.peak_location();
        b.push_line(format!(
            "D-RAP Peak HF Absorption: {:.1} MHz at ({:.0}N, {:.0}E)",
            drap.peak_mhz(),
            plat,
            plon
        ));
        let vals: Vec<f32> = drap.cells.iter().map(|&v| f32::from(v) * 0.1).collect();
        b.set_grid(DRAP_H, DRAP_W, vals);
        let bands: Vec<f64> = DRAP_BANDS.iter().map(|&f| f64::from(f)).collect();
        let cov: Vec<f64> = drap.coverage.iter().map(|&c| f64::from(c)).collect();
        b.push_series("Global Absorption Coverage", "% globe", bands, cov);
        b.push_marker(
            f64::from(plat),
            f64::from(plon),
            90.0,
            f64::from(drap.peak_mhz()),
            1,
            "D-RAP Subsolar Peak",
        );
    }

    if let Some(fbs) = &snap.fireballs {
        b.push_line(format!(
            "NASA/JPL CNEOS Bolide Detections: {} atmospheric impacts",
            fbs.len()
        ));
        let mut kt_vals = Vec::new();
        for (i, fb) in fbs.iter().enumerate() {
            let kt = fb.impact_kt.unwrap_or(0.1);
            kt_vals.push(kt);
            if let Some((lat, lon)) = fb.location {
                b.push_marker(
                    lat,
                    lon,
                    fb.altitude_km.unwrap_or(30.0),
                    kt,
                    1,
                    &format!("Bolide #{i} ({kt:.2} kt)"),
                );
            }
        }
        b.push_series_y("Impact Energy", "kt TNT", kt_vals);
    }

    if let Some(exo) = &snap.exoplanets {
        b.push_line(format!(
            "NASA Exoplanet Archive Nearby Systems (<=15 pc): {} star systems",
            exo.systems.len()
        ));
        let mut dists = Vec::new();
        let mut radii = Vec::new();
        for sys in &exo.systems {
            for pl in &sys.planets {
                if let Some(r) = pl.radius_earth {
                    dists.push(sys.distance_pc);
                    radii.push(r);
                }
            }
            if let (Some(ra), Some(dec)) = (sys.ra_deg, sys.dec_deg) {
                b.push_marker(
                    dec,
                    ra - 180.0,
                    sys.distance_pc,
                    sys.planets.len() as f64,
                    1,
                    &sys.name,
                );
            }
        }
        b.push_series("Planet Radius vs Distance", "R_earth", dists, radii);
    }

    if let Some(fly) = &snap.flyby {
        b.push_line(format!(
            "NASA/JPL CAD Close Approaches: {} NEOs tracked",
            fly.approaches.len()
        ));
        let mut ranges_ld = Vec::new();
        let mut vels = Vec::new();
        for ap in &fly.approaches {
            let ld = ap.nominal_au * providers::FLYBY_AU_KM / 384_400.0;
            ranges_ld.push(ld);
            vels.push(ap.relative_km_s);
        }
        b.push_series_y("Nominal Miss Distance", "Lunar Dist", ranges_ld);
        b.push_series_y("Relative Velocity", "km/s", vels);
    }

    if let Some(mag) = &snap.magnetometer {
        for st in mag.iter().flatten() {
            b.push_line(format!(
                "USGS {} ({}) — {} 1-min XYZ samples",
                st.name,
                st.code,
                st.samples.len()
            ));
            b.push_marker(st.lat, st.lon, 0.0, 0.0, 1, &st.code);
            let h_comp: Vec<f64> = st
                .samples
                .iter()
                .filter_map(|s| match (s.nt[0], s.nt[1]) {
                    (Some(x), Some(y)) => Some((x * x + y * y).sqrt()),
                    (Some(x), None) => Some(x),
                    _ => None,
                })
                .collect();
            b.push_series_y(&format!("{} Horizontal |H|", st.code), "nT", h_comp);
        }
    }

    if let Some(rot) = &snap.earth_rotation {
        b.push_line(format!(
            "USNO / IERS Bulletin A Earth Orientation: {} days",
            rot.len()
        ));
        let mut mjd_x = Vec::new();
        let mut px = Vec::new();
        let mut py = Vec::new();
        let mut lod = Vec::new();
        for d in rot.iter() {
            if let Some(p) = &d.polar {
                mjd_x.push(f64::from(d.mjd));
                px.push(p.x_arcsec);
                py.push(p.y_arcsec);
            }
            if let Some(l) = d.lod_millis {
                lod.push(l);
            }
        }
        b.push_series("Polar Motion X", "arcsec", mjd_x.clone(), px);
        b.push_series("Polar Motion Y", "arcsec", mjd_x, py);
        b.push_series_y("Excess Length of Day (LOD)", "ms", lod);
    }

    if let Some(dart) = &snap.dart {
        b.push_line(format!("NOAA NDBC DART Tsunami Array: {}", dart.title));
        if let Some((elat, elon)) = dart.epicenter {
            b.push_marker(elat, elon, 0.0, 9.0, 2, "Epicenter");
        }
        for buoy in dart.buoys.iter().flatten() {
            b.push_marker(
                buoy.lat,
                buoy.lon,
                -(buoy.depth_m as f64) * 0.001,
                buoy.depth_m as f64,
                1,
                &buoy.id,
            );
            let res: Vec<f64> = buoy
                .samples
                .iter()
                .filter_map(|s| s.residual_m.or(s.observed_m.map(|o| o - s.fitted_m)))
                .collect();
            b.push_series_y(&format!("DART {} Residual", buoy.id), "m", res);
        }
    }

    if let Some(snd) = &snap.sounding {
        for s in snd.soundings.iter().take(2) {
            b.push_line(format!("RAOB {} ({}) — {}", s.name, s.station, s.valid_utc));
            let mut pres = Vec::new();
            let mut temp = Vec::new();
            let mut wind = Vec::new();
            for lv in &s.levels {
                if !lv.qc_removed
                    && let Some(tc) = lv.temp_c
                {
                    pres.push(lv.pres_hpa);
                    temp.push(tc);
                    if let Some(w) = lv.wind_ms {
                        wind.push(w);
                    }
                }
            }
            b.push_series(&format!("{} Temp Profile", s.station), "deg C", pres, temp);
            b.push_series_y(&format!("{} Wind Speed", s.station), "m/s", wind);
        }
    }

    if let Some(drf) = &snap.drifters {
        b.push_line(format!(
            "NOAA AOML Global Drifter Program: {} ({} tracks)",
            drf.title,
            drf.tracks.len()
        ));
        for tr in drf.tracks.iter().take(48) {
            if let Some(last) = tr.fixes.last() {
                let spd = match (last.ve_ms, last.vn_ms) {
                    (Some(u), Some(v)) => (u * u + v * v).sqrt(),
                    _ => last.sst_c.unwrap_or(0.0),
                };
                b.push_marker(last.lat, last.lon, 0.0, spd, 1, &tr.label);
            }
        }
        for tr in drf.tracks.iter().take(3) {
            let ssts: Vec<f64> = tr.fixes.iter().filter_map(|f| f.sst_c).collect();
            if !ssts.is_empty() {
                b.push_series_y(&format!("Drifter {} SST", tr.label), "deg C", ssts);
            } else {
                let spds: Vec<f64> = tr
                    .fixes
                    .iter()
                    .map(|f| {
                        let u = f.ve_ms.unwrap_or(0.0);
                        let v = f.vn_ms.unwrap_or(0.0);
                        (u * u + v * v).sqrt()
                    })
                    .collect();
                b.push_series_y(&format!("Drifter {} Speed", tr.label), "m/s", spds);
            }
        }
    }
}

fn normalize_ext_payload(b: &mut SnapshotBuilder, ext: &ExtPayload) {
    match ext {
        ExtPayload::Empty => {}
        ExtPayload::Sockets(s) => {
            b.push_line(format!(
                "Sockets: {} established | {} listening | {} threat hits",
                s.established_count, s.listen_count, s.threat_hits
            ));
            let rtts: Vec<f64> = s.flows.iter().map(|f| f64::from(f.rtt_ms)).collect();
            let kbps: Vec<f64> = s.flows.iter().map(|f| f64::from(f.kbps)).collect();
            b.push_series_y("Flow RTT", "ms", rtts);
            b.push_series_y("Flow Throughput", "kbps", kbps);
        }
        ExtPayload::NetRecon(n) => {
            b.push_line(format!(
                "Target {} — TCP {:.1}ms | TLS {:.1}ms | HTTP {}",
                n.target, n.tls_rdap.tcp_ms, n.tls_rdap.tls_ms, n.tls_rdap.http_status
            ));
            let ttl: Vec<f64> = n.hops.iter().map(|h| f64::from(h.ttl)).collect();
            let p50: Vec<f64> = n.hops.iter().map(|h| f64::from(h.p50_ms)).collect();
            let p95: Vec<f64> = n.hops.iter().map(|h| f64::from(h.p95_ms)).collect();
            b.push_series("Hop P50 Latency", "ms", ttl.clone(), p50);
            b.push_series("Hop P95 Latency", "ms", ttl, p95);
        }
        ExtPayload::PodForge(p) => {
            b.push_line(format!(
                "Runtime {} — {} containers | PSI CPU {:.2}% MEM {:.2}%",
                p.runtime,
                p.cells.len(),
                p.psi.cpu_some,
                p.psi.mem_some
            ));
            let cpus: Vec<f64> = p.cells.iter().map(|c| f64::from(c.cpu_pct)).collect();
            let mems: Vec<f64> = p.cells.iter().map(|c| f64::from(c.mem_mib)).collect();
            b.push_series_y("Container CPU", "%", cpus);
            b.push_series_y("Container RSS", "MiB", mems);
        }
        ExtPayload::LanReef(l) => {
            b.push_line(format!(
                "LAN Neighbor Table: {} active ARP/NDP devices",
                l.devices.len()
            ));
            for d in l.devices.iter().take(6) {
                b.push_line(format!("{} [{}] {} ({})", d.ip, d.mac, d.vendor, d.service));
            }
            let activity: Vec<f64> = l
                .devices
                .iter()
                .enumerate()
                .map(|(i, d)| {
                    if d.is_gateway {
                        100.0
                    } else {
                        25.0 + (i % 7) as f64 * 9.0
                    }
                })
                .collect();
            b.push_series_y("Neighbor Reachability Weight", "score", activity);
        }
        ExtPayload::TraceLab(t) => {
            b.push_line(format!(
                "Trace {} — {:.2} ms across {} spans ({} kernel locks)",
                t.trace_id,
                t.total_ms,
                t.spans.len(),
                t.locks.len()
            ));
            let durs: Vec<f64> = t
                .spans
                .iter()
                .map(|s| f64::from((s.end_ms - s.start_ms).max(0.0)))
                .collect();
            let selfs: Vec<f64> = t.spans.iter().map(|s| f64::from(s.self_ms)).collect();
            b.push_series_y("Span Total Duration", "ms", durs);
            b.push_series_y("Span Self Time", "ms", selfs);
        }
        ExtPayload::LogRadar(lr) => {
            b.push_line(format!(
                "{} — Burst Anomaly Z={:.2} ({} events)",
                lr.source_label,
                lr.z_score,
                lr.events.len()
            ));
            if !lr.buckets.is_empty() {
                let cols = lr.buckets.len();
                let mut gvals = vec![0.0f32; 4 * cols];
                for (c, bucket) in lr.buckets.iter().enumerate() {
                    for sev in 0..4 {
                        gvals[(3 - sev) * cols + c] = f32::from(bucket[sev]);
                    }
                }
                b.set_grid(4, cols, gvals);
                let errs: Vec<f64> = lr
                    .buckets
                    .iter()
                    .map(|bk| f64::from(bk[2] + bk[3]))
                    .collect();
                b.push_series_y("Error + Critical Rate", "events/bin", errs);
            }
        }
        ExtPayload::BgpStorm(bgp) => {
            b.push_line(format!(
                "BGP Churn: {} withdrawals | {} RPKI invalid | {} IODA alerts",
                bgp.total_withdrawals,
                bgp.rpki_invalid_count,
                bgp.outages.len()
            ));
            if bgp.slash8_heat.len() == 256 {
                let vals: Vec<f32> = bgp.slash8_heat.iter().map(|&v| f32::from(v)).collect();
                b.set_grid(16, 16, vals);
            }
            let wds: Vec<f64> = bgp
                .events
                .iter()
                .map(|e| f64::from(e.withdrawals))
                .collect();
            b.push_series_y("Prefix Withdrawals", "updates", wds);
        }
        ExtPayload::PatchGravity(pg) => {
            b.push_line(format!(
                "CISA KEV Catalog: {} total ({} ransomware-linked)",
                pg.catalog_total, pg.ransomware_count
            ));
            let epss: Vec<f64> = pg.items.iter().map(|k| f64::from(k.epss) * 100.0).collect();
            b.push_series_y("FIRST EPSS 30-Day Probability", "%", epss);
        }
        ExtPayload::TorMesh(tm) => {
            b.push_line(format!(
                "Tor Consensus: {} guards | {} exits | Nakamoto ASN={}",
                tm.guard_count, tm.exit_count, tm.nakamoto_asn
            ));
            let bws: Vec<f64> = tm.relays.iter().map(|r| f64::from(r.bw_mbps)).collect();
            b.push_series_y("Relay Advertised Bandwidth", "Mbps", bws);
            for r in tm.relays.iter().take(90) {
                if let Some((lat, lon)) = worlddata_sources::geo::country_position(&r.country) {
                    b.push_marker(lat, lon, 0.0, f64::from(r.bw_mbps), 1, &r.nickname);
                }
            }
        }
        ExtPayload::CtFrontier(ct) => {
            b.push_line(format!(
                "RFC 6962 CT Logs: {} total certs | {} IDN punycode hits",
                ct.total_trees, ct.homoglyph_hits
            ));
            let rates: Vec<f64> = ct.logs.iter().map(|l| f64::from(l.rate_per_sec)).collect();
            b.push_series_y("CT Log Ingestion Rate", "certs/s", rates);
        }
        ExtPayload::Mempool(mp) => {
            b.push_line(format!(
                "Tip #{} — Fastest {} sat/vB | 30m {} sat/vB | 1h {} sat/vB",
                mp.tip_height, mp.fastest_sat, mp.half_hour_sat, mp.hour_sat
            ));
            let fees: Vec<f64> = mp
                .blocks
                .iter()
                .map(|bk| f64::from(bk.median_fee))
                .collect();
            b.push_series_y("Projected Block Median Fee", "sat/vB", fees);
        }
        ExtPayload::Ooni(oo) => {
            b.push_line(format!(
                "OONI Explorer: {} measurements ({} confirmed blocking regions)",
                oo.total_measurements, oo.confirmed_regions
            ));
            let anom: Vec<f64> = oo
                .cores
                .iter()
                .map(|c| f64::from(c.anomaly_pct + c.confirmed_pct))
                .collect();
            b.push_series_y("Regional Interference Rate", "%", anom);
            for c in &oo.cores {
                if let Some((lat, lon)) = worlddata_sources::geo::country_position(&c.cc) {
                    b.push_marker(lat, lon, 0.0, f64::from(c.confirmed_pct), 1, &c.country);
                }
            }
        }
        ExtPayload::ClockOrrery(ck) => {
            b.push_line(format!(
                "SNTP Median Offset {:+.2} ms | Allan Deviation {:.3} ppm",
                ck.median_offset_ms, ck.allan_dev_ppm
            ));
            let hist: Vec<f64> = ck.history_ms.iter().map(|&v| f64::from(v)).collect();
            let rtts: Vec<f64> = ck.roots.iter().map(|r| f64::from(r.rtt_ms)).collect();
            b.push_series_y("Clock Offset Stability", "ms", hist);
            b.push_series_y("13 DNS Root Server RTT", "ms", rtts);
        }
        ExtPayload::Cosmic(cs) => {
            b.push_line(format!(
                "NMDB Neutron Monitors + Auger {:.1} EeV Air Shower (zenith {:.1} deg)",
                cs.shower_energy_eev, cs.zenith_deg
            ));
            let rates: Vec<f64> = cs
                .stations
                .iter()
                .map(|s| f64::from(s.count_rate))
                .collect();
            let vem: Vec<f64> = cs.tanks.iter().map(|t| f64::from(t.vem_signal)).collect();
            b.push_series_y("Neutron Monitor Count Rate", "cts/s", rates);
            b.push_series_y("Cherenkov Tank Signal", "VEM", vem);
        }
        ExtPayload::Harbor(hb) => {
            b.push_line(format!(
                "Harbor Basin {}: {} AIS vessels | {} quay visits",
                hb.region_badge,
                hb.vessels.len(),
                hb.visits.len()
            ));
            let mut sogs = Vec::new();
            for v in &hb.vessels {
                let spd = f64::from(v.sog_kt.unwrap_or(0.0));
                sogs.push(spd);
                b.push_marker(f64::from(v.lat), f64::from(v.lon), 0.0, spd, 1, &v.name);
            }
            b.push_series_y("Vessel Speed Over Ground", "kt", sogs);
        }
        ExtPayload::OceanCargo(oc) => {
            b.push_line(format!(
                "Commercial AIS Cargo Fleet: {} active vessels",
                oc.vessels.len()
            ));
            let mut sogs = Vec::new();
            for v in oc.vessels.iter().take(200) {
                let spd = f64::from(v.speed_kt.unwrap_or(0.0));
                sogs.push(spd);
                b.push_marker(
                    f64::from(v.latest.lat),
                    f64::from(v.latest.lon),
                    0.0,
                    spd,
                    v.class as u32,
                    &v.name,
                );
            }
            b.push_series_y("Fleet Speed Over Ground", "kt", sogs);
        }
        ExtPayload::Gamma(gm) => {
            let grp = gm.group(0);
            b.push_line(format!(
                "Ambient Gamma Network ({}): {} stations | mean {:.3} uSv/h | peak {:.3} uSv/h",
                grp.name,
                grp.stations.len(),
                grp.mean_usvh,
                grp.peak_usvh
            ));
            let doses: Vec<f64> = grp
                .stations
                .iter()
                .take(160)
                .map(|s| s.total_usvh)
                .collect();
            b.push_series_y("Ambient Gamma Dose Rate", "uSv/h", doses);
            for p in providers::gamma::PLACES
                .iter()
                .skip(providers::gamma::REGIONS)
                .step_by(12)
                .take(160)
            {
                if let Some((lat, lon)) = p.coordinates {
                    b.push_marker(lat, lon, 0.0, grp.mean_usvh, 1, p.name);
                }
            }
        }
        ExtPayload::RfFoundry(rf) => {
            b.push_line(format!(
                "SDR {:.3} MHz ({:.2} MS/s) — {} carriers | noise {:.1} dBm",
                rf.center_mhz,
                rf.sample_rate_msps,
                rf.carriers.len(),
                rf.noise_floor_dbm
            ));
            if !rf.waterfall.is_empty() {
                let rows = rf.waterfall.len();
                let mut gvals = Vec::with_capacity(rows * 64);
                for sweep in &rf.waterfall {
                    gvals.extend_from_slice(sweep);
                }
                b.set_grid(rows, 64, gvals);
                let psd: Vec<f64> = rf.waterfall[rows - 1]
                    .iter()
                    .map(|&v| f64::from(v))
                    .collect();
                b.push_series_y("Latest Wideband PSD", "norm", psd);
            }
        }
        ExtPayload::Dsn(dsn) => {
            b.push_line(format!(
                "NASA JPL Deep Space Network: {} active antenna links",
                dsn.dishes.len()
            ));
            let mut pwr = Vec::new();
            for d in &dsn.dishes {
                let (lat, lon) = match d.complex {
                    "GOLDSTONE" => (35.4267, -116.8900),
                    "MADRID" => (40.4314, -4.2481),
                    _ => (-35.4014, 148.9817),
                };
                b.push_line(format!(
                    "{} ({}) <-> {} [{} {:.1} dBm, {:.1} kbps]",
                    d.name,
                    d.complex,
                    d.spacecraft,
                    d.band,
                    d.power_dbm,
                    d.data_rate_bps / 1000.0
                ));
                b.push_marker(
                    lat,
                    lon,
                    0.0,
                    f64::from(d.power_dbm),
                    1,
                    &format!("{}->{}", d.name, d.spacecraft),
                );
                pwr.push(f64::from(d.power_dbm));
            }
            b.push_series_y("Downlink Carrier Power", "dBm", pwr);
        }
        ExtPayload::Fleet(fl) => {
            b.push_line(format!(
                "42U Rack {}: {} blades | {:.1} Gbps fabric | {} faults",
                fl.source_label,
                fl.blades.len(),
                fl.total_gbps,
                fl.fault_count
            ));
            let cpus: Vec<f64> = fl.blades.iter().map(|bl| f64::from(bl.cpu_pct)).collect();
            let temps: Vec<f64> = fl.blades.iter().map(|bl| f64::from(bl.temp_c)).collect();
            b.push_series_y("Blade CPU Utilization", "%", cpus);
            b.push_series_y("Blade Inlet/Die Temp", "deg C", temps);
        }
        ExtPayload::Whodis(wd) => {
            b.push_line(format!(
                "Target {} — Registrar {} | {} DNS recs | {} findings",
                wd.target,
                wd.registration.registrar,
                wd.dns_records.len(),
                wd.findings.len()
            ));
            if !wd.summary.is_empty() {
                b.push_line(wd.summary.clone());
            }
            let axes: Vec<f64> = wd
                .scores
                .values
                .iter()
                .map(|&v| f64::from(v) * 100.0)
                .collect();
            b.push_series_y("6-Axis Posture Score", "%", axes);
        }
    }
}

fn normalize_host_payload(b: &mut SnapshotBuilder, channel_key: &str, host: &Host) {
    match channel_key {
        "transfers" => {
            let rx: Vec<f64> = host
                .history
                .iter()
                .map(|s| s.network.incoming.unwrap_or(0.0) / 1024.0)
                .collect();
            let tx: Vec<f64> = host
                .history
                .iter()
                .map(|s| s.network.outgoing.unwrap_or(0.0) / 1024.0)
                .collect();
            let dr: Vec<f64> = host
                .history
                .iter()
                .map(|s| s.disk.incoming.unwrap_or(0.0) / (1024.0 * 1024.0))
                .collect();
            b.push_series_y("Network RX", "KiB/s", rx);
            b.push_series_y("Network TX", "KiB/s", tx);
            b.push_series_y("Disk Read", "MiB/s", dr);
            if let Some(ifaces) = &host.interfaces {
                for dev in ifaces.iter().take(4) {
                    b.push_line(format!(
                        "NIC {}: RX {:.1} KiB/s | TX {:.1} KiB/s",
                        dev.name,
                        dev.rate.incoming.unwrap_or(0.0) / 1024.0,
                        dev.rate.outgoing.unwrap_or(0.0) / 1024.0
                    ));
                }
            }
        }
        "trees" => {
            b.push_line(format!(
                "Host {} — {} processes ({} sampled tasks)",
                host.identity.hostname,
                host.processes.unwrap_or(host.tasks.len()),
                host.tasks.len()
            ));
            let mut cpus = Vec::new();
            for t in host.tasks.iter().take(16) {
                let c = t.cpu.unwrap_or(0.0);
                let rss_mb = t.rss.unwrap_or(0) as f64 / (1024.0 * 1024.0);
                b.push_line(format!(
                    "PID {:>5} {:<16} CPU {:>5.1}%  RSS {:>6.1} MiB",
                    t.pid, t.name, c, rss_mb
                ));
                cpus.push(c);
            }
            if !cpus.is_empty() {
                b.push_series_y("Top Process CPU", "%", cpus);
            }
        }
        _ => {
            let cpu_hist: Vec<f64> = host
                .history
                .iter()
                .filter_map(|s| s.cpu.map(|c| c.busy))
                .collect();
            let ram_hist: Vec<f64> = host.history.iter().filter_map(|s| s.ram).collect();
            b.push_series_y("Aggregate CPU Busy", "%", cpu_hist);
            b.push_series_y("Memory Usage", "%", ram_hist);
            if let Some(last) = host.latest() {
                let cores: Vec<f64> = last.cores.iter().map(|c| c.busy.unwrap_or(0.0)).collect();
                b.push_series_y("Per-Core CPU Load", "%", cores);
            }
        }
    }
}

/* =========================================================================
 * 3. Deterministic Offline / Demo / Local Generators (ZERO sockets!)
 * ========================================================================= */

type CoastalRawMap = BTreeMap<String, [Vec<Option<i32>>; 2]>;
static DEMO_COASTAL_MAP: OnceLock<CoastalRawMap> = OnceLock::new();
static DEMO_WAVE_MAP: OnceLock<BTreeMap<String, WaveReport>> = OnceLock::new();

fn demo_coastal_map() -> &'static CoastalRawMap {
    DEMO_COASTAL_MAP.get_or_init(|| {
        let mut merged = BTreeMap::new();
        for rel in [
            "coastal/levels.json.zlib",
            "coastal/norway.json.zlib",
            "coastal/queensland.json.zlib",
        ] {
            if let Some(raw) = read_fixture_zlib(rel)
                && let Ok(part) = serde_json::from_slice::<CoastalRawMap>(&raw)
            {
                merged.extend(part);
            }
        }
        merged
    })
}

fn demo_wave_map() -> &'static BTreeMap<String, WaveReport> {
    DEMO_WAVE_MAP.get_or_init(|| {
        read_fixture_zlib("coastal/waves.json.zlib")
            .and_then(|raw| serde_json::from_slice(&raw).ok())
            .unwrap_or_default()
    })
}

pub fn acquire_demo_or_local_snapshot(
    channel_key: &str,
    place_idx: i32,
    seed: u64,
    demo_epoch_unix: u64,
    tick: u64,
    live_host: Option<&Arc<Snapshot>>,
) -> WdSnapshot {
    let epoch = demo_epoch_unix.wrapping_add(tick);
    let p_usize = place_idx.max(0) as usize;

    // 1. Upstream `worlddata_sources` demo & offline archive providers
    if let Some(up_snap) =
        try_upstream_demo_snapshot(channel_key, place_idx, seed, epoch, tick, live_host)
    {
        let badge = match worlddata_catalog::channel_by_key(channel_key).map(|c| c.source) {
            Some(worlddata_catalog::SourceKind::Local) if live_host.is_some() => "LOCAL",
            _ => "DEMO",
        };
        return normalize_upstream_snapshot(channel_key, badge, &up_snap, epoch);
    }

    // 2. Remaining deterministic Feed / Local / Visual / Reference channels
    build_deterministic_snapshot(channel_key, p_usize, seed, epoch, tick)
}

fn try_upstream_demo_snapshot(
    channel_key: &str,
    place_idx: i32,
    seed: u64,
    epoch: u64,
    tick: u64,
    live_host: Option<&Arc<Snapshot>>,
) -> Option<Snapshot> {
    let p_usize = place_idx.max(0) as usize;
    let mut s = providers::snapshot(channel_key, "", epoch);
    s.observed = epoch;

    match channel_key {
        "system" | "transfers" | "trees" => {
            if let Some(h) = live_host {
                Some((**h).clone())
            } else {
                Some(worlddata_sources::metrics::demo::snapshot(seed, epoch))
            }
        }
        "dart_tsunami" => {
            providers::dart::demo_at(&mut s, p_usize);
            Some(s)
        }
        "sounding_desk" => {
            providers::sounding::demo_at(&mut s, p_usize);
            Some(s)
        }
        "ocean_drifters" => {
            providers::drifters::regions::demo_at(&mut s, p_usize);
            Some(s)
        }
        "magnetometer" => {
            providers::magnetometer::demo_at(&mut s, p_usize);
            Some(s)
        }
        "earth_rotation" => {
            providers::demo_earth_rotation(&mut s);
            Some(s)
        }
        "earth_contact_sheet" => {
            providers::demo_earth_epic(&mut s);
            Some(s)
        }
        "exoplanet_atlas" => {
            providers::demo_exoplanets(&mut s);
            Some(s)
        }
        "fireball_archive" => {
            providers::demo_fireballs(&mut s, seed);
            Some(s)
        }
        "flyby_desk" => {
            providers::demo_flyby(&mut s);
            Some(s)
        }
        "radio_absorption" => {
            providers::demo_drap(&mut s, seed.wrapping_add(tick));
            Some(s)
        }
        "grid_pulse" => {
            providers::grid::demo_at(&mut s, p_usize);
            Some(s)
        }
        "river_gauge" => providers::river::archive(worlddata_model::RIVER_DEFAULT_STATION),
        "probe" => {
            let spec = worlddata_sources::probe::ProbeSpec::default();
            Some(worlddata_sources::probe::demo_snapshot(&spec, seed, tick))
        }
        "harbor_clockwork" => {
            s.ext = Some(Arc::new(ExtPayload::Harbor(Arc::new(
                providers::harbor::demo_harbor_at(p_usize),
            ))));
            Some(s)
        }
        "ocean_cargo" => {
            let oc = if p_usize.is_multiple_of(2) {
                providers::baltic_ais::demo().clone()
            } else {
                providers::ocean_ais::demo().clone()
            };
            s.ext = Some(Arc::new(ExtPayload::OceanCargo(Arc::new(oc))));
            Some(s)
        }
        "gamma_lab" => {
            s.ext = Some(Arc::new(ExtPayload::Gamma(Arc::new(
                providers::gamma::demo_gamma(),
            ))));
            Some(s)
        }
        "bgp_storm" => {
            s.ext = Some(Arc::new(ExtPayload::BgpStorm(Arc::new(
                providers::bgp::demo_bgp(),
            ))));
            Some(s)
        }
        "patch_gravity" => {
            s.ext = Some(Arc::new(ExtPayload::PatchGravity(Arc::new(
                providers::kev::demo_kev(),
            ))));
            Some(s)
        }
        "tor_mesh" => {
            s.ext = Some(Arc::new(ExtPayload::TorMesh(Arc::new(
                providers::tor_mesh::demo_tor_mesh(),
            ))));
            Some(s)
        }
        "ct_frontier" => {
            s.ext = Some(Arc::new(ExtPayload::CtFrontier(Arc::new(
                providers::ct_logs::demo_ct(),
            ))));
            Some(s)
        }
        "mempool_quarry" => {
            s.ext = Some(Arc::new(ExtPayload::Mempool(Arc::new(
                providers::mempool::demo_mempool(),
            ))));
            Some(s)
        }
        "ooni_pressure" => {
            s.ext = Some(Arc::new(ExtPayload::Ooni(Arc::new(
                providers::ooni::demo_ooni(),
            ))));
            Some(s)
        }
        "clock_orrery" => {
            s.ext = Some(Arc::new(ExtPayload::ClockOrrery(Arc::new(
                providers::clock_orrery::demo_clock_orrery(),
            ))));
            Some(s)
        }
        "cosmic_impact" => {
            s.ext = Some(Arc::new(ExtPayload::Cosmic(Arc::new(
                providers::cosmic::demo_cosmic(),
            ))));
            Some(s)
        }
        "dsn_now" => {
            s.ext = Some(Arc::new(ExtPayload::Dsn(Arc::new(
                providers::dsn::demo_dsn(),
            ))));
            Some(s)
        }
        "whodis" => {
            s.ext = Some(Arc::new(ExtPayload::Whodis(Arc::new(
                providers::whodis::demo_dossier(p_usize),
            ))));
            Some(s)
        }
        "path_prism" => {
            s.ext = Some(Arc::new(ExtPayload::NetRecon(Arc::new(
                providers::net_recon::demo_net_recon(),
            ))));
            Some(s)
        }
        "socket_matrix" => {
            s.ext = Some(Arc::new(ExtPayload::Sockets(Arc::new(
                providers::sockets::demo_sockets(),
            ))));
            Some(s)
        }
        "pod_forge" => {
            s.ext = Some(Arc::new(ExtPayload::PodForge(Arc::new(
                providers::containers::demo_pods(),
            ))));
            Some(s)
        }
        "lan_reef" => {
            s.ext = Some(Arc::new(ExtPayload::LanReef(Arc::new(
                providers::lan::demo_lan(),
            ))));
            Some(s)
        }
        "trace_lab" => {
            s.ext = Some(Arc::new(ExtPayload::TraceLab(Arc::new(
                providers::trace_lab::demo_trace_lab(),
            ))));
            Some(s)
        }
        "log_radar" => {
            s.ext = Some(Arc::new(ExtPayload::LogRadar(Arc::new(
                providers::log_radar::demo_log_radar(),
            ))));
            Some(s)
        }
        "rf_foundry" => {
            s.ext = Some(Arc::new(ExtPayload::RfFoundry(Arc::new(
                providers::rf_sdr::demo_rf_foundry(),
            ))));
            Some(s)
        }
        "fleet_rack" => {
            s.ext = Some(Arc::new(ExtPayload::Fleet(Arc::new(
                providers::fleet::demo_fleet(),
            ))));
            Some(s)
        }
        _ => None,
    }
}

fn build_deterministic_snapshot(
    channel_key: &str,
    place_idx: usize,
    seed: u64,
    epoch: u64,
    tick: u64,
) -> WdSnapshot {
    let meta = worlddata_catalog::channel_by_key(channel_key);
    let badge = match meta.map(|c| c.source) {
        Some(worlddata_catalog::SourceKind::Local) => "LOCAL",
        Some(worlddata_catalog::SourceKind::Archive) => "ARCHIVE",
        _ => "DEMO",
    };
    let title = meta.map_or(channel_key, |c| c.title);
    let mut b = SnapshotBuilder::new(channel_key, title, badge);
    b.observed_unix = epoch;

    match channel_key {
        "coastal" => {
            let cat = worlddata_sources::places::coastal::PLACES;
            let idx = places().resolve_local_place("coastal", place_idx as i32, cat.len());
            let st = &cat[idx];
            b.push_line(format!("{} ({}) — {}", st.name, st.id, st.region));
            let cmap = demo_coastal_map();
            if let Some([obs_mm, pred_mm]) = cmap.get(st.id).or_else(|| cmap.get("9414290")) {
                let mut ox = Vec::new();
                let mut oy = Vec::new();
                for (i, v) in obs_mm.iter().enumerate() {
                    if let Some(mm) = *v {
                        ox.push(i as f64 * 0.1);
                        oy.push(f64::from(mm) * 0.001);
                    }
                }
                let mut px = Vec::new();
                let mut py = Vec::new();
                for (i, v) in pred_mm.iter().enumerate() {
                    if let Some(mm) = *v {
                        px.push(i as f64 * 0.1);
                        py.push(f64::from(mm) * 0.001);
                    }
                }
                b.push_series("Observed Water Level", "m", ox, oy);
                b.push_series("Predicted Tide", "m", px, py);
            }
            for (i, p) in cat.iter().take(120).enumerate() {
                if let Some((la, lo)) = p.coordinates {
                    b.push_marker(la, lo, 0.0, 0.0, u32::from(i == idx), p.name);
                }
            }
        }
        "wave_watch" => {
            let cat = worlddata_sources::places::wave::PLACES;
            let idx = places().resolve_local_place("wave_watch", place_idx as i32, cat.len());
            let st = &cat[idx];
            b.push_line(format!("NDBC Buoy {} — {} ({})", st.id, st.name, st.region));
            let wmap = demo_wave_map();
            if let Some(rep) = wmap.get(st.id).or_else(|| wmap.get("46026")) {
                let mut xs = Vec::new();
                let mut hs = Vec::new();
                let mut dp = Vec::new();
                for (hi, slot) in rep.hours.iter().enumerate() {
                    if let Some(s) = slot {
                        xs.push(hi as f64 - 23.0);
                        hs.push(f64::from(s.meters));
                        if let Some(p) = s.dom_period {
                            dp.push(f64::from(p));
                        }
                    }
                }
                b.push_series("Significant Wave Height", "m", xs, hs);
                b.push_series_y("Dominant Wave Period", "s", dp);
            }
            for (i, p) in cat.iter().enumerate() {
                if let Some((la, lo)) = p.coordinates {
                    b.push_marker(la, lo, 0.0, 0.0, u32::from(i == idx), p.name);
                }
            }
        }
        "satellites" => {
            let mut alts = Vec::with_capacity(24);
            for i in 0..24 {
                let pt = worlddata_model::orbit::demo(i, seed, tick);
                alts.push(pt.value);
                b.push_marker(pt.lat, pt.lon, pt.value, pt.value, 1, &pt.label);
            }
            b.push_line("Orbital Tracking Deck: 24 LEO/MEO osculating two-body spacecraft");
            b.push_series_y("Orbital Altitude", "km", alts);
        }
        "globe" => {
            let (slat, slon) = subsolar(epoch);
            b.push_line(format!(
                "Global Composite Tracking — Subsolar ({slat:+.1}N, {slon:+.1}E)"
            ));
            let mut alts = Vec::new();
            for i in 0..18 {
                let pt = worlddata_model::orbit::demo(i, seed, tick);
                alts.push(pt.value);
                b.push_marker(pt.lat, pt.lon, pt.value, pt.value, 1, &pt.label);
            }
            for (lat, lon) in terminator_points(epoch, 36) {
                b.push_marker(lat, lon, 0.0, 0.0, 3, "Terminator");
            }
            b.push_series_y("Tracked Constellation Altitudes", "km", alts);
        }
        "flights" => {
            const CORRIDORS: &[(&str, f64, f64, f64, f64, f64)] = &[
                ("BAW283 LHR-LAX", 51.47, -0.45, 33.94, -118.40, 10.97),
                ("ANA106 HND-LAX", 35.55, 139.78, 33.94, -118.40, 11.28),
                ("AFR006 CDG-JFK", 49.01, 2.55, 40.64, -73.78, 10.67),
                ("SIA23 JFK-SIN", 40.64, -73.78, 1.36, 103.99, 11.89),
                ("QFA11 SYD-LAX", -33.95, 151.18, 33.94, -118.40, 11.58),
                ("DLH454 FRA-SFO", 50.03, 8.57, 37.62, -122.38, 10.97),
                ("UAE201 DXB-JFK", 25.25, 55.36, 40.64, -73.78, 11.58),
                ("JAL005 JFK-HND", 40.64, -73.78, 35.55, 139.78, 11.28),
            ];
            let mut speeds = Vec::new();
            for (i, &(call, la0, lo0, la1, lo1, alt_km)) in CORRIDORS.iter().enumerate() {
                let frac =
                    (((tick as f64 * 0.004) + (i as f64 * 0.13) + (seed % 97) as f64 * 0.01) % 1.0)
                        .clamp(0.0, 1.0);
                let lat = la0 + (la1 - la0) * frac;
                let lon = lo0 + (lo1 - lo0) * frac;
                let gs_kt = 468.0 + ((mix64(seed ^ i as u64) % 55) as f64);
                speeds.push(gs_kt);
                b.push_marker(lat, lon, alt_km, gs_kt, 2, call);
            }
            b.push_line("ADS-B Global Airspace Corridors — 8 heavy transoceanic tracks");
            b.push_series_y("Ground Speed", "kt", speeds);
        }
        "weather_radar" => {
            if let Some(g) = grid_fixture_get("weather_radar", 0) {
                b.attach_cached_grid(g);
            }
            b.push_line("Global Composite Doppler Reflectivity & Tropical Cyclone PIP Tracker");
            b.push_marker(23.5, -71.0, 0.0, 115.0, 3, "TC HELIOS (115 kt)");
            b.push_marker(17.8, 129.5, 0.0, 130.0, 4, "TYPHOON KESTREL (130 kt)");
            let winds: Vec<f64> = (0..24)
                .map(|h| 95.0 + 32.0 * (h as f64 * 0.13).sin().abs())
                .collect();
            b.push_series_y("Peak Eyewall Sustained Wind", "kt", winds);
        }
        "auroral_oval" => {
            if let Some(g) = grid_fixture_get("auroral_oval", 0) {
                b.attach_cached_grid(g);
                let cols = g.cols as usize;
                let meridian: Vec<f64> = (0..g.rows as usize)
                    .map(|r| f64::from(g.values[r * cols + cols / 2]))
                    .collect();
                b.push_series_y("Geomagnetic Meridian Aurora Probability", "%", meridian);
            }
            b.push_line("NOAA SWPC OVATION Prime North & South Geomagnetic Auroral Ovals");
        }
        "solar" => {
            let phase = (seed % 360) as f64 * 0.02 + tick as f64 * 0.01;
            let kp: Vec<f64> = (0..24)
                .map(|i| (3.2 + 2.4 * (phase + i as f64 * 0.35).sin()).clamp(0.3, 8.7))
                .collect();
            let bz: Vec<f64> = (0..60)
                .map(|m| -2.5 + 8.5 * (phase * 1.4 + m as f64 * 0.18).cos())
                .collect();
            b.push_line(format!(
                "NOAA SWPC Solar Wind & Planetary Kp={:.1}",
                kp.last().copied().unwrap_or(4.0)
            ));
            b.push_series_y("Planetary 3h Kp Index", "Kp", kp);
            b.push_series_y("DSCOVR L1 IMF Bz", "nT", bz);
        }
        "stocks" => {
            const TICKERS: &[(&str, f64)] = &[
                ("SPY", 584.20),
                ("QQQ", 512.40),
                ("NVDA", 138.60),
                ("MSFT", 446.10),
                ("AAPL", 232.80),
                ("GLD", 254.90),
            ];
            let &(sym, base) = &TICKERS[place_idx % TICKERS.len()];
            let mut price = base;
            let mut curve = Vec::with_capacity(64);
            for i in 0..64 {
                let h = mix64(seed ^ (i as u64).wrapping_add(tick / 4) ^ (place_idx as u64 * 97));
                let step = ((h % 2001) as f64 - 1000.0) * 0.0008;
                price = (price * (1.0 + step * 0.01)).max(1.0);
                curve.push(price);
            }
            b.push_line(format!(
                "{sym} {:.2} USD ({:+.2}%)",
                price,
                (price / base - 1.0) * 100.0
            ));
            b.push_series_y(&format!("{sym} Last Price"), "USD", curve);
        }
        "yield_curve" => {
            let mats = vec![0.25, 0.5, 1.0, 2.0, 5.0, 10.0, 30.0];
            let shift = ((seed % 41) as f64 - 20.0) * 0.01;
            let latest: Vec<f64> = vec![4.32, 4.28, 4.19, 4.12, 4.18, 4.31, 4.54]
                .into_iter()
                .map(|y| y + shift)
                .collect();
            let prior: Vec<f64> = latest.iter().map(|&y| y - 0.04).collect();
            b.push_line(format!(
                "U.S. Treasury Daily Par Yield Curve — 10Y {:.2}% | 2s10s {:+.0} bps",
                latest[5],
                (latest[5] - latest[3]) * 100.0
            ));
            b.push_series("Latest Par Yield", "%", mats.clone(), latest);
            b.push_series("Prior Par Yield", "%", mats, prior);
        }
        "seismology" => {
            let chains = worlddata_sources::plates::chains();
            let mut mags = Vec::new();
            for i in 0..48 {
                let h = mix64(seed ^ (i as u64 * 131));
                let chain = &chains[(h as usize) % chains.len().max(1)];
                let v = &chain.verts[(h as usize / 7) % chain.verts.len()];
                let mag = 3.2 + ((h % 46) as f64) * 0.1;
                let dep = 10.0 + ((h / 97 % 180) as f64);
                mags.push(mag);
                b.push_marker(
                    v.lat,
                    v.lon,
                    -dep,
                    mag,
                    chain.class as u32,
                    &format!("M{mag:.1} {} {}", chain.pair, chain.class.code()),
                );
            }
            b.push_line("USGS / Smithsonian Global Seismicity & PB2002 Tectonic Boundaries");
            b.push_series_y("Recent Earthquake Magnitudes", "Mw", mags);
        }
        "threats" | "global_threats" => {
            const CCS: &[&str] = &[
                "US", "CN", "RU", "NL", "DE", "BR", "IN", "SG", "GB", "FR", "KR", "VN",
            ];
            let mut vols = Vec::new();
            for (i, &cc) in CCS.iter().enumerate() {
                let cnt = 420.0 + ((mix64(seed ^ i as u64 ^ tick) % 2800) as f64);
                vols.push(cnt);
                if let Some((lat, lon)) = worlddata_sources::geo::country_position(cc) {
                    b.push_marker(lat, lon, 0.0, cnt, 1, &format!("{cc} ({cnt:.0} IOCs)"));
                }
            }
            b.push_line("NetAPI / SANS DShield HoneyPot & Active Scanner Telemetry");
            b.push_series_y("Scanner Reports by Origin", "reports", vols);
        }
        "weather" => {
            let cfg = default_source_config(place_idx);
            let city = &cfg.cities[place_idx % cfg.cities.len()];
            let hours: Vec<f64> = (0..48).map(f64::from).collect();
            let base_t = 15.5 - (city.lat.abs() - 35.0) * 0.32;
            let temps: Vec<f64> = hours
                .iter()
                .map(|&h| base_t + 5.4 * ((h - 9.0) * std::f64::consts::TAU / 24.0).sin())
                .collect();
            let winds: Vec<f64> = hours
                .iter()
                .map(|&h| 3.8 + 2.1 * (h * 0.25 + (seed % 11) as f64).cos().abs())
                .collect();
            b.push_line(format!(
                "{} — {:.1} C | 48-Hour Synoptic Forecast",
                city.name, temps[0]
            ));
            b.push_series("Hourly Temperature", "deg C", hours.clone(), temps);
            b.push_series("10m Wind Speed", "m/s", hours, winds);
            for c in &cfg.cities {
                b.push_marker(c.lat, c.lon, 0.0, base_t, 1, &c.name);
            }
        }
        "air_quality" => {
            let cfg = default_source_config(place_idx);
            let city = &cfg.cities[place_idx % cfg.cities.len()];
            let pm25: Vec<f64> = (0..48)
                .map(|h| 9.5 + 6.2 * (h as f64 * 0.22 + (seed % 13) as f64).sin().abs())
                .collect();
            let aqi: Vec<f64> = pm25.iter().map(|&p| p * 4.1).collect();
            let aqi0 = aqi[0];
            b.push_line(format!(
                "{} — Modeled PM2.5 {:.1} ug/m3 (US AQI {:.0})",
                city.name, pm25[0], aqi0
            ));
            b.push_series_y("PM2.5 Concentration", "ug/m3", pm25);
            b.push_series_y("Derived US AQI", "AQI", aqi);
            for c in &cfg.cities {
                b.push_marker(c.lat, c.lon, 0.0, aqi0, 1, &c.name);
            }
        }
        "status_deck" => {
            let mut lats = Vec::new();
            for (i, svc) in ServiceId::ALL.iter().enumerate() {
                let ms = 18.0 + ((mix64(seed ^ i as u64) % 34) as f64);
                b.push_line(format!("{}: Operational ({ms:.0} ms check)", svc.name()));
                lats.push(ms);
            }
            b.push_series_y("Endpoint Check Latency", "ms", lats);
        }
        "release_radar" => {
            let mut ages = Vec::new();
            for (i, &repo) in RELEASE_DEFAULT_REPOS.iter().enumerate() {
                let days = 2.0 + ((mix64(seed ^ i as u64) % 45) as f64);
                b.push_line(format!("{repo} — stable tag ({days:.0}d ago)"));
                ages.push(days);
            }
            b.push_series_y("Release Age", "days", ages);
        }
        "moon" => {
            const SYNODIC_S: f64 = 29.530_588_853 * 86_400.0;
            const NEW_MOON_2000: f64 = 947_182_440.0;
            let phase_cyc = ((epoch as f64 - NEW_MOON_2000) / SYNODIC_S).rem_euclid(1.0);
            let illum_pct = 50.0 * (1.0 - (std::f64::consts::TAU * phase_cyc).cos());
            b.push_line(format!(
                "Lunar Ephemeris — Illumination {:.1}% (Phase age {:.1} d)",
                illum_pct,
                phase_cyc * 29.53
            ));
            let hrs: Vec<f64> = (0..=24).map(f64::from).collect();
            let alts: Vec<f64> = (0..=24)
                .map(|h| lunar_look_angles(epoch + h * 3600, 37.77, -122.42).0)
                .collect();
            b.push_series("24h Lunar Elevation", "deg", hrs, alts);
        }
        "daylight" => {
            let cities = daylight_cities();
            let idx = places().resolve_local_place("daylight", place_idx as i32, cities.len());
            let city = cities.get(idx).unwrap_or(&cities[0]);
            let (lat, lon) = city.coordinates.unwrap_or((37.7749, -122.4194));
            let day_start = epoch / 86_400 * 86_400;
            let mut hrs = Vec::with_capacity(97);
            let mut elevs = Vec::with_capacity(97);
            let mut daylight_min = 0usize;
            for step in 0..=96 {
                let t = day_start + step * 900;
                let el = solar_elevation_deg(t, lat, lon);
                if el >= -0.833 && step < 96 {
                    daylight_min += 15;
                }
                hrs.push(step as f64 * 0.25);
                elevs.push(el);
            }
            b.push_line(format!(
                "{} ({}) — Daylight {}h {:02}m",
                city.name,
                city.region,
                daylight_min / 60,
                daylight_min % 60
            ));
            b.push_series("Solar Elevation", "deg", hrs, elevs);
            b.push_marker(lat, lon, 0.0, daylight_min as f64 / 60.0, 1, city.name);
            let (slat, slon) = subsolar(epoch);
            b.push_marker(slat, slon, 0.0, 90.0, 2, "Subsolar Zenith");
        }
        "scope" => {
            let phase = tick as f64 * 0.12 + (seed % 97) as f64 * 0.1;
            let wave: Vec<f64> = (0..128)
                .map(|i| {
                    let t = i as f64 * 0.09 + phase;
                    0.62 * t.sin() + 0.24 * (2.0 * t + 0.4).sin() + 0.11 * (5.0 * t).cos()
                })
                .collect();
            let fft: Vec<f64> = (0..64)
                .map(|k| {
                    let f = k as f64;
                    -72.0
                        + 54.0 * (-0.5 * ((f - 6.0) / 1.4).powi(2)).exp()
                        + 36.0 * (-0.5 * ((f - 12.0) / 1.8).powi(2)).exp()
                        + 22.0 * (-0.5 * ((f - 30.0) / 2.2).powi(2)).exp()
                })
                .collect();
            b.push_line("Audio Oscilloscope & 64-Bin Hann FFT Analyzer (-14.2 dBFS RMS)");
            b.push_series_y("PCM Waveform", "norm", wave);
            b.push_series_y("FFT Magnitude", "dBFS", fft);
        }
        "grid_hum" => {
            let enf: Vec<f64> = (0..120)
                .map(|i| {
                    let t = (tick + i) as f64 * 0.08 + (seed % 53) as f64;
                    60.000 + 0.018 * t.sin() + 0.006 * (t * 2.7).cos()
                })
                .collect();
            b.push_line(format!(
                "Goertzel Mains ENF Synchroscope: {:.4} Hz ({:+.1} mHz)",
                enf.last().copied().unwrap_or(60.0),
                (enf.last().copied().unwrap_or(60.0) - 60.0) * 1000.0
            ));
            b.push_series_y("Mains Frequency", "Hz", enf);
        }
        "files" => {
            b.push_line("Workspace Index — crates/, include/, manifest/, fixtures/, assets/");
            let sizes = vec![420.0, 1280.0, 860.0, 3260.0, 19850.0, 580.0, 258.0, 190.0];
            b.push_series_y("Directory Footprint", "KiB", sizes);
        }
        "logs" | "pulse_log" => {
            b.push_line(format!(
                "[{epoch}] INFO  telemetry.bus — {} channels synchronized",
                worlddata_catalog::CHANNELS.len()
            ));
            b.push_line(format!(
                "[{epoch}] OK    guardrail.commercial — attribution verified"
            ));
            let rates: Vec<f64> = (0..48)
                .map(|i| 12.0 + ((mix64(seed ^ (tick + i)) % 35) as f64))
                .collect();
            b.push_series_y("Event Bus Throughput", "events/s", rates);
        }
        "plasma" => {
            let (rows, cols) = (36usize, 64usize);
            let t = tick as f32 * 0.08 + (seed % 100) as f32 * 0.1;
            let mut vals = Vec::with_capacity(rows * cols);
            for r in 0..rows {
                for c in 0..cols {
                    let x = c as f32 * 0.16;
                    let y = r as f32 * 0.18;
                    let v =
                        (x + t).sin() + (y - t * 0.7).cos() + ((x * x + y * y).sqrt() - t).sin();
                    vals.push(v);
                }
            }
            b.push_line("2D Harmonic Interference Field (36x64 scalar lattice)");
            let slice: Vec<f64> = vals[18 * cols..19 * cols]
                .iter()
                .map(|&v| f64::from(v))
                .collect();
            b.set_grid(rows, cols, vals);
            b.push_series_y("Midplane Interference Wave", "amp", slice);
        }
        "randomart" => {
            let (rows, cols) = (9usize, 17usize);
            let mut board = vec![0.0f32; rows * cols];
            let (mut r, mut c) = (4isize, 8isize);
            let mut bits = mix64(seed ^ tick);
            for step in 0..64 {
                if step == 32 {
                    bits = mix64(bits ^ 0xA5A5_5A5A);
                }
                let dir = bits & 3;
                bits >>= 2;
                r = (r + if dir & 2 != 0 { 1 } else { -1 }).clamp(0, 8);
                c = (c + if dir & 1 != 0 { 1 } else { -1 }).clamp(0, 16);
                board[r as usize * cols + c as usize] += 1.0;
            }
            b.push_line("OpenSSH Drunken-Bishop SHA256 Fingerprint Visitation Grid (17x9)");
            b.set_grid(rows, cols, board);
        }
        _ => {
            // Remaining visual/reference utilities (`wireframe`, `matrix`, `starfield`, `opsec`,
            // `code`, `hex`, `passwords`, `banners`, `manuals`, `ascii`)
            b.push_line(format!(
                "{title} — {}",
                meta.map_or("Procedural instrument stream", |c| c.description)
            ));
            if channel_key == "manuals" {
                b.push_line("Keys: [/] Library | [p] Places | [X] Guardrails | [Ctrl+F7] 3D Plots | [Ctrl+F9] 3D Relief | [L] 2.5x Loupe | [Ctrl+P] PDF Report");
            }
            let wave: Vec<f64> = (0..48)
                .map(|i| {
                    let h = mix64(seed ^ (i as u64).wrapping_add(tick));
                    ((i as f64 * 0.21).sin() * 40.0 + 50.0) + ((h % 100) as f64 * 0.1)
                })
                .collect();
            b.push_series_y("Stream Cadence Profile", "units", wave);
        }
    }

    b.finish()
}
