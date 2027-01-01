// SPDX-License-Identifier: MIT OR Apache-2.0
//! Lazy `OnceLock`-cached decoders for WorldData `Archive` channels.
//! - Observation books indexed by `obs_tables::ALL_OBS_GROUPS`
//! - WDI country matrices (`atlas/annual.z` + `observations/{economic,indicators,prices,pulse-world,currents-world}.z`)
//! - Atlas binary packs (`monthly.z`, `climate.z`, `sections.z`, `spectra.z`)
//! - Standalone scientific fixtures (`archives_standalone.rs`)

use crate::archives_standalone::acquire_standalone_archive;
use crate::fixtures::{read_fixture_bytes, read_fixture_zlib};
use crate::maps_places::places;
use crate::obs_tables::{
    ObsGroup, WdiGroup, cru_climate, economies, find_obs_group, find_wdi_group, goship_sections,
    spitzer_spectra,
};
use crate::snapshot_model::{SnapshotBuilder, WdSnapshot};
use serde::Deserialize;
use std::collections::HashMap;
use std::sync::{Mutex, OnceLock};
use worlddata_model::codec::try_inflate_zlib;

/* =========================================================================
 * 1. Observation Books
 * ========================================================================= */

static OBS_BOOK_BYTES: OnceLock<Mutex<HashMap<&'static str, &'static [u8]>>> = OnceLock::new();
static OBS_BOOK_ARENA: OnceLock<Mutex<Vec<Box<[u8]>>>> = OnceLock::new();

