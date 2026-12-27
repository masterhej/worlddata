//! U.S. Treasury daily par yield curve reference observations (app-independent).
use crate::{AcquiredData, SourceError, SourcePayload, http::get_text};
use roxmltree::{Document, ParsingOptions};
use sgp4::chrono::{DateTime, Datelike, NaiveDate};
use worlddata_model::{TreasuryCurve, TreasuryYield, now_unix};

pub const SOURCE_LABEL: &str = "U.S. Treasury daily par yield curve";
pub const URL: &str =
    "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml";
const ATOM: &str = "http://www.w3.org/2005/Atom";
const META: &str = "http://schemas.microsoft.com/ado/2007/08/dataservices/metadata";
const DATA: &str = "http://schemas.microsoft.com/ado/2007/08/dataservices";
const COLUMNS: [&str; 7] = [
    "BC_3MONTH",
    "BC_6MONTH",
    "BC_1YEAR",
    "BC_2YEAR",
    "BC_5YEAR",
    "BC_10YEAR",
    "BC_30YEAR",
];

pub fn fetch_from_with<F>(
    base: &str,
    mut fetch_xml: F,
    today: NaiveDate,
) -> Result<AcquiredData, SourceError>
where
    F: FnMut(&str) -> Result<(String, Option<u64>), SourceError>,
{
    let mut for_month = |month: NaiveDate| {
        let ym = month.format("%Y%m");
        let url =
            format!("{base}?data=daily_treasury_yield_curve&field_tdr_date_value_month={ym}");
        let (body, _) = fetch_xml(&url)?;
        parse_xml(&body, today)
    };
    let mut rows = for_month(today)?;
    let mut retry = None;
    if rows.len() < 2
        && let Some(prior) =
            NaiveDate::from_ymd_opt(today.year(), today.month(), 1).and_then(|d| d.pred_opt())
    {
        match for_month(prior) {
            Ok(more) => rows.extend(more),
            Err(err) if rows.is_empty() => return Err(err),
            Err(err) => retry = err.retry_after,
        }
    }
    rows.sort_by(|a, b| b.date.cmp(&a.date));
    rows.dedup_by(|a, b| a.date == b.date);
    let mut iter = rows.into_iter();
    let latest = iter
        .next()
        .ok_or_else(|| SourceError::new("No recent Treasury curve observations"))?;
    let ref_line = format!("Reference date {}", latest.date);
    let curve = TreasuryCurve {
        latest,
        prior: iter.next(),
    };
    Ok(AcquiredData {
        source_key: "treasury",
        source_label: SOURCE_LABEL,
        observed_unix: 0,
        lines: vec![ref_line],
        payload: SourcePayload::Treasury(curve),
        retry_after: retry,
    })
}

pub fn fetch_with<F>(fetch_xml: F, today: NaiveDate) -> Result<AcquiredData, SourceError>
where
    F: FnMut(&str) -> Result<(String, Option<u64>), SourceError>,
{
    fetch_from_with(URL, fetch_xml, today)
}

pub fn fetch(agent: &ureq::Agent) -> Result<AcquiredData, SourceError> {
    let today = DateTime::from_timestamp(now_unix() as i64, 0)
        .ok_or_else(|| SourceError::new("Invalid clock"))?
        .date_naive();
    fetch_with(|url| get_text(agent, url, 128 * 1024), today)
}

pub fn parse_xml(xml: &str, today: NaiveDate) -> Result<Vec<TreasuryYield>, SourceError> {
    let options = ParsingOptions {
        allow_dtd: false,
        nodes_limit: 15_000,
        ..Default::default()
    };
    let doc = Document::parse_with_options(xml, options)
        .map_err(|_| SourceError::new("Invalid Treasury XML response"))?;
    let feed = doc.root_element();
    if !feed.has_tag_name((ATOM, "feed")) {
        return Err(SourceError::new("Unexpected Treasury XML feed"));
    }
    let mut result = Vec::new();
    for entry in feed
        .children()
        .filter(|n| n.has_tag_name((ATOM, "entry")))
        .take(60)
    {
        let Some(p) = entry
            .children()
            .find(|n| n.has_tag_name((ATOM, "content")))
            .and_then(|content| content.children().find(|n| n.has_tag_name((META, "properties"))))
        else {
            continue;
        };
        let value = |key: &str| {
            p.children()
                .find(|n| n.has_tag_name((DATA, key)))
                .filter(|n| n.attribute((META, "null")) != Some("true"))
                .and_then(|n| n.text())
        };
        let date = value("NEW_DATE")
            .and_then(|s| s.split('T').next())
            .and_then(|s| NaiveDate::parse_from_str(s, "%Y-%m-%d").ok());
        let Some(date) = date.filter(|d| *d <= today) else {
            continue;
        };
        let basis_points = COLUMNS.map(|key| {
            value(key)
                .and_then(|s| s.trim().parse::<f64>().ok())
                .filter(|x| (-5.0..=50.0).contains(x))
                .map(|v| (v * 100.0).round() as i16)
        });
        if basis_points.iter().any(Option::is_some) {
            result.push(TreasuryYield {
                date: date.to_string(),
                basis_points,
            });
        }
    }
    result.sort_by(|a, b| b.date.cmp(&a.date));
    result.dedup_by(|a, b| a.date == b.date);
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_treasury_atom_feed() {
        let xml = r#"<feed xmlns="http://www.w3.org/2005/Atom"
            xmlns:m="http://schemas.microsoft.com/ado/2007/08/dataservices/metadata"
            xmlns:d="http://schemas.microsoft.com/ado/2007/08/dataservices">
            <entry><content><m:properties>
                <d:NEW_DATE>2026-04-10T00:00:00</d:NEW_DATE>
                <d:BC_3MONTH>4.25</d:BC_3MONTH>
                <d:BC_10YEAR>4.52</d:BC_10YEAR>
                <d:BC_30YEAR m:null="true"/>
            </m:properties></content></entry></feed>"#;
        let today = NaiveDate::from_ymd_opt(2026, 4, 12).unwrap();
        let rows = parse_xml(xml, today).unwrap();
        assert_eq!(rows.len(), 1);
        assert_eq!(rows[0].date, "2026-04-10");
        assert_eq!(rows[0].basis_points[0], Some(425));
        assert_eq!(rows[0].basis_points[5], Some(452));
        assert_eq!(rows[0].basis_points[6], None);
    }
}
