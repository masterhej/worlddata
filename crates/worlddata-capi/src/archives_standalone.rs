// SPDX-License-Identifier: MIT OR Apache-2.0
//! Decoders for all 44 standalone scientific archive fixtures in `fixtures/`.

use crate::fixtures::{
    grid_fixture_get, mola_sites, read_fixture_bytes, read_fixture_string, read_fixture_zlib,
    saturn_uvis,
};
use crate::maps_places::{CANYON_SITES, EHT_STATIONS, SIERRA_SITES, places};
use crate::snapshot_model::{SnapshotBuilder, WdSnapshot};
use serde::Deserialize;
use worlddata_model::codec::try_inflate_zlib;

pub fn acquire_standalone_archive(channel_key: &str, place_idx: i32) -> Option<WdSnapshot> {
    match channel_key {
        "mars_relief" => decode_mars_relief(place_idx),
        "saturn_occultation" => decode_saturn_occultation(),
        "canyon_relief" => decode_canyon_relief(place_idx),
        "sierra_snow" => decode_sierra_snow(place_idx),
        "polar_ice" => decode_polar_ice(place_idx),
        "solar_butterfly" => decode_solar_butterfly(),
        "solar_radio" => decode_solar_radio(place_idx),
        "wasp39" => decode_wasp39(),
        "supernova" => decode_supernova(place_idx),
        "ridgecrest" => decode_ridgecrest(),
        "wave_spectrum" => decode_wave_spectrum(place_idx),
        "aerosol_prism" => decode_aerosol_prism(place_idx),
        "grid_eclipse" => decode_grid_eclipse(place_idx),
        "kilauea_pressure" => decode_kilauea_pressure(place_idx),
        "cascadia_gps" => decode_cascadia_gps(place_idx),
        "gatun_replay" => decode_gatun_replay(),
        "port_flow" => decode_port_flow(),
        "pacific_harbor" => decode_pacific_harbor(place_idx),
        "erie_replay" => decode_erie_replay(place_idx),
        "tortugas_cutaway" => decode_tortugas_cutaway(),
        "superior_ice" => decode_superior_ice(place_idx),
        "enso_replay" => decode_enso_replay(place_idx),
        "carbon_helix" => decode_carbon_helix(place_idx),
        "ice_core" => decode_ice_core(),
        "polar_soundings" => decode_polar_soundings(),
        "gravis" => decode_gravis(place_idx),
        "soil_pulse" => decode_soil_pulse(place_idx),
        "merced" => decode_merced(),
        "hunga_lightning" => decode_hunga_lightning(),
        "migration_radar" => decode_migration_radar(place_idx),
        "collision" => decode_collision(),
        "swot_water" => decode_swot_water(place_idx),
        "coral_thermal_memory" => decode_coral_thermal_memory(),
        "rail_replay" => decode_rail_replay(place_idx),
        "border_replay" => decode_border_replay(),
        "battery_clock" => decode_battery_clock(place_idx),
        "ethanol_flow_stock" => decode_ethanol_flow_stock(),
        "real_gdp_expenditure" => decode_real_gdp_expenditure(),
        "eclipse_shadow" => decode_eclipse_shadow(place_idx),
        "subsurface_lab" => decode_subsurface_lab(),
        "eht_array" => decode_eht_array(),
        "transit_lab" => decode_transit_lab(place_idx),
        "mars_impact" => decode_mars_impact(),
        "mars_weather" => decode_mars_weather(place_idx),
        _ => None,
    }
}

fn decode_mars_relief(place_idx: i32) -> Option<WdSnapshot> {
    let idx = places().resolve_local_place("mars_relief", place_idx, 2) % 2;
    let site = mola_sites().get(idx)?;
    let mut b = SnapshotBuilder::new(
        "mars_relief",
        if idx == 0 {
            "NASA MGS MOLA // Olympus Mons"
        } else {
            "NASA MGS MOLA // Hebes Chasma"
        },
        "ARCHIVE",
    );
    b.push_line(format!(
        "MOLA 16-ppd MEGDR: {}x{} cells ({} m .. +{} m areoid)",
        site.view.rows, site.view.cols, site.view.min_m, site.view.max_m
    ));
    if let Some(g) = grid_fixture_get("mars_relief", idx as i32) {
        b.attach_cached_grid(g);
    }
    let rows = site.view.rows as usize;
    let cols = site.view.cols as usize;
    let mid_r = rows / 2;
    let transect: Vec<f64> = (0..cols)
        .map(|c| f64::from(site.metres[mid_r * cols + c]))
        .collect();
    b.push_series_y("West-East Elevation Transect", "m", transect);
    for lm in &site.view.landmarks[..site.view.landmark_count as usize] {
        let label = unsafe { crate::types::cstr_opt(lm.name) }.unwrap_or("Landmark");
        b.push_marker(
            f64::from(lm.lat),
            f64::from(lm.lon),
            f64::from(lm.elev_m) * 0.001,
            f64::from(lm.elev_m),
            1,
            label,
        );
    }
    Some(b.finish())
}

fn decode_saturn_occultation() -> Option<WdSnapshot> {
    let sat = saturn_uvis()?;
    let mut b = SnapshotBuilder::new(
        "saturn_occultation",
        "NASA PDS Cassini UVIS // 2008-111 Solar Ingress",
        "ARCHIVE",
    );
    b.push_line(format!(
        "Cassini UVIS EUV Solar Occultation: {} radial samples ({:.0} .. {:.0} km)",
        sat.samples.len(),
        f64::from(sat.view.inner_m) * 1e-3,
        f64::from(sat.view.outer_m) * 1e-3
    ));
    let radii_km: Vec<f64> = sat
        .samples
        .iter()
        .map(|s| f64::from(s.radius_m) * 1e-3)
        .collect();
    let tau: Vec<f64> = sat
        .samples
        .iter()
        .map(|s| f64::from(s.tau_e5) * 1e-5)
        .collect();
    let trans: Vec<f64> = sat
        .samples
        .iter()
        .map(|s| f64::from(s.transparency_milli) * 1e-3)
        .collect();
    b.push_series("Normal Optical Depth (tau)", "tau", radii_km.clone(), tau);
    b.push_series("EUV Ring Transparency", "I/I0", radii_km, trans);
    Some(b.finish())
}

fn decode_canyon_relief(place_idx: i32) -> Option<WdSnapshot> {
    let idx = places().resolve_local_place("canyon_relief", place_idx, CANYON_SITES.len());
    let (_, name, lat, lon) = CANYON_SITES[idx];
    let g = grid_fixture_get("canyon_relief", idx as i32)?;
    let mut b = SnapshotBuilder::new(
        "canyon_relief",
        format!("NOAA ETOPO 2022 // {name}"),
        "ARCHIVE",
    );
    b.push_line(format!(
        "{name} — {}x{} cells ({:.0} m .. {:.0} m EGM2008)",
        g.rows, g.cols, g.min_val, g.max_val
    ));
    b.attach_cached_grid(g);
    let mid_r = (g.rows as usize) / 2;
    let cols = g.cols as usize;
    let transect: Vec<f64> = (0..cols)
        .map(|c| f64::from(g.values[mid_r * cols + c]))
        .collect();
    b.push_series_y("Bathymetric Cross-Section", "m", transect);
    for (i, &(_, cname, clat, clon)) in CANYON_SITES.iter().enumerate() {
        b.push_marker(
            clat,
            clon,
            0.0,
            f64::from(g.min_val),
            u32::from(i == idx),
            cname,
        );
    }
    let _ = (lat, lon);
    Some(b.finish())
}

fn decode_sierra_snow(place_idx: i32) -> Option<WdSnapshot> {
    let idx = places().resolve_local_place("sierra_snow", place_idx, SIERRA_SITES.len());
    let (_, name, region, lat, lon) = SIERRA_SITES[idx];
    let g = grid_fixture_get("sierra_snow", idx as i32)?;
    let mut b = SnapshotBuilder::new(
        "sierra_snow",
        format!("USGS 3DEP + NRCS SNOTEL // {name}"),
        "ARCHIVE",
    );
    b.push_line(format!(
        "{name} ({region}) — 3DEP 96x96 relief ({:.0}..{:.0} m) + SNOTEL WY2022-23",
        g.min_val, g.max_val
    ));
    b.attach_cached_grid(g);
    if let Some(csv) = read_fixture_string("sierra_snow/sierra-snotel-daily.csv") {
        let mut first_station = String::new();
        let mut swe = Vec::new();
        let mut depth = Vec::new();
        for line in csv.lines().skip(1) {
            let mut p = line.split(',');
            let (Some(st), Some(_dt), Some(sw_s), Some(dp_s)) =
                (p.next(), p.next(), p.next(), p.next())
            else {
                continue;
            };
            if first_station.is_empty() {
                first_station = st.to_string();
            }
            if st == first_station {
                if let Ok(v) = sw_s.parse::<f64>() {
                    swe.push(v);
                }
                if let Ok(v) = dp_s.parse::<f64>() {
                    depth.push(v);
                }
            } else if !swe.is_empty() {
                break;
            }
        }
        b.push_series_y(&format!("SNOTEL #{first_station} SWE"), "in", swe);
        b.push_series_y(&format!("SNOTEL #{first_station} Snow Depth"), "in", depth);
    }
    b.push_marker(
        lat,
        lon,
        f64::from(g.max_val) * 0.001,
        f64::from(g.max_val),
        1,
        name,
    );
    Some(b.finish())
}

