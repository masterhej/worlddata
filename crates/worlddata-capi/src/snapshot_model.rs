// SPDX-License-Identifier: MIT OR Apache-2.0
//! Normalized snapshot model (`wd_snapshot_t`) and presentation archetype routing
//! shared across all WorldData channels.

use crate::fixtures::CachedGrid;
use crate::types::*;
use std::ffi::CString;

pub struct InternalSeries {
    pub name_c: CString,
    pub unit_c: CString,
    pub x: Vec<f64>,
    pub y: Vec<f64>,
    pub min_y: f64,
    pub max_y: f64,
    pub latest_y: f64,
}

impl InternalSeries {
    pub fn new(name: &str, unit: &str, raw_x: Vec<f64>, raw_y: Vec<f64>) -> Option<Self> {
        let len = raw_x.len().min(raw_y.len());
        let mut x = Vec::with_capacity(len);
        let mut y = Vec::with_capacity(len);
        let mut min_y = f64::INFINITY;
        let mut max_y = f64::NEG_INFINITY;
        for i in 0..len {
            let xv = raw_x[i];
            let yv = raw_y[i];
            if xv.is_finite() && yv.is_finite() {
                min_y = min_y.min(yv);
                max_y = max_y.max(yv);
                x.push(xv);
                y.push(yv);
            }
        }
        if y.is_empty() {
            return None;
        }
        let latest_y = *y.last().unwrap_or(&0.0);
        Some(Self {
            name_c: make_cstr(name),
            unit_c: make_cstr(unit),
            x,
            y,
            min_y,
            max_y,
            latest_y,
        })
    }

    pub fn view(&self) -> WdSeriesView {
        WdSeriesView {
            name: self.name_c.as_ptr(),
            unit: self.unit_c.as_ptr(),
            count: self.y.len() as u32,
            x: self.x.as_ptr(),
            y: self.y.as_ptr(),
            min_y: self.min_y,
            max_y: self.max_y,
            latest_y: self.latest_y,
        }
    }
}

pub struct WdSnapshot {
    pub channel_key_c: CString,
    pub source_label_c: CString,
    pub status_badge_c: CString,
    pub error_msg_c: CString,
    pub observed_unix: u64,
    pub archetype: u32,
    pub shape_c: CString,
    pub lines_c: Vec<CString>,
    pub markers: Vec<WdGeoMarker>,
    pub series: Vec<InternalSeries>,
    pub grid_rows: u32,
    pub grid_cols: u32,
    pub grid_min: f32,
    pub grid_max: f32,
    pub grid_vals: Vec<f32>,
}

impl WdSnapshot {
    pub fn meta(&self) -> WdSnapshotMeta {
        let grid_ptr = if self.grid_rows > 0
            && self.grid_cols > 0
            && self.grid_vals.len() == (self.grid_rows as usize) * (self.grid_cols as usize)
        {
            self.grid_vals.as_ptr()
        } else {
            std::ptr::null()
        };
        WdSnapshotMeta {
            channel_key: self.channel_key_c.as_ptr(),
            source_label: self.source_label_c.as_ptr(),
            status_badge: self.status_badge_c.as_ptr(),
            error_msg: self.error_msg_c.as_ptr(),
            observed_unix: self.observed_unix,
            archetype: self.archetype,
            shape: self.shape_c.as_ptr(),
            line_count: self.lines_c.len() as u32,
            marker_count: self.markers.len() as u32,
            series_count: self.series.len() as u32,
            grid_rows: self.grid_rows,
            grid_cols: self.grid_cols,
            grid_min: self.grid_min,
            grid_max: self.grid_max,
            grid_vals: grid_ptr,
        }
    }
}

pub struct SnapshotBuilder {
    pub channel_key: String,
    pub source_label: String,
    pub status_badge: &'static str,
    pub error_msg: String,
    pub observed_unix: u64,
    pub archetype: u32,
    pub shape: String,
    pub lines: Vec<String>,
    pub markers: Vec<WdGeoMarker>,
    pub series: Vec<InternalSeries>,
    pub grid: Option<(u32, u32, f32, f32, Vec<f32>)>,
}