fn load_obs_book_bytes(rel_path: &'static str) -> Option<&'static [u8]> {
    let map = OBS_BOOK_BYTES.get_or_init(|| Mutex::new(HashMap::new()));
    if let Ok(guard) = map.lock()
        && let Some(&bytes) = guard.get(rel_path)
    {
        return Some(bytes);
    }
    let raw = read_fixture_bytes(rel_path)?.into_boxed_slice();
    let ptr: *const [u8] = &*raw;
    let arena = OBS_BOOK_ARENA.get_or_init(|| Mutex::new(Vec::new()));
    if let Ok(mut ag) = arena.lock() {
        ag.push(raw);
    } else {
        return None;
    }
    let slice: &'static [u8] = unsafe { &*ptr };
    if let Ok(mut guard) = map.lock() {
        guard.insert(rel_path, slice);
    }
    Some(slice)
}

#[derive(Deserialize)]
struct ObsFieldJson {
    name: String,
    unit: String,
    values: Vec<Option<f64>>,
    #[serde(default)]
    flags: Vec<String>,
    #[serde(default)]
    power: Vec<Vec<u8>>,
}

#[derive(Deserialize)]
struct ObsPageJson {
    #[serde(default)]
    shape: String,
    #[serde(default)]
    axis: String,
    #[serde(default)]
    note: String,
    #[serde(default)]
    credit: String,
    x: Vec<f64>,
    #[serde(default)]
    labels: Vec<String>,
    series: Vec<ObsFieldJson>,
    #[serde(default)]
    points: Vec<(f32, f32, f32, u8)>,
}

fn decode_obs_group(
    channel_key: &str,
    group: &'static ObsGroup,
    place_idx: i32,
) -> Option<WdSnapshot> {
    if group.places.is_empty() {
        return None;
    }
    let local_idx = places().resolve_local_place(channel_key, place_idx, group.places.len());
    let place = &group.places[local_idx];
    let entry_idx = group.first + local_idx;
    let start = *group.book.offsets.get(entry_idx)?;
    let end = *group.book.offsets.get(entry_idx + 1)?;
    let book_bytes = load_obs_book_bytes(group.book.rel_path)?;
    let inflated = try_inflate_zlib(book_bytes.get(start..end)?).ok()?;
    let page: ObsPageJson = serde_json::from_slice(&inflated).ok()?;

    let title = worlddata_catalog::channel_by_key(channel_key).map_or(channel_key, |c| c.title);
    let mut b = SnapshotBuilder::new(channel_key, format!("{title} // {}", place.name), "ARCHIVE");
    if !page.shape.is_empty() {
        b.shape = page.shape.clone();
    }
    b.push_line(format!("{} — {} ({})", place.name, place.region, place.id));
    if !page.credit.is_empty() {
        b.push_line(page.credit);
    }
    if !page.note.is_empty() {
        b.push_line(page.note);
    }
    if !page.axis.is_empty() && !page.labels.is_empty() {
        let first_lbl = page.labels.first().map_or("", String::as_str);
        let last_lbl = page.labels.last().map_or("", String::as_str);
        b.push_line(format!(
            "Axis: {} ({} .. {}, {} samples)",
            page.axis,
            first_lbl,
            last_lbl,
            page.x.len()
        ));
    }

    let balances = group.book.rel_path == "observations/balances.z";
    for field in &page.series {
        let mut xs = Vec::new();
        let mut ys = Vec::new();
        let mut latest_label = None;
        let mut qualifiers = [
            ('p', "provisional", Vec::new()),
            ('e', "estimated", Vec::new()),
            ('i', "imputed", Vec::new()),
        ];
        for (i, opt_v) in field.values.iter().enumerate() {
            if let (Some(&xv), Some(yv)) = (page.x.get(i), *opt_v)
                && xv.is_finite()
                && yv.is_finite()
            {
                xs.push(xv);
                ys.push(yv);
                if balances {
                    // Labels and flags include the gaps omitted from the numeric view.
                    latest_label = page.labels.get(i);
                    if let (Some(label), Some(flags)) = (latest_label, field.flags.get(i)) {
                        for (code, _, dates) in &mut qualifiers {
                            if flags.contains(*code) {
                                dates.push(label.as_str());
                            }
                        }
                    }
                }
            }
        }
        if let Some(&last_y) = ys.last() {
            let date = latest_label.map_or_else(String::new, |label| format!("{label}, "));
            b.push_line(format!(
                "{}: {:.3} {} ({date}{} valid readings)",
                field.name,
                last_y,
                field.unit,
                ys.len()
            ));
            for (code, meaning, dates) in qualifiers {
                if !dates.is_empty() {
                    b.push_line(format!(
                        "{} — {meaning} ({code}) {}",
                        field.name,
                        dates.join(", ")
                    ));
                }
            }
        }
        b.push_series(&field.name, &field.unit, xs, ys);

        // LIGO GWTC-1 merger_waves (`Chirp`) carries 81-bin time-frequency spectrogram!
        if b.grid.is_none() && field.power.len() == 81 && !field.power[0].is_empty() {
            let cols = field.power[0].len();
            let mut gvals = Vec::with_capacity(81 * cols);
            for band in field.power.iter().rev() {
                for &p in band.iter().take(cols) {
                    gvals.push(f32::from(p));
                }
            }
            b.set_grid(81, cols, gvals);
        }
    }

    if let Some((lat, lon)) = place.coordinates {
        let primary_val = b.series.first().map_or(0.0, |s| s.latest_y);
        b.push_marker(lat, lon, 0.0, primary_val, 1, place.name);
    }
    for (idx, p) in group.places.iter().enumerate() {
        if idx == local_idx {
            continue;
        }
        if let Some((lat, lon)) = p.coordinates {
            b.push_marker(lat, lon, 0.0, 0.0, 0, p.name);
            if b.markers.len() >= 180 {
                break;
            }
        }
    }
    if b.markers.is_empty() && !page.points.is_empty() {
        // Subfault local (east_km, north_km, depth_km, segment) -> pseudo-geo preview markers
        for (idx, &(east, north, depth, seg)) in page.points.iter().step_by(2).take(160).enumerate()
        {
            let lat = (f64::from(north) * 0.01).clamp(-85.0, 85.0);
            let lon = (f64::from(east) * 0.01).clamp(-179.0, 179.0);
            b.push_marker(
                lat,
                lon,
                f64::from(depth),
                f64::from(depth),
                u32::from(seg),
                &format!("Subfault #{idx}"),
            );
        }
    }

    if let Some(&src0) = group.sources.first() {
        b.push_line(src0);
    }
    Some(b.finish())
}

/* =========================================================================
 * 2. WDI Annual Country Matrix (`annual.z` + 5 observation WDI extensions)
 * ========================================================================= */

static WDI_MATRIX: OnceLock<Vec<f64>> = OnceLock::new();

fn wdi_matrix() -> &'static [f64] {
    WDI_MATRIX.get_or_init(|| {
        const FILES: &[&str] = &[
            "atlas/annual.z",
            "observations/economic.z",
            "observations/indicators.z",
            "observations/prices.z",
            "observations/pulse-world.z",
            "observations/currents-world.z",
        ];
        let mut out = Vec::with_capacity(1_867_824);
        for &rel in FILES {
            if let Some(raw) = read_fixture_zlib(rel) {
                for &c in raw.as_chunks::<8>().0 {
                    out.push(f64::from_le_bytes(c));
                }
            }
        }
        out
    })
}