fn decode_polar_ice(place_idx: i32) -> Option<WdSnapshot> {
    let mut b = SnapshotBuilder::new(
        "polar_ice",
        "NOAA/NSIDC Sea Ice Index v4 (G02135)",
        "ARCHIVE",
    );
    if let Some(g) = grid_fixture_get("polar_ice", place_idx) {
        b.push_line(format!("{} ({}x{} 25km grid)", g.title_str, g.rows, g.cols));
        b.attach_cached_grid(g);
    }
    let csv = read_fixture_string("polar_ice/paired-extent.csv")?;
    let mut n_ext = Vec::new();
    let mut n_med = Vec::new();
    let mut s_ext = Vec::new();
    for line in csv.lines().skip(1) {
        let f: Vec<&str> = line.split(',').collect();
        if f.len() >= 10 {
            if let Ok(v) = f[1].parse::<f64>() {
                n_ext.push(v);
            }
            if let Ok(v) = f[3].parse::<f64>() {
                n_med.push(v);
            }
            if let Ok(v) = f[7].parse::<f64>() {
                s_ext.push(v);
            }
        }
    }
    b.push_line(format!(
        "Paired daily polar extent records: {} days",
        n_ext.len()
    ));
    b.push_series_y("Arctic Extent", "M km2", n_ext);
    b.push_series_y("Arctic 1981-2010 Median", "M km2", n_med);
    b.push_series_y("Antarctic Extent", "M km2", s_ext);
    Some(b.finish())
}

fn decode_solar_butterfly() -> Option<WdSnapshot> {
    let bytes = read_fixture_bytes("solar_butterfly/solar-butterfly.cbf")?;
    if bytes.len() < 10 || &bytes[0..4] != b"CBF1" {
        return None;
    }
    let first_rot = u16::from_le_bytes([bytes[4], bytes[5]]);
    let rot_count = u16::from_le_bytes([bytes[6], bytes[7]]) as usize;
    let bins = u16::from_le_bytes([bytes[8], bytes[9]]) as usize;
    let mut b = SnapshotBuilder::new(
        "solar_butterfly",
        "NASA Marshall RGO/USAF/NOAA Sunspot Butterfly",
        "ARCHIVE",
    );
    b.push_line(format!(
        "Carrington Rotations {}..{} ({} rotations x {} sin-latitude bins)",
        first_rot,
        first_rot as usize + rot_count - 1,
        rot_count,
        bins
    ));
    if let Some(g) = grid_fixture_get("solar_butterfly", 0) {
        b.attach_cached_grid(g);
    }
    let mut rots = Vec::with_capacity(rot_count);
    let mut north = Vec::with_capacity(rot_count);
    let mut south = Vec::with_capacity(rot_count);
    for r in 0..rot_count {
        let mut s_sum = 0.0f64;
        let mut n_sum = 0.0f64;
        for bin in 0..bins {
            let off = 10 + (r * bins + bin) * 2;
            let v = f64::from(u16::from_le_bytes([bytes[off], bytes[off + 1]]));
            if bin < bins / 2 {
                s_sum += v;
            } else {
                n_sum += v;
            }
        }
        rots.push(f64::from(first_rot) + r as f64);
        north.push(n_sum);
        south.push(s_sum);
    }
    b.push_series("Northern Hemisphere Area", "uHem", rots.clone(), north);
    b.push_series("Southern Hemisphere Area", "uHem", rots, south);
    Some(b.finish())
}

fn decode_solar_radio(place_idx: i32) -> Option<WdSnapshot> {
    let g = grid_fixture_get("solar_radio", place_idx)?;
    let mut b = SnapshotBuilder::new("solar_radio", g.title_str.clone(), "ARCHIVE");
    b.push_line(format!(
        "{} — {} minutes x {} RAD2 50kHz channels",
        g.title_str, g.rows, g.cols
    ));
    let rows = g.rows as usize;
    let cols = g.cols as usize;
    let peak_series: Vec<f64> = (0..rows)
        .map(|r| {
            g.values[r * cols..(r + 1) * cols]
                .iter()
                .copied()
                .fold(0.0f32, f32::max) as f64
        })
        .collect();
    b.attach_cached_grid(g);
    b.push_series_y("Peak Type II Burst Envelope", "dB", peak_series);
    Some(b.finish())
}

fn decode_wasp39() -> Option<WdSnapshot> {
    let csv = read_fixture_string("wasp39/wasp39-native-bins.csv")?;
    let mut b = SnapshotBuilder::new(
        "wasp39",
        "JWST NIRISS/SOSS & HST WFC3 // WASP-39b Transmission",
        "ARCHIVE",
    );
    let mut by_inst: std::collections::BTreeMap<String, (Vec<f64>, Vec<f64>)> =
        std::collections::BTreeMap::new();
    for line in csv.lines().skip(1) {
        let f: Vec<&str> = line.split(',').collect();
        if f.len() >= 5
            && let (Ok(wl), Ok(depth)) = (f[1].parse::<f64>(), f[3].parse::<f64>())
        {
            let entry = by_inst.entry(f[0].to_string()).or_default();
            entry.0.push(wl);
            entry.1.push(depth);
        }
    }
    b.push_line(format!(
        "WASP-39b Native Transmission Spectra ({} reductions, CO2/H2O absorption)",
        by_inst.len()
    ));
    for (inst, (xs, ys)) in by_inst {
        b.push_series(&inst, "ppm", xs, ys);
    }
    Some(b.finish())
}

fn decode_supernova(place_idx: i32) -> Option<WdSnapshot> {
    let csv = read_fixture_string("supernova/ztf-dr1.csv")?;
    let obj_target = (place_idx.max(0) as usize) % 3;
    let obj_str = obj_target.to_string();
    let names = [
        "ZTF18aaxdrjn (Type Ia)",
        "ZTF18aaumeys (Ia 91T-like)",
        "ZTF18aayjvve (Type Ia)",
    ];
    let mut b = SnapshotBuilder::new(
        "supernova",
        format!("ZTF Type Ia DR1 // {}", names[obj_target]),
        "ARCHIVE",
    );
    b.push_line(format!(
        "{} — Multi-band g/r/i forced photometry",
        names[obj_target]
    ));
    for (band_key, label) in [
        ("p48g", "ZTF g-band"),
        ("p48r", "ZTF r-band"),
        ("p48i", "ZTF i-band"),
    ] {
        let mut xs = Vec::new();
        let mut ys = Vec::new();
        for line in csv.lines().skip(1) {
            let f: Vec<&str> = line.split(',').collect();
            if f.len() >= 5
                && f[0] == obj_str
                && f[2] == band_key
                && let (Ok(jd), Ok(flux)) = (f[1].parse::<f64>(), f[3].parse::<f64>())
            {
                xs.push(jd - 2_400_000.5);
                ys.push(flux);
            }
        }
        b.push_series(label, "flux", xs, ys);
    }
    Some(b.finish())
}

fn decode_ridgecrest() -> Option<WdSnapshot> {
    let moment = read_fixture_string("ridgecrest/moment.csv")?;
    let catalog = read_fixture_string("ridgecrest/catalog.csv")?;
    let mut b = SnapshotBuilder::new(
        "ridgecrest",
        "USGS Finite-Fault & ComCat // 2019 M7.1 Ridgecrest Rupture",
        "ARCHIVE",
    );
    let mut t_xs = Vec::new();
    let mut m_ys = Vec::new();
    for line in moment.lines().skip(1) {
        if let Some((a, v)) = line.split_once(',')
            && let (Ok(x), Ok(y)) = (a.parse::<f64>(), v.parse::<f64>())
        {
            t_xs.push(x);
            m_ys.push(y);
        }
    }
    b.push_series("Normalized Moment Rate", "M/M_peak", t_xs, m_ys);
    let mut quakes = 0usize;
    for line in catalog.lines().skip(1) {
        let f: Vec<&str> = line.split(',').collect();
        if f.len() >= 6
            && let (Ok(lon), Ok(lat), Ok(dep), Ok(mag)) = (
                f[2].parse::<f64>(),
                f[3].parse::<f64>(),
                f[4].parse::<f64>(),
                f[5].parse::<f64>(),
            )
        {
            quakes += 1;
            if mag >= 3.6 && b.markers.len() < 200 {
                b.push_marker(lat, lon, -dep, mag, u32::from(mag >= 5.0), f[0]);
            }
        }
    }
    b.push_line(format!(
        "Ridgecrest M7.1 finite-fault moment release + {quakes} first-week events"
    ));
    Some(b.finish())
}