impl SnapshotBuilder {
    pub fn new(
        channel_key: &str,
        source_label: impl Into<String>,
        status_badge: &'static str,
    ) -> Self {
        let (archetype, shape) = default_archetype_and_shape(channel_key);
        Self {
            channel_key: channel_key.to_string(),
            source_label: source_label.into(),
            status_badge,
            error_msg: String::new(),
            observed_unix: 1_798_574_400,
            archetype,
            shape: shape.to_string(),
            lines: Vec::new(),
            markers: Vec::new(),
            series: Vec::new(),
            grid: None,
        }
    }

    pub fn push_line(&mut self, line: impl Into<String>) {
        let s = line.into();
        let trimmed = s.trim();
        if !trimmed.is_empty() {
            self.lines.push(trimmed.to_string());
        }
    }

    pub fn push_marker(
        &mut self,
        lat: f64,
        lon: f64,
        alt_km: f64,
        value: f64,
        category: u32,
        label: &str,
    ) {
        if lat.is_finite() && lon.is_finite() && (-90.0..=90.0).contains(&lat) {
            let lon_wrapped = ((lon + 180.0).rem_euclid(360.0)) - 180.0;
            let alt = if alt_km.is_finite() {
                alt_km as f32
            } else {
                0.0
            };
            let val = if value.is_finite() { value as f32 } else { 0.0 };
            self.markers.push(WdGeoMarker::new(
                lat as f32,
                lon_wrapped as f32,
                alt,
                val,
                category,
                label,
            ));
        }
    }

    pub fn push_series(&mut self, name: &str, unit: &str, x: Vec<f64>, y: Vec<f64>) {
        if let Some(s) = InternalSeries::new(name, unit, x, y) {
            self.series.push(s);
        }
    }

    pub fn push_series_y(&mut self, name: &str, unit: &str, y: Vec<f64>) {
        let x: Vec<f64> = (0..y.len()).map(|i| i as f64).collect();
        self.push_series(name, unit, x, y);
    }

    pub fn set_grid(&mut self, rows: usize, cols: usize, vals: Vec<f32>) {
        if rows == 0 || cols == 0 || vals.len() != rows * cols {
            return;
        }
        let mut gmin = f32::INFINITY;
        let mut gmax = f32::NEG_INFINITY;
        let cleaned: Vec<f32> = vals
            .into_iter()
            .map(|v| {
                if v.is_finite() {
                    gmin = gmin.min(v);
                    gmax = gmax.max(v);
                    v
                } else {
                    0.0
                }
            })
            .collect();
        if !gmin.is_finite() {
            gmin = 0.0;
            gmax = 1.0;
        }
        self.grid = Some((rows as u32, cols as u32, gmin, gmax, cleaned));
    }

    pub fn attach_cached_grid(&mut self, grid: &CachedGrid) {
        self.grid = Some((
            grid.rows,
            grid.cols,
            grid.min_val,
            grid.max_val,
            grid.values.clone(),
        ));
    }

    pub fn finish(mut self) -> WdSnapshot {
        if self.lines.is_empty() {
            if let Some(ch) = worlddata_catalog::channel_by_key(&self.channel_key) {
                self.lines
                    .push(format!("{} // {}", ch.title, ch.description));
            } else {
                self.lines.push(self.source_label.clone());
            }
        }
        let lines_c = self.lines.iter().map(|s| make_cstr(s)).collect();
        let (grid_rows, grid_cols, grid_min, grid_max, grid_vals) =
            self.grid.unwrap_or((0, 0, 0.0, 0.0, Vec::new()));
        WdSnapshot {
            channel_key_c: make_cstr(&self.channel_key),
            source_label_c: make_cstr(&self.source_label),
            status_badge_c: make_cstr(self.status_badge),
            error_msg_c: make_cstr(&self.error_msg),
            observed_unix: self.observed_unix,
            archetype: self.archetype,
            shape_c: make_cstr(&self.shape),
            lines_c,
            markers: self.markers,
            series: self.series,
            grid_rows,
            grid_cols,
            grid_min,
            grid_max,
            grid_vals,
        }
    }
}