fn decode_wdi_group(
    channel_key: &str,
    group: &'static WdiGroup,
    place_idx: i32,
) -> Option<WdSnapshot> {
    if group.sites.is_empty() || group.metrics.is_empty() {
        return None;
    }
    let matrix = wdi_matrix();
    let econs = economies();
    let wld_row = econs.len(); // 217
    let years_len = 36usize; // 1990..=2025

    let local_idx = places().resolve_local_place(channel_key, place_idx, group.sites.len());
    let econ_idx = group.sites[local_idx];
    let econ = econs.get(econ_idx)?;

    let title = worlddata_catalog::channel_by_key(channel_key).map_or(channel_key, |c| c.title);
    let mut b = SnapshotBuilder::new(
        channel_key,
        format!("{title} // {} ({})", econ.name, econ.code),
        "ARCHIVE",
    );
    b.push_line(format!(
        "{} ({}) — {} [{}]",
        econ.name, econ.code, econ.region, group.provider
    ));

    for metric in group.metrics {
        let row_start = metric.offset + econ_idx * years_len;
        let Some(slice) = matrix.get(row_start..row_start + years_len) else {
            continue;
        };
        let mut xs = Vec::new();
        let mut ys = Vec::new();
        let mut latest_pair = None;
        for (yi, &val) in slice.iter().enumerate() {
            if val.is_finite() {
                let yr = 1990 + yi;
                xs.push(yr as f64);
                ys.push(val);
                latest_pair = Some((yr, val));
            }
        }
        if let Some((yr, val)) = latest_pair {
            b.push_line(format!(
                "{}: {:.3} {} ({})",
                metric.label, val, metric.unit, yr
            ));
        }
        b.push_series(metric.label, metric.unit, xs, ys);
    }

    // Add World (WLD) comparison curve for primary metric
    let m0 = &group.metrics[0];
    let wld_start = m0.offset + wld_row * years_len;
    if let Some(wslice) = matrix.get(wld_start..wld_start + years_len) {
        let mut wxs = Vec::new();
        let mut wys = Vec::new();
        for (yi, &val) in wslice.iter().enumerate() {
            if val.is_finite() {
                wxs.push((1990 + yi) as f64);
                wys.push(val);
            }
        }
        if !wys.is_empty() {
            b.push_series(&format!("World ({})", m0.short), m0.unit, wxs, wys);
        }
    }

    // Populate world choropleth/centroid markers across reporting economies
    for &site_econ_idx in group.sites {
        let Some(ec) = econs.get(site_econ_idx) else {
            continue;
        };
        let start = m0.offset + site_econ_idx * years_len;
        if let Some(eslice) = matrix.get(start..start + years_len)
            && let Some(&latest) = eslice.iter().rev().find(|v| v.is_finite())
        {
            let cat = u32::from(site_econ_idx == econ_idx);
            b.push_marker(ec.lat, ec.lon, 0.0, latest, cat, ec.name);
        }
    }

    if let Some(&src0) = group.sources.first() {
        b.push_line(src0);
    }
    Some(b.finish())
}

/* =========================================================================
 * 3. Atlas Binary Packs (`monthly.z`, `climate.z`, `sections.z`, `spectra.z`)
 * ========================================================================= */

#[derive(Clone, Copy)]
struct MonthlyTuple {
    site: u8,
    measure: u8,
    year: u16,
    month: u8,
    val: f32,
}

static MONTHLY_TUPLES: OnceLock<Vec<MonthlyTuple>> = OnceLock::new();

fn monthly_tuples() -> &'static [MonthlyTuple] {
    MONTHLY_TUPLES.get_or_init(|| {
        let Some(raw) = read_fixture_zlib("atlas/monthly.z") else {
            return Vec::new();
        };
        raw.as_chunks::<16>()
            .0
            .iter()
            .map(|c| {
                let period = u16::from_le_bytes([c[2], c[3]]);
                MonthlyTuple {
                    site: c[0],
                    measure: c[1],
                    year: period / 13,
                    month: (period % 13) as u8,
                    val: f32::from_le_bytes([c[4], c[5], c[6], c[7]]),
                }
            })
            .collect()
    })
}