fn decode_wave_spectrum(place_idx: i32) -> Option<WdSnapshot> {
    let g = grid_fixture_get("wave_spectrum", place_idx)?;
    let mut b = SnapshotBuilder::new(
        "wave_spectrum",
        "NOAA NDBC 46026 // San Francisco Spectral Replay",
        "ARCHIVE",
    );
    b.push_line(format!(
        "NDBC Buoy 46026: {} spectral scans x {} frequency bins (peak {:.2} m^2/Hz)",
        g.rows, g.cols, g.max_val
    ));
    let rows = g.rows as usize;
    let cols = g.cols as usize;
    let energy: Vec<f64> = (0..rows)
        .map(|r| {
            g.values[r * cols..(r + 1) * cols]
                .iter()
                .map(|&v| f64::from(v))
                .sum::<f64>()
        })
        .collect();
    b.attach_cached_grid(g);
    b.push_series_y("Integrated Spectral Variance", "m^2/Hz*bins", energy);
    b.push_marker(37.750, -122.838, 0.0, f64::from(g.max_val), 1, "NDBC 46026");
    Some(b.finish())
}

fn decode_aerosol_prism(place_idx: i32) -> Option<WdSnapshot> {
    let csv = read_fixture_string("aerosol_prism/direct-sun.csv")?;
    let mut sites: Vec<String> = Vec::new();
    for line in csv.lines().skip(1) {
        if let Some((site, _)) = line.split_once(',')
            && !sites.iter().any(|s| s == site)
        {
            sites.push(site.to_string());
        }
    }
    if sites.is_empty() {
        return None;
    }
    let chosen = &sites[(place_idx.max(0) as usize) % sites.len()];
    let mut b = SnapshotBuilder::new(
        "aerosol_prism",
        format!("NASA AERONET v3 L2.0 // {chosen}"),
        "ARCHIVE",
    );
    b.push_line(format!("AERONET Direct-Sun Optical Depth — Site {chosen}"));
    for (col, name, unit) in [
        (4usize, "AOD 675nm", "tau"),
        (5usize, "AOD 870nm", "tau"),
        (6usize, "AOD 1020nm", "tau"),
        (7usize, "Angstrom 440-870", "alpha"),
    ] {
        let mut ys = Vec::new();
        for line in csv.lines().skip(1) {
            let f: Vec<&str> = line.split(',').collect();
            if f.len() > col
                && f[0] == chosen
                && let Ok(v) = f[col].parse::<f64>()
            {
                ys.push(v);
            }
        }
        b.push_series_y(name, unit, ys);
    }
    Some(b.finish())
}

fn decode_grid_eclipse(place_idx: i32) -> Option<WdSnapshot> {
    let csv = read_fixture_string("grid_eclipse/reported.csv")?;
    let mut bas: Vec<String> = Vec::new();
    for line in csv.lines().skip(1) {
        if let Some((ba, _)) = line.split_once(',')
            && !bas.iter().any(|s| s == ba)
        {
            bas.push(ba.to_string());
        }
    }
    let chosen = bas.get((place_idx.max(0) as usize) % bas.len().max(1))?;
    let mut b = SnapshotBuilder::new(
        "grid_eclipse",
        format!("EIA-930 2024 Solar Eclipse // {chosen}"),
        "ARCHIVE",
    );
    b.push_line(format!(
        "EIA-930 Balancing Authority {chosen} — 2024-04-08 Total Solar Eclipse vs Baseline"
    ));
    let mut solar_ecl = Vec::new();
    let mut solar_ref = Vec::new();
    let mut demand_ecl = Vec::new();
    for line in csv.lines().skip(1) {
        let f: Vec<&str> = line.split(',').collect();
        if f.len() >= 13 && f[0] == chosen {
            let sol = f[4].parse::<f64>().unwrap_or(0.0);
            let dem = f[12].parse::<f64>().unwrap_or(0.0);
            if f[1] == "2024-04-08" {
                solar_ecl.push(sol);
                demand_ecl.push(dem);
            } else if f[1] == "2024-04-01" {
                solar_ref.push(sol);
            }
        }
    }
    b.push_series_y("Eclipse Day Solar (Apr 8)", "MW", solar_ecl);
    b.push_series_y("Reference Solar (Apr 1)", "MW", solar_ref);
    b.push_series_y("Grid Demand (Apr 8)", "MW", demand_ecl);
    Some(b.finish())
}

fn decode_kilauea_pressure(place_idx: i32) -> Option<WdSnapshot> {
    let g = grid_fixture_get("kilauea_pressure", place_idx)?;
    let csv = read_fixture_string("kilauea_pressure/rms.csv")?;
    let mut b = SnapshotBuilder::new(
        "kilauea_pressure",
        "EarthScope / USGS Volcano Infrasound",
        "ARCHIVE",
    );
    b.attach_cached_grid(g);
    let mut by_st: Vec<(String, Vec<f64>)> = Vec::new();
    for line in csv.lines().skip(1) {
        let f: Vec<&str> = line.split(',').collect();
        if f.len() >= 3
            && let Ok(v) = f[2].parse::<f64>()
        {
            if let Some(entry) = by_st.iter_mut().find(|(s, _)| s == f[0]) {
                entry.1.push(v);
            } else {
                by_st.push((f[0].to_string(), vec![v]));
            }
        }
    }
    let pair_base = ((place_idx.max(0) as usize) % (by_st.len() / 2).max(1)) * 2;
    for (st, vals) in by_st.into_iter().skip(pair_base).take(2) {
        b.push_line(format!(
            "Sensor {st}: {} 10-second calibrated RMS windows",
            vals.len()
        ));
        b.push_series_y(&format!("{st} Infrasound RMS"), "Pa", vals);
    }
    Some(b.finish())
}

fn decode_cascadia_gps(place_idx: i32) -> Option<WdSnapshot> {
    let daily = read_fixture_string("cascadia_gps/daily.csv")?;
    let regions = read_fixture_string("cascadia_gps/regions.csv")?;
    let mut sites: Vec<String> = Vec::new();
    for line in daily.lines().skip(1) {
        if let Some((s, _)) = line.split_once(',')
            && !sites.iter().any(|x| x == s)
        {
            sites.push(s.to_string());
        }
    }
    let chosen = sites.get((place_idx.max(0) as usize) % sites.len().max(1))?;
    let mut b = SnapshotBuilder::new(
        "cascadia_gps",
        format!("NGL Daily GNSS Displacement // {chosen}"),
        "ARCHIVE",
    );
    b.push_line(format!(
        "GNSS Station {chosen} — 1999 Episodic Tremor & Slip Replay"
    ));
    let (mut e_mm, mut n_mm, mut u_mm) = (Vec::new(), Vec::new(), Vec::new());
    for line in daily.lines().skip(1) {
        let f: Vec<&str> = line.split(',').collect();
        if f.len() >= 6 && f[0] == chosen {
            if let Ok(v) = f[3].parse::<f64>() {
                e_mm.push(v);
            }
            if let Ok(v) = f[4].parse::<f64>() {
                n_mm.push(v);
            }
            if let Ok(v) = f[5].parse::<f64>() {
                u_mm.push(v);
            }
        }
    }
    b.push_series_y("East Displacement", "mm", e_mm);
    b.push_series_y("North Displacement", "mm", n_mm);
    b.push_series_y("Vertical Displacement", "mm", u_mm);
    for line in regions.lines().skip(1) {
        let f: Vec<&str> = line.split(',').collect();
        if f.len() >= 5
            && let (Ok(lat), Ok(lon)) = (f[3].parse::<f64>(), f[4].parse::<f64>())
        {
            b.push_marker(lat, lon, 0.0, 0.0, u32::from(f[1] == chosen), f[1]);
        }
    }
    Some(b.finish())
}

fn decode_gatun_replay() -> Option<WdSnapshot> {
    let levels = read_fixture_bytes("gatun_replay/levels.bin")?;
    let transits = read_fixture_string("gatun_replay/transits.csv")?;
    let mut b = SnapshotBuilder::new(
        "gatun_replay",
        "Panama Canal Authority // Gatun Lake & Lock Transits",
        "ARCHIVE",
    );
    let lvl_ft: Vec<f64> = levels
        .as_chunks::<2>()
        .0
        .iter()
        .map(|&c| f64::from(u16::from_le_bytes(c)) * 0.01)
        .collect();
    b.push_line(format!(
        "Gatun Lake Elevation: {} daily readings (2024-01..08)",
        lvl_ft.len()
    ));
    b.push_series_y("Gatun Lake Elevation", "ft PLD", lvl_ft);
    let mut tot = Vec::new();
    for line in transits.lines().skip(1) {
        let f: Vec<&str> = line.split(',').collect();
        if f.len() >= 5
            && let Ok(v) = f[4].parse::<f64>()
        {
            tot.push(v);
        }
    }
    b.push_series_y("Monthly Canal Transits", "vessels", tot);
    b.push_marker(9.118, -79.922, 0.0, 81.5, 1, "Gatun Locks");
    Some(b.finish())
}

