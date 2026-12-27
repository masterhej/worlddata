//! Modeled air quality from Open-Meteo / CAMS ENSEMBLE (app-independent).
use crate::{AcquiredData, SourceError, SourcePayload, http::get_text};
use serde::Deserialize;
use worlddata_model::{AirCity, AirSample, GeoCity, sanitize};

pub const SOURCE_LABEL: &str = "Open-Meteo / CAMS ENSEMBLE (model)";
pub const URL: &str = "https://air-quality-api.open-meteo.com/v1/air-quality";
pub const MAX_CITIES: usize = 3;

#[derive(Deserialize)]
#[serde(untagged)]
enum Responses {
    One(Box<SiteResponse>),
    Many(Vec<SiteResponse>),
}

#[derive(Deserialize)]
struct SiteResponse {
    location_id: Option<usize>,
    current: Option<Current>,
    hourly: Option<Hourly>,
}

#[derive(Deserialize)]
struct Current {
    time: u64,
    us_aqi: Option<u16>,
    pm2_5: Option<f64>,
    pm10: Option<f64>,
}

#[derive(Deserialize)]
struct Hourly {
    time: Vec<u64>,
    #[serde(default)]
    us_aqi: Vec<Option<u16>>,
    #[serde(default)]
    pm2_5: Vec<Option<f64>>,
    #[serde(default)]
    pm10: Vec<Option<f64>>,
}

fn valid_pm(p: Option<f64>) -> Option<f64> {
    p.filter(|v| v.is_finite() && *v >= 0.0)
}

fn sample(time: u64, aqi: Option<u16>, pm25: Option<f64>, pm10: Option<f64>) -> AirSample {
    AirSample {
        time,
        us_aqi: aqi,
        pm25: valid_pm(pm25),
        pm10: valid_pm(pm10),
    }
}

fn has_value(s: &AirSample) -> bool {
    s.us_aqi.is_some() || s.pm25.is_some() || s.pm10.is_some()
}

pub fn build_query_url(cities: &[GeoCity]) -> Result<String, SourceError> {
    let cities = &cities[..cities.len().min(MAX_CITIES)];
    if cities.is_empty() {
        return Err(SourceError::new("No air quality cities configured"));
    }
    let lat = cities
        .iter()
        .map(|c| c.lat.to_string())
        .collect::<Vec<_>>()
        .join(",");
    let lon = cities
        .iter()
        .map(|c| c.lon.to_string())
        .collect::<Vec<_>>()
        .join(",");
    Ok(format!(
        "{URL}?latitude={lat}&longitude={lon}&current=us_aqi,pm2_5,pm10&hourly=us_aqi,pm2_5,pm10&forecast_days=2&timezone=GMT&timeformat=unixtime"
    ))
}

pub fn normalize(raw: &str, cities: &[GeoCity]) -> Result<Vec<AirCity>, SourceError> {
    let rows = match serde_json::from_str::<Responses>(raw)
        .map_err(|_| SourceError::new("Open-Meteo air quality response unavailable"))?
    {
        Responses::One(row) => vec![*row],
        Responses::Many(rows) => rows,
    };
    if rows.len() != cities.len() {
        return Err(SourceError::new(
            "Open-Meteo did not return the requested city count",
        ));
    }
    let mut locations: Vec<Option<SiteResponse>> = (0..cities.len()).map(|_| None).collect();
    for row in rows {
        let idx = row.location_id.unwrap_or(0);
        let slot = locations
            .get_mut(idx)
            .filter(|slot| slot.is_none())
            .ok_or_else(|| SourceError::new("Unexpected Open-Meteo location index"))?;
        *slot = Some(row);
    }
    let air: Vec<_> = locations
        .into_iter()
        .flatten()
        .zip(cities)
        .map(|(row, city)| {
            let current = row
                .current
                .map(|p| sample(p.time, p.us_aqi, p.pm2_5, p.pm10))
                .filter(has_value);
            let mut hourly: Vec<_> = row.hourly.map_or_else(Vec::new, |h| {
                h.time
                    .into_iter()
                    .take(48)
                    .enumerate()
                    .map(|(i, t)| {
                        sample(
                            t,
                            h.us_aqi.get(i).copied().flatten(),
                            h.pm2_5.get(i).copied().flatten(),
                            h.pm10.get(i).copied().flatten(),
                        )
                    })
                    .collect()
            });
            hourly.sort_by_key(|p| p.time);
            hourly.dedup_by_key(|p| p.time);
            AirCity {
                name: sanitize(&city.name),
                current,
                hourly,
            }
        })
        .collect();
    if air
        .iter()
        .all(|city| city.current.is_none() && !city.hourly.iter().any(has_value))
    {
        return Err(SourceError::new("No air quality model readings"));
    }
    Ok(air)
}

pub fn fetch_with<F>(cities: &[GeoCity], fetch_json: F) -> Result<AcquiredData, SourceError>
where
    F: FnOnce(&str) -> Result<(String, Option<u64>), SourceError>,
{
    let cities = &cities[..cities.len().min(MAX_CITIES)];
    let url = build_query_url(cities)?;
    let (raw, retry) = fetch_json(&url)?;
    let air = normalize(&raw, cities)?;
    let observed = air
        .iter()
        .filter_map(|city| city.current.map(|p| p.time))
        .max()
        .unwrap_or(0);
    let summary = format!("{} model locations", air.len());
    Ok(AcquiredData {
        source_key: "air",
        source_label: SOURCE_LABEL,
        observed_unix: observed,
        lines: vec![summary],
        payload: SourcePayload::AirQuality(air),
        retry_after: retry,
    })
}

pub fn fetch(agent: &ureq::Agent, cities: &[GeoCity]) -> Result<AcquiredData, SourceError> {
    fetch_with(cities, |url| get_text(agent, url, 128 * 1024))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn cities() -> Vec<GeoCity> {
        vec![
            GeoCity { name: "First".into(), lat: 0.0, lon: 0.0 },
            GeoCity { name: "Second".into(), lat: 1.0, lon: 1.0 },
        ]
    }

    #[test]
    fn preserves_location_order_and_rejects_negative_pm() {
        let raw = r#"[
            {"location_id":1,"current":{"time":1800000000,"us_aqi":0,"pm2_5":-7,"pm10":2.4}},
            {"current":{"time":1800000000,"us_aqi":31,"pm2_5":8.2,"pm10":null},
             "hourly":{"time":[1800003600,1800000000],"us_aqi":[null,33],"pm2_5":[7]}}
        ]"#;
        let rows = normalize(raw, &cities()).unwrap();
        assert_eq!(rows[0].name, "First");
        assert_eq!(rows[0].current.unwrap().us_aqi, Some(31));
        assert_eq!(rows[0].hourly[0].us_aqi, Some(33));
        assert_eq!(rows[1].current.unwrap().pm25, None);
    }
}