fn decode_temperature_record(place_idx: i32) -> Option<WdSnapshot> {
    const REGIONS: &[&str] = &["Global", "Northern Hemisphere", "Southern Hemisphere"];
    const MEASURES: &[(&str, &str)] = &[
        ("HadCRUT5 Blended", "deg C"),
        ("CRUTEM5 Land Air", "deg C"),
        ("HadSST4 Sea Surface", "deg C"),
    ];
    let site = (places().resolve_local_place("temperature_record", place_idx, 3) % 3) as u8;
    let tuples = monthly_tuples();
    if tuples.is_empty() {
        return None;
    }
    let mut b = SnapshotBuilder::new(
        "temperature_record",
        format!("TEMPERATURE RECORD // {}", REGIONS[site as usize]),
        "ARCHIVE",
    );
    b.push_line(format!(
        "Met Office Hadley Centre / CRU — {} (1850-2025, 1961-1990 baseline)",
        REGIONS[site as usize]
    ));
    for (m_idx, &(m_name, m_unit)) in MEASURES.iter().enumerate() {
        let mut xs = Vec::new();
        let mut ys = Vec::new();
        for t in tuples {
            if t.site == site && t.measure == m_idx as u8 && t.month == 0 {
                xs.push(f64::from(t.year));
                ys.push(f64::from(t.val));
            }
        }
        if let Some(&last) = ys.last() {
            b.push_line(format!("{m_name}: {last:+.3} {m_unit}"));
        }
        b.push_series(m_name, m_unit, xs, ys);
    }
    Some(b.finish())
}

fn decode_sunspot_cycle() -> Option<WdSnapshot> {
    let tuples = monthly_tuples();
    if tuples.is_empty() {
        return None;
    }
    let mut b = SnapshotBuilder::new(
        "sunspot_cycle",
        "NOAA SWPC // Solar Cycle Sunspot Progression",
        "ARCHIVE",
    );
    b.push_line(
        "NOAA Space Weather Prediction Center — Monthly & Smoothed Sunspot Number (1997-2026)",
    );
    for (m_idx, label) in [(0u8, "Observed Monthly SSN"), (1u8, "Smoothed SSN")] {
        let mut xs = Vec::new();
        let mut ys = Vec::new();
        for t in tuples {
            if t.site == 3 && t.measure == m_idx && t.month >= 1 {
                let dec_year = f64::from(t.year) + (f64::from(t.month) - 0.5) / 12.0;
                xs.push(dec_year);
                ys.push(f64::from(t.val));
            }
        }
        if let Some(&last) = ys.last() {
            b.push_line(format!("{label}: {last:.1}"));
        }
        b.push_series(label, "SSN", xs, ys);
    }
    Some(b.finish())
}

fn decode_sea_level_record(place_idx: i32) -> Option<WdSnapshot> {
    let stations = worlddata_sources::places::coastal::HISTORY;
    let local_idx = places().resolve_local_place("sea_level_record", place_idx, stations.len());
    let st = stations.get(local_idx)?;
    let site = 4u8 + (local_idx as u8);
    let tuples = monthly_tuples();
    if tuples.is_empty() {
        return None;
    }
    let mut b = SnapshotBuilder::new(
        "sea_level_record",
        format!("NOAA CO-OPS // {} ({})", st.name, st.id),
        "ARCHIVE",
    );
    b.push_line(format!(
        "{} ({}) — {} // Monthly tide datum means",
        st.name, st.id, st.region
    ));
    for (m_idx, label) in [
        (0u8, "Mean Sea Level (MSL)"),
        (1u8, "Mean High Water (MHW)"),
        (2u8, "Mean Low Water (MLW)"),
    ] {
        let mut xs = Vec::new();
        let mut ys = Vec::new();
        for t in tuples {
            if t.site == site && t.measure == m_idx && t.month >= 1 {
                let dec_year = f64::from(t.year) + (f64::from(t.month) - 0.5) / 12.0;
                xs.push(dec_year);
                ys.push(f64::from(t.val));
            }
        }
        if let Some(&last) = ys.last() {
            b.push_line(format!("{label}: {last:+.3} m"));
        }
        b.push_series(label, "m", xs, ys);
    }
    for (idx, p) in stations.iter().enumerate() {
        if let Some((lat, lon)) = p.coordinates {
            let val = if idx == local_idx {
                b.series.first().map_or(0.0, |s| s.latest_y)
            } else {
                0.0
            };
            b.push_marker(lat, lon, 0.0, val, u32::from(idx == local_idx), p.name);
        }
    }
    Some(b.finish())
}

static CLIMATE_RAW: OnceLock<Option<Vec<u8>>> = OnceLock::new();