fn decode_port_flow() -> Option<WdSnapshot> {
    let csv = read_fixture_string("port_flow/portla-flow.csv")?;
    let mut b = SnapshotBuilder::new(
        "port_flow",
        "Port of Los Angeles // Monthly Container TEU Flow",
        "ARCHIVE",
    );
    let (mut imp_load, mut exp_load, mut exp_emp) = (Vec::new(), Vec::new(), Vec::new());
    for line in csv.lines().skip(1) {
        let f: Vec<&str> = line.split(',').collect();
        if f.len() >= 5 {
            if let Ok(v) = f[1].parse::<f64>() {
                imp_load.push(v);
            }
            if let Ok(v) = f[3].parse::<f64>() {
                exp_load.push(v);
            }
            if let Ok(v) = f[4].parse::<f64>() {
                exp_emp.push(v);
            }
        }
    }
    b.push_line(format!(
        "Port of Los Angeles container throughput ({} months, 2019-2025)",
        imp_load.len()
    ));
    b.push_series_y("Loaded Imports", "TEU", imp_load);
    b.push_series_y("Loaded Exports", "TEU", exp_load);
    b.push_series_y("Empty Exports", "TEU", exp_emp);
    b.push_marker(33.740, -118.270, 0.0, 850_000.0, 1, "Port of Los Angeles");
    Some(b.finish())
}

#[derive(Deserialize)]
struct PacificGauge {
    name: String,
    lon: f64,
    lat: f64,
    readings: Vec<Option<i32>>,
}

#[derive(Deserialize)]
struct PacificCoast {
    id: String,
    indices: Vec<usize>,
    nx: usize,
    ny: usize,
    relief: Vec<i32>,
}

#[derive(Deserialize)]
struct PacificArchive {
    gauges: Vec<PacificGauge>,
    coasts: Vec<PacificCoast>,
}

fn decode_pacific_harbor(place_idx: i32) -> Option<WdSnapshot> {
    let raw = read_fixture_zlib("pacific_harbor/pacific.json.z")?;
    let arch: PacificArchive = serde_json::from_slice(&raw).ok()?;
    let idx = (place_idx.max(0) as usize) % arch.coasts.len().max(1);
    let coast = arch.coasts.get(idx)?;
    let mut b = SnapshotBuilder::new(
        "pacific_harbor",
        format!("NOAA NCEI July 2025 Tsunami // {}", coast.id),
        "ARCHIVE",
    );
    b.push_line(format!(
        "Kamchatka Tsunami Harbor Replay — {} ({}x{} ETOPO grid, {} gauges)",
        coast.id,
        coast.nx,
        coast.ny,
        coast.indices.len()
    ));
    let gvals: Vec<f32> = coast.relief.iter().map(|&z| z as f32).collect();
    b.set_grid(coast.ny, coast.nx, gvals);
    for &gi in &coast.indices {
        if let Some(g) = arch.gauges.get(gi) {
            let mut xs = Vec::new();
            let mut ys = Vec::new();
            for (m, opt) in g.readings.iter().enumerate() {
                if let Some(v) = *opt {
                    xs.push(m as f64 / 60.0);
                    ys.push(f64::from(v) * 0.0001);
                }
            }
            let peak = ys.iter().copied().fold(0.0f64, |a, x| a.max(x.abs()));
            b.push_marker(g.lat, g.lon, 0.0, peak, 1, &g.name);
            b.push_series(&g.name, "m residual", xs, ys);
        }
    }
    Some(b.finish())
}

fn decode_erie_replay(place_idx: i32) -> Option<WdSnapshot> {
    const LAKES: &[(&str, &str)] = &[
        ("erie/observations.csv", "Lake Erie"),
        ("erie/superior/observations.csv", "Lake Superior"),
        ("erie/michigan/observations.csv", "Lake Michigan"),
        ("erie/huron/observations.csv", "Lake Huron"),
        ("erie/ontario/observations.csv", "Lake Ontario"),
    ];
    let (rel, lake_name) = LAKES[(place_idx.max(0) as usize) % LAKES.len()];
    let csv = read_fixture_string(rel)?;
    let mut lines = csv.lines();
    let header: Vec<&str> = lines.next()?.split(',').collect();
    let mut b = SnapshotBuilder::new(
        "erie_replay",
        format!("NOAA CO-OPS Dec 2022 Storm Seiche // {lake_name}"),
        "ARCHIVE",
    );
    let (mut g1, mut g2) = (Vec::new(), Vec::new());
    for line in lines {
        let f: Vec<&str> = line.split(',').collect();
        if f.len() >= 14 {
            if let Ok(v) = f[1].parse::<f64>() {
                g1.push(v);
            }
            if let Ok(v) = f[13].parse::<f64>() {
                g2.push(v);
            }
        }
    }
    b.push_line(format!(
        "{lake_name} Dec 22-25, 2022 Winter Storm Seiche ({} 6-min steps)",
        g1.len()
    ));
    b.push_series_y(
        header.get(1).copied().unwrap_or("West Gauge"),
        "m IGLD85",
        g1,
    );
    b.push_series_y(
        header.get(13).copied().unwrap_or("East Gauge"),
        "m IGLD85",
        g2,
    );
    Some(b.finish())
}

fn decode_tortugas_cutaway() -> Option<WdSnapshot> {
    let g = grid_fixture_get("tortugas_cutaway", 0)?;
    let mut b = SnapshotBuilder::new(
        "tortugas_cutaway",
        "NOAA NGS Topobathymetric Lidar // Garden Key, Dry Tortugas",
        "ARCHIVE",
    );
    b.push_line(format!(
        "Fort Jefferson / Garden Key Lidar Cutaway: {}x{} m bins ({:.2}..{:.2} m NAVD88)",
        g.rows, g.cols, g.min_val, g.max_val
    ));
    let mid = (g.rows as usize / 2) * (g.cols as usize);
    let transect: Vec<f64> = g.values[mid..mid + g.cols as usize]
        .iter()
        .map(|&v| f64::from(v))
        .collect();
    b.attach_cached_grid(g);
    b.push_series_y("Reef-to-Fort Elevation Section", "m NAVD88", transect);
    b.push_marker(
        24.6285,
        -82.8732,
        0.0,
        f64::from(g.max_val),
        1,
        "Garden Key",
    );
    Some(b.finish())
}

fn decode_superior_ice(place_idx: i32) -> Option<WdSnapshot> {
    let csv = read_fixture_string("superior_ice/published.csv")?;
    const LAKES: &[&str] = &[
        "superior", "michigan", "huron", "erie", "ontario", "st_clair",
    ];
    let lake = LAKES[(place_idx.max(0) as usize) % LAKES.len()];
    let mut b = SnapshotBuilder::new(
        "superior_ice",
        format!("NOAA GLERL Great Lakes Ice // {}", lake.to_uppercase()),
        "ARCHIVE",
    );
    let (mut y2014, mut y2024) = (Vec::new(), Vec::new());
    for line in csv.lines().skip(1) {
        let f: Vec<&str> = line.split(',').collect();
        if f.len() >= 4 && f[0] == lake {
            if let Ok(v) = f[2].parse::<f64>() {
                y2014.push(v);
            }
            if let Ok(v) = f[3].parse::<f64>() {
                y2024.push(v);
            }
        }
    }
    b.push_line(format!(
        "Great Lakes February Ice Concentration — {} (2014 vs 2024)",
        lake.to_uppercase()
    ));
    b.push_series_y("February 2014 Ice Cover", "%", y2014);
    b.push_series_y("February 2024 Ice Cover", "%", y2024);
    Some(b.finish())
}

fn decode_enso_replay(place_idx: i32) -> Option<WdSnapshot> {
    let g = grid_fixture_get("enso_replay", place_idx)?;
    let years = ["2023-24 El Nino", "2015-16 El Nino", "1997-98 El Nino"];
    let label = years[(place_idx.max(0) as usize) % 3];
    let mut b = SnapshotBuilder::new("enso_replay", format!("NOAA ERSSTv6 // {label}"), "ARCHIVE");
    b.push_line(format!(
        "{label} Tropical Pacific SST Anomaly ({:.2} .. {:+.2} deg C)",
        g.min_val, g.max_val
    ));
    let eq_row = (g.rows as usize) / 2;
    let cols = g.cols as usize;
    let eq_profile: Vec<f64> = (0..cols)
        .map(|c| f64::from(g.values[eq_row * cols + c]))
        .collect();
    b.attach_cached_grid(g);
    b.push_series_y(
        "Equatorial Pacific SST Anomaly (126E-68W)",
        "deg C",
        eq_profile,
    );
    Some(b.finish())
}