pub fn default_archetype_and_shape(channel_key: &str) -> (u32, &'static str) {
    if crate::obs_tables::find_wdi_group(channel_key).is_some() || channel_key == "country_climate"
    {
        return (WD_ARCHETYPE_WORLD_ATLAS, "Signal");
    }
    match channel_key {
        // 0: Globe / Geo
        "globe"
        | "flights"
        | "satellites"
        | "seismology"
        | "global_threats"
        | "ocean_drifters"
        | "harbor_clockwork"
        | "ocean_cargo"
        | "fireball_archive"
        | "eclipse_shadow"
        | "tor_mesh"
        | "ooni_pressure"
        | "dsn_now"
        | "cascadia_gps"
        | "rail_replay"
        | "gravis"
        | "swot_water"
        | "coral_thermal_memory"
        | "gamma_lab" => (WD_ARCHETYPE_GLOBE_GEO, "Radar"),
        // 2: Terrain 3D
        "mars_relief" | "canyon_relief" | "sierra_snow" | "mars_impact" | "merced"
        | "tortugas_cutaway" | "pacific_harbor" | "wireframe" => (WD_ARCHETYPE_TERRAIN_3D, "Fault"),
        "fault_geometry" | "ridgecrest" => (WD_ARCHETYPE_TERRAIN_3D, "Fault"),
        // 3: Spectrogram / 2D Field
        "solar_butterfly" | "solar_radio" | "wave_spectrum" | "kilauea_pressure"
        | "subsurface_lab" | "merger_waves" | "log_radar" | "rf_foundry" | "migration_radar"
        | "ocean_sections" | "enso_replay" | "plasma" | "scope" => {
            (WD_ARCHETYPE_SPECTROGRAM, "Chirp")
        }
        // 4: Polar / Dual / Azimuth
        "auroral_oval" | "polar_ice" | "radio_absorption" | "weather_radar" | "superior_ice"
        | "wave_compass" | "sounding_desk" | "polar_soundings" | "moon" | "daylight"
        | "eht_array" => (WD_ARCHETYPE_POLAR_DUAL, "Compass"),
        // 5: Scatter / Astro / Spectral
        "saturn_occultation"
        | "exoplanet_atlas"
        | "flyby_desk"
        | "wasp39"
        | "supernova"
        | "transit_lab"
        | "stellar_spectra"
        | "stellar_standards"
        | "atomic_lines"
        | "aerosol_prism"
        | "collision"
        | "earth_contact_sheet"
        | "earth_rotation"
        | "cosmic_impact"
        | "starfield" => (WD_ARCHETYPE_SCATTER_ASTRO, "Prism"),
        // 6: Market / Finance
        "fiscal_balance" | "tax_receipts" | "treasury_debt" | "euro_exchange" => {
            (WD_ARCHETYPE_MARKET_FINANCE, "Signal")
        }
        "stocks"
        | "yield_curve"
        | "mempool_quarry"
        | "commodity_prices"
        | "real_gdp_expenditure"
        | "ethanol_flow_stock"
        | "energy_prices"
        | "consumer_prices"
        | "price_levels"
        | "business_dynamics" => (WD_ARCHETYPE_MARKET_FINANCE, "Volume"),
        // 7: Ops / Network / Host Telemetry
        "system" | "threats" | "whodis" | "bgp_storm" | "socket_matrix" | "path_prism"
        | "lan_reef" | "patch_gravity" | "ct_frontier" | "clock_orrery" | "transfers"
        | "status_deck" | "release_radar" | "pod_forge" | "trace_lab" | "fleet_rack" | "logs"
        | "trees" | "files" | "probe" | "pulse_log" | "matrix" | "opsec" | "code" | "hex"
        | "passwords" | "randomart" | "banners" | "manuals" | "ascii" => {
            (WD_ARCHETYPE_OPS_TELEMETRY, "Signal")
        }
        _ => (WD_ARCHETYPE_TIME_SERIES, "Signal"),
    }
}