fn decode_country_climate(place_idx: i32) -> Option<WdSnapshot> {
    let areas = cru_climate::areas();
    let offsets = cru_climate::offsets();
    let local_idx = places().resolve_local_place("country_climate", place_idx, areas.len());
    let area = areas.get(local_idx)?;
    let blob = CLIMATE_RAW
        .get_or_init(|| read_fixture_bytes("atlas/climate.z"))
        .as_ref()?;

    const VARS: &[(&str, &str)] = &[
        ("Mean Temperature", "deg C"),
        ("Precipitation", "mm/mo"),
        ("Wet Days", "days"),
        ("Frost Days", "days"),
        ("Min Temperature", "deg C"),
        ("Max Temperature", "deg C"),
    ];

    let mut b = SnapshotBuilder::new(
        "country_climate",
        format!("CRU-CY v4.10 // {}", area.name),
        "ARCHIVE",
    );
    b.push_line(format!(
        "{} ({}) — CRU-CY v4.10 Land Climate (1901-2025)",
        area.name, area.id
    ));

    for (v_idx, &(v_name, v_unit)) in VARS.iter().enumerate() {
        let stream_idx = local_idx * 6 + v_idx;
        let start = *offsets.get(stream_idx)?;
        let end = *offsets.get(stream_idx + 1)?;
        let raw = try_inflate_zlib(blob.get(start..end)?).ok()?;
        let mut xs = Vec::new();
        let mut ys = Vec::new();
        // 125 years (1901..=2025) x 13 u16 slots (slot 0 = annual, 1..=12 = Jan..Dec)
        for yr_off in 0..125usize {
            let byte_off = yr_off * 13 * 2;
            if let Some(pair) = raw.get(byte_off..byte_off + 2) {
                let code = u16::from_le_bytes([pair[0], pair[1]]);
                if code != 65535 {
                    let val = (f64::from(code) - 1000.0) * 0.1;
                    xs.push((1901 + yr_off) as f64);
                    ys.push(val);
                }
            }
        }
        if let Some(&last) = ys.last() {
            b.push_line(format!("{v_name}: {last:.2} {v_unit}"));
        }
        b.push_series(v_name, v_unit, xs, ys);
    }
    Some(b.finish())
}

static SECTIONS_RAW: OnceLock<Option<Vec<u8>>> = OnceLock::new();

fn decode_ocean_sections(place_idx: i32) -> Option<WdSnapshot> {
    let sec_places = goship_sections::places();
    let sections = goship_sections::sections();
    let pressures = goship_sections::pressures();
    let casts = goship_sections::casts();

    let local_idx = places().resolve_local_place("ocean_sections", place_idx, sections.len());
    let place = sec_places.get(local_idx)?;
    let sec = sections.get(local_idx)?;
    let cast_idx = sec.span.end.checked_sub(1)?;
    let cast = casts.get(cast_idx)?;

    let blob = SECTIONS_RAW
        .get_or_init(|| read_fixture_bytes("atlas/sections.z"))
        .as_ref()?;
    let raw = try_inflate_zlib(blob.get(cast.range.clone())?).ok()?;
    let n_pres = pressures.len();
    let width = sec.width;
    if raw.len() < 3 * n_pres * width * 2 {
        return None;
    }

    let mut b = SnapshotBuilder::new(
        "ocean_sections",
        format!("GO-SHIP Easy Ocean // {} ({})", place.name, cast.mid),
        "ARCHIVE",
    );
    b.shape = "Profile".to_string();
    b.push_line(format!(
        "{} — Survey #{} ({} to {})",
        place.name, cast.repeat, cast.start, cast.end
    ));

    let mut temp_grid = vec![0.0f32; n_pres * width];
    let mid_col = width / 2;

    for (field_idx, (fname, funit)) in [
        ("Potential Temperature", "deg C"),
        ("Practical Salinity", "PSU"),
        ("Dissolved Oxygen", "umol/kg"),
    ]
    .into_iter()
    .enumerate()
    {
        let mut p_xs = Vec::new();
        let mut p_ys = Vec::new();
        for p_row in 0..n_pres {
            let mut acc = 0u16;
            let mut row_vals = Vec::with_capacity(width);
            for col in 0..width {
                let idx = (field_idx * n_pres + p_row) * width + col;
                let d = u16::from_le_bytes([raw[idx * 2], raw[idx * 2 + 1]]);
                acc = acc.wrapping_add(d);
                let phys = if acc == 65535 {
                    None
                } else {
                    Some(match field_idx {
                        0 => (f64::from(acc) - 5000.0) / 1000.0,
                        1 => f64::from(acc) / 1000.0,
                        _ => f64::from(acc) / 100.0,
                    })
                };
                if field_idx == 0 {
                    temp_grid[p_row * width + col] = phys.unwrap_or(0.0) as f32;
                }
                row_vals.push(phys);
            }
            // Pick midpoint column or nearest valid station at this pressure
            let chosen = row_vals
                .get(mid_col)
                .copied()
                .flatten()
                .or_else(|| row_vals.into_iter().flatten().next());
            if let Some(val) = chosen {
                p_xs.push(f64::from(pressures[p_row]));
                p_ys.push(val);
            }
        }
        b.push_series(fname, funit, p_xs, p_ys);
    }

    b.set_grid(n_pres, width, temp_grid);

    // Add hydrographic station transect markers
    for step_i in (0..width).step_by((width / 24).max(1)) {
        let coord = sec.start + (step_i as f64) * sec.step;
        let (lat, lon) = if sec.along_lat {
            (coord, sec.fixed)
        } else {
            (sec.fixed, coord)
        };
        b.push_marker(lat, lon, 0.0, step_i as f64, 0, place.id);
    }
    Some(b.finish())
}