fn decode_carbon_helix(place_idx: i32) -> Option<WdSnapshot> {
    let bytes = read_fixture_bytes("carbon_helix/months.bin")?;
    let months_per_station = 600usize; // 1976..=2025
    let station_count = bytes.len() / (months_per_station * 2);
    if station_count == 0 {
        return None;
    }
    let idx = (place_idx.max(0) as usize) % station_count;
    const REF_NAMES: &[&str] = &[
        "Utqiagvik (BRW)",
        "Mauna Loa (MLO)",
        "American Samoa (SMO)",
        "South Pole (SPO)",
    ];
    let label = REF_NAMES
        .get(idx)
        .copied()
        .unwrap_or("NOAA GML Flask Station");
    let mut b = SnapshotBuilder::new(
        "carbon_helix",
        format!("NOAA GML CCGG Surface Flask CO2 // {label}"),
        "ARCHIVE",
    );
    let mut xs = Vec::new();
    let mut ys = Vec::new();
    let base = idx * months_per_station * 2;
    for m in 0..months_per_station {
        let code = u16::from_le_bytes([bytes[base + m * 2], bytes[base + m * 2 + 1]]);
        if code > 0 {
            let yr = 1976.0 + (m as f64 + 0.5) / 12.0;
            xs.push(yr);
            ys.push(f64::from(code) * 0.01);
        }
    }
    b.push_line(format!(
        "{label} — {} monthly dry-air CO2 flask means (1976-2025)",
        ys.len()
    ));
    b.push_series("Dry-Air CO2 Mole Fraction", "ppm", xs, ys);
    Some(b.finish())
}

fn decode_ice_core() -> Option<WdSnapshot> {
    let csv = read_fixture_string("ice_core/samples.csv")?;
    let mut b = SnapshotBuilder::new(
        "ice_core",
        "NOAA Paleoclimatology // EPICA Dome C 800-kyr Ice Core",
        "ARCHIVE",
    );
    let (mut age_ka, mut temp_c, mut deut) = (Vec::new(), Vec::new(), Vec::new());
    for line in csv.lines().skip(1).step_by(4) {
        let f: Vec<&str> = line.split(',').collect();
        if f.len() >= 6
            && let (Ok(age_yr), Ok(dd), Ok(dt)) = (
                f[2].parse::<f64>(),
                f[4].parse::<f64>(),
                f[5].parse::<f64>(),
            )
        {
            age_ka.push(-age_yr * 1e-3);
            deut.push(dd);
            temp_c.push(dt);
        }
    }
    b.push_line(format!(
        "EPICA Dome C (Jouzel et al.): {} paleoclimate horizons across 800 kyr",
        temp_c.len()
    ));
    b.push_series("Temperature Anomaly (dT)", "deg C", age_ka.clone(), temp_c);
    b.push_series("Deuterium (delta-D)", "permille", age_ka, deut);
    b.push_marker(-75.10, 123.35, 3.233, -54.5, 1, "EPICA Dome C");
    Some(b.finish())
}

fn decode_polar_soundings() -> Option<WdSnapshot> {
    let areas = read_fixture_string("polar_soundings/areas.csv")?;
    let regional = read_fixture_string("polar_soundings/regional.csv")?;
    let mut b = SnapshotBuilder::new(
        "polar_soundings",
        "NOAA GML South Pole & Polar Ozonesondes",
        "ARCHIVE",
    );
    let mut area_vals = Vec::new();
    for line in areas.lines().skip(1) {
        if let Some((_, v)) = line.split_once(',')
            && let Ok(a) = v.parse::<f64>()
        {
            area_vals.push(a);
        }
    }
    let mut du_strat = Vec::new();
    for line in regional.lines().skip(1) {
        let f: Vec<&str> = line.split(',').collect();
        if f.len() >= 6
            && let Ok(v) = f[4].parse::<f64>()
        {
            du_strat.push(v);
        }
    }
    b.push_line("NOAA GML Antarctic & Arctic Ozonesonde Partial Columns (12-20 km DU)");
    b.push_series_y("Ozone Hole Area", "M km2", area_vals);
    b.push_series_y("12-20 km Stratospheric Column", "DU", du_strat);
    b.push_marker(-89.99, -24.80, 2.835, 110.0, 1, "South Pole SPO");
    Some(b.finish())
}

fn decode_gravis(place_idx: i32) -> Option<WdSnapshot> {
    let index_txt = read_fixture_string("gravis/basins.in")?;
    let blob = read_fixture_bytes("gravis/basins.z")?;
    let mut entries: Vec<(String, f64, f64, usize, usize)> = Vec::new();
    for line in index_txt.lines() {
        let t = line.trim();
        if !t.starts_with("(\"") {
            continue;
        }
        // Parse ("slug", "Label", ..., lat, lon, start..end),
        let parts: Vec<&str> = t.trim_matches(&['(', ')', ','][..]).split(", ").collect();
        if parts.len() >= 9 {
            let label = parts[1].trim_matches('"').to_string();
            let lat = parts[6].parse::<f64>().unwrap_or(0.0);
            let lon = parts[7].parse::<f64>().unwrap_or(0.0);
            if let Some((s, e)) = parts[8].split_once("..")
                && let (Ok(sv), Ok(ev)) = (s.parse::<usize>(), e.parse::<usize>())
            {
                entries.push((label, lat, lon, sv, ev));
            }
        }
    }
    let idx = (place_idx.max(0) as usize) % entries.len().max(1);
    let (label, lat, lon, sv, ev) = entries.get(idx)?.clone();
    let body = String::from_utf8(try_inflate_zlib(blob.get(sv..ev)?).ok()?).ok()?;
    let mut gfz = Vec::new();
    let mut costg = Vec::new();
    for line in body.lines() {
        if line.is_empty() {
            break;
        }
        let f: Vec<&str> = line.split(',').collect();
        if f.len() >= 4 {
            if let Ok(v) = f[0].parse::<f64>() {
                gfz.push(v);
            }
            if let Ok(v) = f[2].parse::<f64>() {
                costg.push(v);
            }
        }
    }
    let mut b = SnapshotBuilder::new(
        "gravis",
        format!("GFZ GravIS GRACE/GRACE-FO // {label}"),
        "ARCHIVE",
    );
    b.push_line(format!(
        "{label} — Terrestrial Water Storage Anomaly (2002-2026)"
    ));
    b.push_series_y("GFZOP TWS Anomaly", "cm w.e.", gfz);
    b.push_series_y("COST-G Ensemble TWS", "cm w.e.", costg);
    for (i, (nm, la, lo, _, _)) in entries.iter().enumerate() {
        b.push_marker(*la, *lo, 0.0, 0.0, u32::from(i == idx), nm);
    }
    let _ = (lat, lon);
    Some(b.finish())
}

fn decode_soil_pulse(place_idx: i32) -> Option<WdSnapshot> {
    let bytes = read_fixture_bytes("soil_pulse/observations.bin")?;
    // 96 hours x 11 i16 fields = 1056 i16 = 2112 bytes per station
    let rec_bytes = 1056 * 2;
    let count = bytes.len() / rec_bytes;
    if count == 0 {
        return None;
    }
    let idx = (place_idx.max(0) as usize) % count;
    let slice = &bytes[idx * rec_bytes..(idx + 1) * rec_bytes];
    let mut rain = Vec::with_capacity(96);
    let mut sm5 = Vec::with_capacity(96);
    let mut sm20 = Vec::with_capacity(96);
    for h in 0..96 {
        let base = h * 11 * 2;
        let r = i16::from_le_bytes([slice[base], slice[base + 1]]);
        let m5 = i16::from_le_bytes([slice[base + 2], slice[base + 3]]);
        let m20 = i16::from_le_bytes([slice[base + 6], slice[base + 7]]);
        rain.push(f64::from(r) * 0.1);
        if m5 != i16::MIN {
            sm5.push(f64::from(m5) * 0.1);
        }
        if m20 != i16::MIN {
            sm20.push(f64::from(m20) * 0.1);
        }
    }
    let mut b = SnapshotBuilder::new(
        "soil_pulse",
        format!("NOAA NCEI USCRN Hourly02 // Station #{idx}"),
        "ARCHIVE",
    );
    b.push_line("NOAA USCRN 96-Hour Storm Precipitation & Multi-Depth Volumetric Soil Moisture");
    b.push_series_y("Hourly Precipitation", "mm", rain);
    b.push_series_y("Soil Moisture (5 cm)", "vol %", sm5);
    b.push_series_y("Soil Moisture (20 cm)", "vol %", sm20);
    Some(b.finish())
}

fn decode_merced() -> Option<WdSnapshot> {
    let g = grid_fixture_get("merced", 0)?;
    let csv = read_fixture_string("merced/merced-daily-2022-2023.csv")?;
    let mut b = SnapshotBuilder::new(
        "merced",
        "USGS 3DEP & Streamgages // Merced River Yosemite",
        "ARCHIVE",
    );
    b.attach_cached_grid(g);
    let mut cfs = Vec::new();
    for line in csv.lines().skip(1) {
        let f: Vec<&str> = line.split(',').collect();
        if f.len() >= 3
            && f[0] == "11264500"
            && let Ok(v) = f[2].parse::<f64>()
        {
            cfs.push(v);
        }
    }
    b.push_line(format!(
        "Merced River at Happy Isles (USGS 11264500): {} spring snowmelt days",
        cfs.len()
    ));
    b.push_series_y("Daily Mean Discharge", "cfs", cfs);
    b.push_marker(
        37.7317,
        -119.5586,
        1.224,
        f64::from(g.max_val),
        1,
        "Happy Isles",
    );
    Some(b.finish())
}

fn decode_hunga_lightning() -> Option<WdSnapshot> {
    let csv = read_fixture_string("hunga_lightning/counts.csv")?;
    let mut b = SnapshotBuilder::new(
        "hunga_lightning",
        "Zenodo / GOES-17 GLM & GLD360 // Jan 2022 Hunga Tonga Eruption",
        "ARCHIVE",
    );
    let (mut radio, mut optical) = (Vec::new(), Vec::new());
    for line in csv.lines() {
        let f: Vec<&str> = line.split(',').collect();
        if f.len() >= 5 {
            if let Ok(v) = f[1].parse::<f64>() {
                radio.push(v);
            }
            if let Ok(v) = f[2].parse::<f64>() {
                optical.push(v);
            }
        }
    }
    b.push_line(format!(
        "Hunga Tonga-Hunga Ha'apai Umbrella Plume Lightning ({} windows)",
        radio.len()
    ));
    b.push_series_y("Radio Lightning Flashes", "flashes", radio);
    b.push_series_y("GOES-17 GLM Optical Groups", "flashes", optical);
    b.push_marker(-20.536, -175.382, 0.0, 25_000.0, 1, "Hunga Caldera");
    Some(b.finish())
}

fn decode_migration_radar(place_idx: i32) -> Option<WdSnapshot> {
    let raw = read_fixture_zlib("migration_radar/observations.z")?;
    // Each radar-night block: 48 times x (1 u16 second + 10 altitude bins x 3 u16) = 48 * 31 * 2 = 2976 bytes
    let block = 48 * 31 * 2;
    let count = raw.len() / block;
    if count == 0 {
        return None;
    }
    let idx = (place_idx.max(0) as usize) % count;
    let slice = &raw[idx * block..(idx + 1) * block];
    let mut grid = vec![0.0f32; 10 * 48];
    let mut col_mean = Vec::with_capacity(48);
    for t in 0..48 {
        let base = t * 62;
        let mut sum = 0.0f64;
        let mut valid = 0usize;
        for h in 0..10 {
            let off = base + 2 + h * 6;
            let dens = u16::from_le_bytes([slice[off], slice[off + 1]]);
            let val = if dens == 65535 {
                0.0
            } else {
                f32::from(dens) * 0.1
            };
            grid[(9 - h) * 48 + t] = val;
            if dens != 65535 {
                sum += f64::from(val);
                valid += 1;
            }
        }
        col_mean.push(if valid > 0 { sum / valid as f64 } else { 0.0 });
    }
    let mut b = SnapshotBuilder::new(
        "migration_radar",
        format!("Aloft ENRAM European Weather Radar // Profile #{idx}"),
        "ARCHIVE",
    );
    b.push_line("Nocturnal Avian Migration Vertical Profile (800-2800 m ASL, 18:00-06:00 UTC)");
    b.set_grid(10, 48, grid);
    b.push_series_y("Mean Column Bird Density", "birds/km3", col_mean);
    Some(b.finish())
}

fn decode_collision() -> Option<WdSnapshot> {
    let csv = read_fixture_string("collision/bins.csv")?;
    let mut b = SnapshotBuilder::new(
        "collision",
        "CERN Open Data // CMS Run2010B Dimuon Invariant Mass Spectrum",
        "ARCHIVE",
    );
    let (mut mass, mut counts) = (Vec::new(), Vec::new());
    for line in csv.lines().skip(1) {
        let f: Vec<&str> = line.split(',').collect();
        if f.len() >= 2
            && let (Ok(x), Ok(y)) = (f[0].parse::<f64>(), f[f.len() - 1].parse::<f64>())
        {
            mass.push(x);
            counts.push(y);
        }
    }
    b.push_line(format!(
        "CERN LHC CMS Dimuon Spectrum: {} invariant-mass bins (J/psi, Upsilon, Z0 resonances)",
        mass.len()
    ));
    b.push_series("Dimuon Event Count", "events", mass, counts);
    b.push_marker(46.3099, 6.0768, 0.4, 91.1876, 1, "CERN CMS Point 5");
    Some(b.finish())
}

fn decode_swot_water(place_idx: i32) -> Option<WdSnapshot> {
    let lakes = read_fixture_string("lake_heights/lakes.csv")?;
    let catalog_in = read_fixture_string("lake_heights/catalog.in")?;
    let blob = read_fixture_bytes("lake_heights/passes.z")?;
    let offsets_line = catalog_in.lines().find(|l| l.contains("OFFSETS"))?;
    let start_br = offsets_line.find('&')?.checked_add(2)?;
    let end_br = offsets_line.rfind(']')?;
    let offsets: Vec<usize> = offsets_line[start_br..end_br]
        .split(',')
        .filter_map(|s| s.trim().parse().ok())
        .collect();
    let lake_rows: Vec<Vec<&str>> = lakes
        .lines()
        .skip(1)
        .map(|l| l.split(',').collect())
        .filter(|v: &Vec<&str>| v.len() >= 3)
        .collect();
    let idx = (place_idx.max(0) as usize) % lake_rows.len().max(1);
    let s = *offsets.get(idx)?;
    let e = *offsets.get(idx + 1)?;
    let text = String::from_utf8(try_inflate_zlib(blob.get(s..e)?).ok()?).ok()?;
    let mut in_data = false;
    let (mut wse, mut area) = (Vec::new(), Vec::new());
    for line in text.lines() {
        if line.is_empty() {
            in_data = true;
            continue;
        }
        if in_data {
            let f: Vec<&str> = line.split(',').collect();
            if f.len() >= 5 {
                if let Ok(v) = f[2].parse::<f64>() {
                    wse.push(v);
                }
                if let Ok(v) = f[4].parse::<f64>() {
                    area.push(v);
                }
            }
        }
    }
    let name = lake_rows[idx][1];
    let region = lake_rows[idx][2];
    let mut b = SnapshotBuilder::new(
        "swot_water",
        format!("NASA/CNES SWOT LakeSP // {name}"),
        "ARCHIVE",
    );
    b.push_line(format!(
        "{name} ({region}) — {} SWOT KaRIn altimetry passes",
        wse.len()
    ));
    b.push_series_y("Water Surface Elevation", "m EGM2008", wse);
    b.push_series_y("Detected Water Area", "km2", area);
    Some(b.finish())
}

fn decode_coral_thermal_memory() -> Option<WdSnapshot> {
    let csv = read_fixture_string("rd6_rebuilt/coral_thermal_memory.csv")?;
    let mut b = SnapshotBuilder::new(
        "coral_thermal_memory",
        "NOAA Coral Reef Watch v3.1 // Puerto Rico Virtual Station",
        "ARCHIVE",
    );
    let (mut sst, mut dhw) = (Vec::new(), Vec::new());
    for line in csv.lines().skip(1) {
        let f: Vec<&str> = line.split(',').collect();
        if f.len() >= 5 {
            if let Ok(v) = f[3].parse::<f64>() {
                sst.push(v);
            }
            if let Ok(v) = f[4].parse::<f64>() {
                dhw.push(v);
            }
        }
    }
    b.push_line(format!(
        "NOAA Coral Reef Watch Daily Thermal Stress ({} days, SST & DHW)",
        sst.len()
    ));
    b.push_series_y("90th-Percentile Coral SST", "deg C", sst);
    b.push_series_y("Degree Heating Weeks (DHW)", "degC-wk", dhw);
    b.push_marker(18.20, -66.625, 0.0, 14.2, 1, "Puerto Rico Reefs");
    Some(b.finish())
}