static SPECTRA_RAW: OnceLock<Option<Vec<u8>>> = OnceLock::new();

fn decode_stellar_spectra(place_idx: i32) -> Option<WdSnapshot> {
    let sp_places = spitzer_spectra::places();
    let targets = spitzer_spectra::targets();
    let local_idx = places().resolve_local_place("stellar_spectra", place_idx, targets.len());
    let place = sp_places.get(local_idx)?;
    let target = targets.get(local_idx)?;

    let raw = SPECTRA_RAW
        .get_or_init(|| read_fixture_zlib("atlas/spectra.z"))
        .as_ref()?;
    let mut wl = Vec::new();
    let mut flux = Vec::new();
    let mut err = Vec::new();
    for rec_idx in target.range.clone() {
        let off = rec_idx * 25;
        let Some(rec) = raw.get(off..off + 25) else {
            break;
        };
        let x = f64::from_le_bytes(rec[1..9].try_into().ok()?);
        let y = f64::from_le_bytes(rec[9..17].try_into().ok()?);
        let e = f64::from_le_bytes(rec[17..25].try_into().ok()?);
        wl.push(x);
        flux.push(y);
        err.push(e);
    }

    let mut b = SnapshotBuilder::new(
        "stellar_spectra",
        format!("Spitzer IRS SASS // {} ({})", place.name, place.region),
        "ARCHIVE",
    );
    b.shape = "Prism".to_string();
    b.push_line(format!(
        "{} — Spectral Type {} // Observed {}",
        place.name, place.region, target.observed
    ));
    b.push_line(format!("{} native IRS spectral bins (5-38 um)", wl.len()));
    b.push_series("Flux Density", "Jy", wl.clone(), flux);
    b.push_series("1-Sigma Uncertainty", "Jy", wl, err);
    Some(b.finish())
}

/* =========================================================================
 * Public Archive Entrypoint
 * ========================================================================= */

pub fn acquire_archive_snapshot(channel_key: &str, place_idx: i32) -> Option<WdSnapshot> {
    if let Some(obs_group) = find_obs_group(channel_key) {
        // None would let the engine substitute demo readings for a missing or corrupt book.
        return Some(
            decode_obs_group(channel_key, obs_group, place_idx).unwrap_or_else(|| {
                let mut b = SnapshotBuilder::new(channel_key, "Observation archive", "ERR");
                b.error_msg =
                    format!("Could not read or decode the observation archive for {channel_key}");
                b.push_line(b.error_msg.clone());
                b.finish()
            }),
        );
    }
    if let Some(wdi_group) = find_wdi_group(channel_key) {
        return decode_wdi_group(channel_key, wdi_group, place_idx);
    }
    match channel_key {
        "temperature_record" => decode_temperature_record(place_idx),
        "sunspot_cycle" => decode_sunspot_cycle(),
        "sea_level_record" => decode_sea_level_record(place_idx),
        "country_climate" => decode_country_climate(place_idx),
        "ocean_sections" => decode_ocean_sections(place_idx),
        "stellar_spectra" => decode_stellar_spectra(place_idx),
        _ => acquire_standalone_archive(channel_key, place_idx),
    }
}