fn decode_rail_replay(place_idx: i32) -> Option<WdSnapshot> {
    let stations = read_fixture_string("rail_replay/stations.csv")?;
    let fixes = read_fixture_string("rail_replay/fixes.csv")?;
    let mut services: Vec<String> = Vec::new();
    for line in stations.lines().skip(1) {
        if let Some((svc, _)) = line.split_once(',')
            && !services.iter().any(|s| s == svc)
        {
            services.push(svc.to_string());
        }
    }
    let chosen = services.get((place_idx.max(0) as usize) % services.len().max(1))?;
    let mut b = SnapshotBuilder::new(
        "rail_replay",
        format!("Fintraffic Digitraffic // Train IC {chosen}"),
        "ARCHIVE",
    );
    let (mut elapsed_m, mut speed) = (Vec::new(), Vec::new());
    for line in fixes.lines().skip(1) {
        let f: Vec<&str> = line.split(',').collect();
        if f.len() >= 6
            && f[0] == chosen
            && let (Ok(t), Ok(spd)) = (f[2].parse::<f64>(), f[5].parse::<f64>())
        {
            elapsed_m.push(t / 60.0);
            speed.push(spd);
            if elapsed_m.len() >= 240 {
                break;
            }
        }
    }
    for line in stations.lines().skip(1) {
        let f: Vec<&str> = line.split(',').collect();
        if f.len() >= 7
            && f[0] == chosen
            && let (Ok(lon), Ok(lat)) = (f[5].parse::<f64>(), f[6].parse::<f64>())
        {
            b.push_marker(lat, lon, 0.0, 0.0, 1, f[4]);
        }
    }
    b.push_line(format!(
        "Fintraffic Passenger Service {chosen}: {} GPS velocity fixes",
        speed.len()
    ));
    b.push_series("GPS Train Velocity", "km/h", elapsed_m, speed);
    Some(b.finish())
}

fn decode_border_replay() -> Option<WdSnapshot> {
    let csv = read_fixture_string("border_replay/monthly.csv")?;
    let mut b = SnapshotBuilder::new(
        "border_replay",
        "US BTS / CBP Inbound Border Crossings",
        "ARCHIVE",
    );
    let mut months_2019 = vec![0.0f64; 12];
    let mut months_2025 = vec![0.0f64; 12];
    for line in csv.lines().skip(1) {
        let f: Vec<&str> = line.split(',').collect();
        if f.len() >= 18 && f[4] == "Trucks" {
            let dst = if f[5] == "2019" {
                Some(&mut months_2019)
            } else if f[5] == "2025" {
                Some(&mut months_2025)
            } else {
                None
            };
            if let Some(arr) = dst {
                for m in 0..12 {
                    arr[m] += f[6 + m].parse::<f64>().unwrap_or(0.0);
                }
            }
        }
    }
    let xs: Vec<f64> = (1..=12).map(f64::from).collect();
    b.push_line("BTS Inbound Commercial Truck Crossings across All 115 US Land Ports");
    b.push_series("2019 Monthly Trucks", "trucks", xs.clone(), months_2019);
    b.push_series("2025 Monthly Trucks", "trucks", xs, months_2025);
    Some(b.finish())
}

fn decode_battery_clock(place_idx: i32) -> Option<WdSnapshot> {
    let csv = read_fixture_string("battery_clock/reported.csv")?;
    let mut bas: Vec<String> = Vec::new();
    for line in csv.lines().skip(1) {
        if let Some((ba, _)) = line.split_once(',')
            && !bas.iter().any(|s| s == ba)
        {
            bas.push(ba.to_string());
        }
    }
    let chosen = bas.get((place_idx.max(0) as usize) % bas.len().max(1))?;
    let mut b = SnapshotBuilder::new(
        "battery_clock",
        format!("EIA-930 Regional Battery Clock // {chosen}"),
        "ARCHIVE",
    );
    let (mut bat, mut sol, mut dem) = (Vec::new(), Vec::new(), Vec::new());
    for line in csv.lines().skip(1) {
        let f: Vec<&str> = line.split(',').collect();
        if f.len() >= 8 && f[0] == chosen {
            if let Ok(v) = f[5].parse::<f64>() {
                bat.push(v);
            }
            if let Ok(v) = f[6].parse::<f64>() {
                sol.push(v);
            }
            if let Ok(v) = f[7].parse::<f64>() {
                dem.push(v);
            }
        }
    }
    b.push_line(format!(
        "EIA-930 {chosen}: {} hourly storage/solar/demand intervals",
        bat.len()
    ));
    b.push_series_y("Battery Net Output", "MW", bat);
    b.push_series_y("Solar Generation", "MW", sol);
    b.push_series_y("System Demand", "MW", dem);
    Some(b.finish())
}

fn decode_ethanol_flow_stock() -> Option<WdSnapshot> {
    let csv = read_fixture_string("rd6_rebuilt/ethanol_flow_stock.csv")?;
    let mut b = SnapshotBuilder::new(
        "ethanol_flow_stock",
        "US EIA Weekly Fuel Ethanol Production & Ending Stocks",
        "ARCHIVE",
    );
    let (mut prod, mut stocks) = (Vec::new(), Vec::new());
    for line in csv.lines().skip(1) {
        let f: Vec<&str> = line.split(',').collect();
        if f.len() >= 3 {
            if let Ok(v) = f[1].parse::<f64>() {
                prod.push(v);
            }
            if let Ok(v) = f[2].parse::<f64>() {
                stocks.push(v);
            }
        }
    }
    b.push_line(format!(
        "EIA US Fuel Ethanol Supply Balance ({} weeks, 2024-2025)",
        prod.len()
    ));
    b.push_series_y("Weekly Production", "kbbl/d", prod);
    b.push_series_y("Ending Stocks", "kbbl", stocks);
    Some(b.finish())
}

fn decode_real_gdp_expenditure() -> Option<WdSnapshot> {
    let csv = read_fixture_string("rd6_rebuilt/real_gdp_expenditure.csv")?;
    let mut b = SnapshotBuilder::new(
        "real_gdp_expenditure",
        "US BEA Real GDP Growth & Expenditure Contributions",
        "ARCHIVE",
    );
    let (mut gdp, mut cons, mut inv) = (Vec::new(), Vec::new(), Vec::new());
    for line in csv.lines().skip(1) {
        let f: Vec<&str> = line.split(',').collect();
        if f.len() >= 6 {
            if let Ok(v) = f[1].parse::<f64>() {
                gdp.push(v);
            }
            if let Ok(v) = f[2].parse::<f64>() {
                cons.push(v);
            }
            if let Ok(v) = f[5].parse::<f64>() {
                inv.push(v);
            }
        }
    }
    b.push_line(format!(
        "BEA US Real GDP SAAR & Demand Contributions ({} quarters)",
        gdp.len()
    ));
    b.push_series_y("Real GDP Growth (SAAR)", "%", gdp);
    b.push_series_y("Consumption Contribution", "pp", cons);
    b.push_series_y("Investment Contribution", "pp", inv);
    Some(b.finish())
}

#[derive(Deserialize)]
struct EclipseSample {
    center: Option<[i32; 2]>,
    width_dkm: Option<i32>,
    duration_dsec: Option<i32>,
}

#[derive(Deserialize)]
struct EclipseEvent {
    samples: Vec<EclipseSample>,
}

fn decode_eclipse_shadow(place_idx: i32) -> Option<WdSnapshot> {
    let text = read_fixture_string("eclipse/paths.json")?;
    let map: std::collections::BTreeMap<String, EclipseEvent> = serde_json::from_str(&text).ok()?;
    const KEYS: &[(&str, &str)] = &[
        ("2024Apr08T", "2024-04-08 Total Solar Eclipse"),
        ("2027Aug02T", "2027-08-02 Total Solar Eclipse"),
        ("2027Feb06A", "2027-02-06 Annular Solar Eclipse"),
    ];
    let (key, title) = KEYS[(place_idx.max(0) as usize) % KEYS.len()];
    let ev = map.get(key)?;
    let mut b = SnapshotBuilder::new(
        "eclipse_shadow",
        format!("NASA/GSFC Fred Espenak // {title}"),
        "ARCHIVE",
    );
    let (mut dur_s, mut wid_km) = (Vec::new(), Vec::new());
    for s in &ev.samples {
        if let Some([lat_m, lon_m]) = s.center {
            let dur = s.duration_dsec.unwrap_or(0) as f64 * 0.1;
            let wid = s.width_dkm.unwrap_or(0) as f64 * 0.1;
            dur_s.push(dur);
            wid_km.push(wid);
            b.push_marker(
                f64::from(lat_m) * 0.001,
                f64::from(lon_m) * 0.001,
                0.0,
                dur,
                1,
                key,
            );
        }
    }
    b.push_line(format!(
        "{title}: {} central umbra track coordinates",
        dur_s.len()
    ));
    b.push_series_y("Central Duration", "sec", dur_s);
    b.push_series_y("Path Width", "km", wid_km);
    Some(b.finish())
}

fn decode_subsurface_lab() -> Option<WdSnapshot> {
    let g = grid_fixture_get("subsurface_lab", 0)?;
    let csv = read_fixture_string("apollo_hfe/daily-probe-1-1973.csv")?;
    let mut b = SnapshotBuilder::new(
        "subsurface_lab",
        "Perseverance RIMFAX Sol 909 GPR & Apollo 15/17 Borehole HFE",
        "ARCHIVE",
    );
    b.attach_cached_grid(g);
    let (mut a15, mut a17) = (Vec::new(), Vec::new());
    for line in csv.lines().skip(1) {
        let f: Vec<&str> = line.split(',').collect();
        if f.len() >= 14 {
            if let Ok(v) = f[5].parse::<f64>() {
                a15.push(v);
            }
            if let Ok(v) = f[13].parse::<f64>() {
                a17.push(v);
            }
        }
    }
    b.push_line("Mars 2020 RIMFAX Jezero Sol 909 Radargram + Apollo 15/17 Regolith Heat Flow");
    b.push_series_y("Apollo 15 Lower Probe 1", "K", a15);
    b.push_series_y("Apollo 17 Lower Probe 1", "K", a17);
    Some(b.finish())
}

fn decode_eht_array() -> Option<WdSnapshot> {
    let mut b = SnapshotBuilder::new(
        "eht_array",
        "Event Horizon Telescope 2017 // M87* 1.3mm (230 GHz) VLBI Array",
        "ARCHIVE",
    );
    b.push_line("EHT 2017 8-Station Global 230 GHz VLBI Aperture & 42-uas M87* Ring Visibility");
    for &(id, name, _region, lat, lon, alt_km) in EHT_STATIONS {
        b.push_marker(lat, lon, alt_km, 230.0, 1, name);
        let _ = id;
    }
    // Physical Bessel J0 ring visibility amplitude |V(u)| for a 42-uas crescent ring over 0..10 G-lambda
    let mut u_glam = Vec::with_capacity(101);
    let mut vis_amp = Vec::with_capacity(101);
    let theta_rad = 21.0e-6 * (std::f64::consts::PI / (180.0 * 3600.0)); // 21 uas radius
    for i in 0..=100 {
        let b_gl = i as f64 * 0.1; // 0.0 .. 10.0 G-lambda
        let x = std::f64::consts::TAU * theta_rad * (b_gl * 1.0e9);
        // Numerical J0(x) integral over [0, pi]
        let steps = 32;
        let j0: f64 = (0..steps)
            .map(|k| {
                let phi = std::f64::consts::PI * (k as f64 + 0.5) / steps as f64;
                (x * phi.cos()).cos()
            })
            .sum::<f64>()
            / steps as f64;
        let damped = (j0.abs() * (-0.018 * b_gl * b_gl).exp()).clamp(0.0, 1.0);
        u_glam.push(b_gl);
        vis_amp.push(damped);
    }
    b.push_series("M87* 230 GHz Visibility |V(B)|", "norm", u_glam, vis_amp);
    Some(b.finish())
}

fn decode_transit_lab(place_idx: i32) -> Option<WdSnapshot> {
    let bytes = read_fixture_bytes("transit/kepler-q2.bin")?;
    if bytes.len() < 14 || &bytes[0..4] != b"KTR1" {
        return None;
    }
    let t0_len = u32::from_le_bytes([bytes[4], bytes[5], bytes[6], bytes[7]]) as usize;
    let idx = (place_idx.max(0) as usize) % 2;
    let (slice, star_name) = if idx == 0 {
        (bytes.get(8..8 + t0_len)?, "TrES-2 b (KIC 11446443)")
    } else {
        (bytes.get(8 + t0_len..)?, "Kepler-10 b (KIC 11904151)")
    };

    // Fold into 24 20-minute bins across [-240, +240] minutes
    let mut bins: Vec<Vec<f64>> = vec![Vec::new(); 24];
    let mut pos = 0usize;
    let mut passages = 0usize;
    while pos + 6 <= slice.len() {
        let cnt = u16::from_le_bytes([slice[pos + 4], slice[pos + 5]]) as usize;
        pos += 6;
        if pos + cnt * 6 > slice.len() {
            break;
        }
        for i in 0..cnt {
            let off = pos + i * 6;
            let dt_cmin = i16::from_le_bytes([slice[off], slice[off + 1]]);
            let ppm = i32::from_le_bytes([
                slice[off + 2],
                slice[off + 3],
                slice[off + 4],
                slice[off + 5],
            ]);
            let mins = f64::from(dt_cmin) * 0.01;
            let bin = (((mins + 240.0) / 20.0).floor() as isize).clamp(0, 23) as usize;
            bins[bin].push(f64::from(ppm));
        }
        pos += cnt * 6;
        passages += 1;
    }

    let mut xs = Vec::new();
    let mut ys = Vec::new();
    for (bi, vals) in bins.iter_mut().enumerate() {
        if !vals.is_empty() {
            vals.sort_by(|a, b| a.total_cmp(b));
            xs.push(-230.0 + bi as f64 * 20.0);
            ys.push(vals[vals.len() / 2]);
        }
    }
    let mut b = SnapshotBuilder::new(
        "transit_lab",
        format!("NASA Kepler Q2 Photometry // {star_name}"),
        "ARCHIVE",
    );
    b.push_line(format!(
        "{star_name} — Phase-folded over {passages} Kepler Q2 transit passages"
    ));
    b.push_series("Phase-Folded Relative Flux", "ppm", xs, ys);
    Some(b.finish())
}

fn decode_mars_impact() -> Option<WdSnapshot> {
    let g = grid_fixture_get("mars_impact", 0)?;
    let seis = read_fixture_bytes("mars_impact/elyse-counts-1s.i16le")?;
    let mut b = SnapshotBuilder::new(
        "mars_impact",
        "MRO HiRISE & InSight SEIS // S1094b Mars Impact (2021-12-24)",
        "ARCHIVE",
    );
    b.attach_cached_grid(g);
    // Each second: 3 triples (count, min, max) = 9 i16 = 18 bytes
    let secs = seis.len() / 18;
    let mut env_u = Vec::with_capacity(secs / 4 + 1);
    let mut env_v = Vec::with_capacity(secs / 4 + 1);
    for s in (0..secs).step_by(4) {
        let base = s * 18;
        let u_min = i16::from_le_bytes([seis[base + 2], seis[base + 3]]);
        let u_max = i16::from_le_bytes([seis[base + 4], seis[base + 5]]);
        let v_min = i16::from_le_bytes([seis[base + 8], seis[base + 9]]);
        let v_max = i16::from_le_bytes([seis[base + 10], seis[base + 11]]);
        env_u.push(f64::from(i32::from(u_max) - i32::from(u_min)));
        env_v.push(f64::from(i32::from(v_max) - i32::from(v_min)));
    }
    b.push_line(format!(
        "S1094b 150m Mars Impact Crater DTM + InSight XB.ELYSE 20Hz SEIS Envelope ({secs} s)"
    ));
    b.push_series_y("SEIS BHU Peak-to-Peak", "counts", env_u);
    b.push_series_y("SEIS BHV Peak-to-Peak", "counts", env_v);
    b.push_marker(35.10, 189.80 - 360.0, -3.94, 150.0, 1, "S1094b Crater");
    Some(b.finish())
}

fn decode_mars_weather(place_idx: i32) -> Option<WdSnapshot> {
    let csv = read_fixture_string("meda/meda-lmst.csv")?;
    const SOLS: &[&str] = &["300", "310", "350", "390"];
    let sol = SOLS[(place_idx.max(0) as usize) % SOLS.len()];
    let mut b = SnapshotBuilder::new(
        "mars_weather",
        format!("Mars 2020 Perseverance MEDA // Jezero Sol {sol}"),
        "ARCHIVE",
    );
    let (mut p_xs, mut p_ys, mut t_xs, mut t_ys) = (Vec::new(), Vec::new(), Vec::new(), Vec::new());
    for line in csv.lines().skip(1) {
        let f: Vec<&str> = line.split(',').collect();
        if f.len() >= 5
            && f[0] == sol
            && let (Ok(bin), Ok(val)) = (f[1].parse::<f64>(), f[4].parse::<f64>())
        {
            let lmst_h = bin / 6.0;
            if f[2] == "PRESSURE" {
                p_xs.push(lmst_h);
                p_ys.push(val);
            } else if f[2] == "ATS1" || (t_ys.is_empty() && f[2].starts_with("ATS")) {
                t_xs.push(lmst_h);
                t_ys.push(val);
            }
        }
    }
    b.push_line(format!(
        "Perseverance MEDA Jezero Crater Sol {sol} Diurnal Cycle (LMST 0..24h)"
    ));
    b.push_series("Atmospheric Pressure", "Pa", p_xs, p_ys);
    b.push_series("Air Temperature (ATS1)", "K", t_xs, t_ys);
    b.push_marker(18.4447, 77.4508, -2.57, 735.0, 1, "Jezero Crater");
    Some(b.finish())
}
