#!/usr/bin/env python3
"""Seed WorldData TOML manifests deterministically from CyberCenter's catalog.rs.

Run once to bootstrap (or re-sync) manifest/*.toml with zero manual transcription errors.
After seeding, manifest/*.toml is the canonical machine-readable source of truth.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CC = Path.home() / "Documents/CODE/ispeakleet/src/catalog.rs"

DOMAINS = [
    ("operations", "Live Operations", "OPS", 1,
     "Real-time global situational awareness and flagship multi-feed monitors"),
    ("earth", "Earth & Environment", "EARTH", 2,
     "Live weather, radar, ocean, hydrology, seismology and planetary climate archives"),
    ("space", "Space & Astronomy", "SPACE", 3,
     "Solar activity, orbital tracks, lunar/planetary missions, exoplanets and deep space"),
    ("economy", "Economy & Society", "ECON", 4,
     "Markets, treasury curves, power grids, shipping, freight, trade and global indicators"),
    ("networks", "Networks & Security", "NET", 5,
     "Domain intel, global cyber threats, BGP routing, certificate transparency and censorship"),
    ("systems", "Systems & Signals", "SYS", 6,
     "Local host telemetry, containers, logs, probes, audio spectrum and radio instruments"),
    ("visuals", "Visuals & Demos", "VIS", 7,
     "Procedural visualizers, terminal streams, text art and built-in references"),
]

TOPIC_DOMAIN = {
    "Weather": ("earth", 10),
    "Ocean": ("earth", 20),
    "Waterways": ("earth", 30),
    "Earth": ("earth", 40),
    "Planet": ("earth", 50),
    "Space": ("space", 10),
    "Energy": ("economy", 10),
    "Logistics": ("economy", 20),
    "Society": ("economy", 30),
    "Daily": ("economy", 40),
    "Network": ("networks", 10),
    "Systems": ("systems", 10),
    "Signals": ("systems", 20),
    "Visuals": ("visuals", 10),
}

# Flagship editorial ranks (ordered intentionally for default Logical browsing).
FLAGSHIP_RANK = {
    "globe": ("operations", 10),
    "weather_radar": ("operations", 20),
    "flights": ("operations", 30),
    "solar": ("operations", 40),
    "stocks": ("operations", 50),
    "seismology": ("operations", 60),
    "global_threats": ("operations", 70),
    "satellites": ("operations", 80),
    "whodis": ("operations", 90),
    "weather": ("operations", 100),
    "system": ("operations", 110),
    "scope": ("operations", 120),
    "threats": ("operations", 130),
    "auroral_oval": ("operations", 140),
    "yield_curve": ("operations", 150),
    "air_quality": ("operations", 160),
    "pulse_log": ("operations", 170),
    "bgp_storm": ("operations", 180),
}

REQUIRES_KEY = {"stocks", "flights"}

MAPPED_KEYS = {
    "globe", "weather", "weather_radar", "satellites", "flights", "global_threats",
    "seismology", "air_quality", "auroral_oval", "coastal", "river_gauge", "wave_watch",
    "ocean_cargo", "harbor_clockwork", "ocean_drifters", "dart_tsunami", "sounding_desk",
    "magnetometer", "grid_pulse", "gamma_lab", "canyon_relief", "ridgecrest",
    "kilauea_pressure", "cascadia_gps", "sierra_snow", "wave_spectrum", "aerosol_prism",
    "grid_eclipse", "daylight", "earth_epic",
}

PROVIDERS = [
    ("multi_global", "Composite Global Feeds (CelesTrak, ADS-B, NetAPI, Natural Earth)",
     "https://cyberfracture.com", "Public Domain / CC BY 4.0 / Provider Terms",
     "Combines orbital TLEs, ADS-B tracks, NetAPI threat intel (CC BY 4.0) and Natural Earth vectors",
     False, "commercial_api_plan",
     "Composite includes ADS-B/CelesTrak feeds; substitute commercial ADS-B/orbital agreements before commercial distribution"),
    ("open_meteo", "Open-Meteo & CAMS ENSEMBLE",
     "https://open-meteo.com/", "CC BY 4.0 (Data) / Non-Commercial Free API",
     "Weather forecasts and CAMS air quality model data via Open-Meteo (CC BY 4.0)",
     False, "commercial_api_plan",
     "Data is CC BY 4.0, but Open-Meteo's free hosted API is non-commercial; purchase an Open-Meteo Commercial API plan or self-host for commercial builds"),
    ("rainviewer_nhc", "RainViewer & NOAA National Hurricane Center",
     "https://www.rainviewer.com/", "Provider Terms / NOAA Public Domain",
     "Doppler radar mosaic via RainViewer; tropical cyclone tracks via NOAA NHC",
     False, "commercial_api_plan",
     "NOAA NHC tracks are Public Domain, but RainViewer's free radar tile API restricts commercial use; purchase a commercial radar API or use direct NOAA NEXRAD"),
    ("noaa_swpc", "NOAA Space Weather Prediction Center",
     "https://www.swpc.noaa.gov/", "U.S. Government Public Domain",
     "Solar imagery, X-ray flux, geomagnetic Kp, DRAP and auroral oval via NOAA SWPC",
     True, "open",
     "U.S. Federal Public Domain data; commercial use permitted with attribution"),
    ("celestrak", "CelesTrak NORAD GP Orbital Elements",
     "https://celestrak.org/", "Public Orbital Elements / Provider Terms",
     "Orbital elements via CelesTrak propagated locally with SGP4",
     True, "open",
     "Public GP orbital elements; cache aggressively and respect CelesTrak query-rate policies or Space-Track credentials"),
    ("adsb_opensky", "adsb.lol & OpenSky Network",
     "https://api.adsb.lol/", "ODbL / OpenSky Non-Commercial Terms",
     "Live ADS-B transponder state vectors via adsb.lol and optional OpenSky Network",
     False, "commercial_api_plan",
     "OpenSky free API is strictly non-commercial/research; adsb.lol uses ODbL — use a commercial ADS-B feed or commercial agreement for paid builds"),
    ("yahoo_finnhub", "Yahoo Finance & Finnhub",
     "https://finnhub.io/", "Non-Commercial Free Tier / Provider Terms",
     "Delayed market quotes via Yahoo Finance and optional Finnhub API token",
     False, "non_commercial_free_api",
     "Unofficial Yahoo Finance endpoints and Finnhub free tier are non-commercial; require a paid market-data license or user-supplied commercial API key"),
    ("us_treasury", "U.S. Department of the Treasury",
     "https://home.treasury.gov/", "U.S. Government Public Domain",
     "Daily Treasury par yield curve rates XML feed",
     True, "open",
     "U.S. Federal Public Domain data; commercial use permitted"),
    ("usgs_smithsonian", "USGS Earthquake Hazards, INTERMAGNET, NOAA & PB2002",
     "https://earthquake.usgs.gov/", "U.S. Government Public Domain / Academic",
     "Real-time earthquakes via USGS, geomagnetic observatories, volcanic advisories and PB2002 plate boundaries",
     True, "open",
     "USGS public domain feeds and open scientific data; retain attribution"),
    ("noaa_coops_ndbc", "NOAA CO-OPS, NDBC & USGS Water Services",
     "https://tidesandcurrents.noaa.gov/", "U.S. Government Public Domain",
     "Coastal tide datums, ocean wave buoys, DART tsunameters and USGS river streamgages",
     True, "open",
     "U.S. Federal Public Domain data; commercial use permitted"),
    ("nasa_jpl_gsfc", "NASA / JPL / GSFC / PDS Open Science Archives",
     "https://api.nasa.gov/", "U.S. Government Public Domain / Open Science",
     "NASA EPIC, CNEOS/SBDB, Exoplanet Archive, DSN, MOLA, PDS, Wind/WAVES, AERONET and GSFC",
     True, "open",
     "U.S. Federal Public Domain open science feeds and archives"),
    ("netapi_sans", "NetAPI, SANS ISC, abuse.ch, CISA KEV & FIRST EPSS",
     "https://netapi.com/compromised-ips/", "CC BY 4.0 / Public Domain / Open Feeds",
     "NetAPI Compromised IPs (CC BY 4.0), SANS ISC, abuse.ch, CISA KEV and FIRST EPSS",
     True, "open",
     "CC BY 4.0 and U.S. CISA Public Domain feeds; preserve NetAPI attribution"),
    ("ripe_ioda_ooni", "RIPE NCC RIPEstat, Georgia Tech IODA, Tor & OONI",
     "https://stat.ripe.net/", "Open Internet Measurement Data",
     "BGP routing via RIPEstat, outage telemetry via IODA, Tor metrics and OONI censorship probes",
     True, "open",
     "Open internet measurement APIs; respect fair-use polling intervals and cite providers"),
    ("rdap_dns_ct", "RDAP Registries, DNS, NTP & Certificate Transparency Logs",
     "https://crt.sh/", "Public Protocol Data",
     "RDAP/DNS/TLS/NTP/CT log lookups, path recon and WHODIS domain intelligence",
     True, "open",
     "Public internet protocol lookups (RDAP, DNS, NTP, CT logs)"),
    ("mempool_space", "mempool.space Bitcoin Network Telemetry",
     "https://mempool.space/", "Open API / Provider Terms",
     "Real-time Bitcoin mempool and fee telemetry via mempool.space",
     True, "open",
     "Public mempool.space REST API; respect rate limits or point at a self-hosted mempool instance at commercial scale"),
    ("fintraffic_kystverket", "Fintraffic Digitraffic, Kystverket & NOAA MarineCadastre",
     "https://www.digitraffic.fi/", "CC BY 4.0 / Public Domain",
     "Maritime AIS vessel tracking via Fintraffic (CC BY 4.0), Kystverket and NOAA MarineCadastre",
     True, "open",
     "CC BY 4.0 (Fintraffic) and Public Domain (NOAA); retain attribution"),
    ("neso_eia_grid", "NESO Carbon Intensity, Energinet & U.S. EIA",
     "https://carbonintensity.org.uk/", "CC BY 4.0 / Public Domain",
     "Regional power grid generation mix and intensity via NESO, Energinet and U.S. EIA",
     True, "open",
     "CC BY 4.0 and Public Domain regional grid datasets; retain attribution"),
    ("world_bank_wdi", "World Bank World Development Indicators & Pink Sheet",
     "https://data.worldbank.org/", "CC BY 4.0",
     "World Bank WDI indicators and commodity price benchmarks (CC BY 4.0) with Natural Earth 1:50m",
     True, "open",
     "CC BY 4.0 open economic indicators; retain World Bank attribution"),
    ("eurostat", "Eurostat Official European Statistics",
     "https://ec.europa.eu/eurostat", "CC BY 4.0 / Eurostat Reuse Notice",
     "European economic, demographic, energy, housing and transport statistics via Eurostat",
     True, "open",
     "CC BY 4.0 official EU statistics; retain Eurostat attribution"),
    ("status_releases", "Public Service Status Pages & GitHub Releases",
     "https://www.githubstatus.com/", "Public Status / Atom Feeds",
     "Official Statuspage JSON endpoints (GitHub, Cloudflare, npm, Docker, OpenAI) and public GitHub release Atom feeds",
     True, "open",
     "Public vendor status feeds and GitHub release Atom feeds"),
    ("user_probe", "User-Configured Endpoint Probe",
     "https://cyberfracture.com", "MIT OR Apache-2.0 (User Target)",
     "User-configured HTTP/TCP/TLS health probes targeting endpoints chosen by the operator",
     True, "open",
     "Operator-supplied endpoints; no third-party data redistribution"),
    ("scientific_archives", "NOAA NCEI, WGMS, USGS, FAOSTAT, GWOSC, NIST & Open Science Archives",
     "https://www.ncei.noaa.gov/", "Public Domain / CC BY 4.0 / Open Science",
     "Peer-reviewed public geophysical, oceanographic, climate, paleoclimate and physics archives",
     True, "open",
     "Open scientific datasets; retain per-dataset citations in DATA_NOTICE.md"),
    ("local_system", "Local Host OS, Audio, Network & Ephemeris Computation",
     "https://cyberfracture.com", "MIT OR Apache-2.0 (Local Computation)",
     "Local OS telemetry, PipeWire/PulseAudio scope, LAN sockets, Docker/fleet and SunCalc ephemeris",
     True, "open",
     "100% local host computation; zero external provider restrictions"),
    ("builtin_visual", "WorldData / Procedural Built-In Visualizers & Reference",
     "https://cyberfracture.com", "MIT OR Apache-2.0",
     "Built-in procedural visualizers, terminal tools and offline reference documentation",
     True, "open",
     "First-party MIT OR Apache-2.0 procedural visuals and documentation"),
]


def to_snake(ident: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", ident).lower()


def escape_toml(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def infer_provider(key: str, source: str, family: str, aliases: str, desc: str) -> str:
    text = f"{key} {aliases} {desc}".lower()
    if key == "globe":
        return "multi_global"
    if source in ("visual", "reference"):
        return "builtin_visual"
    if source == "local":
        return "local_system"
    if key in ("weather", "air_quality"):
        return "open_meteo"
    if key == "weather_radar":
        return "rainviewer_nhc"
    if key in ("solar", "auroral_oval", "radio_absorption", "sunspot_cycle", "solar_butterfly"):
        return "noaa_swpc"
    if key == "satellites":
        return "celestrak"
    if key == "flights":
        return "adsb_opensky"
    if key == "stocks":
        return "yahoo_finnhub"
    if key == "yield_curve":
        return "us_treasury"
    if key in ("seismology", "magnetometer", "ridgecrest", "kilauea_pressure", "cascadia_gps"):
        return "usgs_smithsonian"
    if key in ("coastal", "river_gauge", "wave_watch", "dart_tsunami", "ocean_drifters", "sounding_desk"):
        return "noaa_coops_ndbc"
    if key in ("threats", "global_threats", "patch_gravity"):
        return "netapi_sans"
    if key in ("bgp_storm", "tor_mesh", "ooni_pressure"):
        return "ripe_ioda_ooni"
    if key in ("whodis", "ct_frontier", "path_prism", "clock_orrery"):
        return "rdap_dns_ct"
    if key == "mempool_quarry":
        return "mempool_space"
    if key in ("status_deck", "release_radar"):
        return "status_releases"
    if key == "probe":
        return "user_probe"
    if key in ("ocean_cargo", "harbor_clockwork", "baltic_ais"):
        return "fintraffic_kystverket"
    if key in ("grid_pulse", "grid_eclipse", "grid_week", "battery_clock", "ethanol_flow_stock"):
        return "neso_eia_grid"
    if "eurostat" in text:
        return "eurostat"
    if family == "world" or "world bank" in text or re.search(r"\bwdi\b", text) or "pink sheet" in text:
        return "world_bank_wdi"
    if any(k in text for k in ("nasa", "jpl", "dsn", "mars", "exoplanet", "fireball", "flyby", "saturn", "jwst", "moon", "eclipse", "epic", "wasp39")):
        return "nasa_jpl_gsfc"
    return "scientific_archives"


def infer_cadence(source: str, key: str) -> str:
    if source == "local":
        return "local_live"
    if source in ("visual", "reference", "archive"):
        return "static_archive"
    if key in ("yield_curve", "kev_radar", "release_radar", "earth_rotation", "exoplanet_atlas"):
        return "daily"
    if key in ("weather", "air_quality", "coastal", "river_gauge", "wave_watch", "grid_pulse", "sounding_desk"):
        return "hourly"
    return "realtime"


def infer_tier(key: str, source: str, family: str) -> str:
    if key in FLAGSHIP_RANK:
        return "flagship"
    if source in ("visual", "reference"):
        return "utility"
    if source == "archive" and family in ("records", "world", "calendar", "sections", "spectra"):
        return "archive_deep"
    return "standard"


def parse_catalog(src_path: Path):
    src = src_path.read_text(encoding="utf-8")
    topics_block = src.split("topics! {")[1].split("\n}")[0]
    topics = re.findall(r"(\w+)\s*=>\s*\"([^\"]+)\"", topics_block)

    colls_block = src.split("collections! {")[1].split("\n}")[0]
    colls = re.findall(
        r"(\w+)\s*=>\s*\"([^\"]+)\",\s*\[([^\]]+)\],\s*(\w+),\s*\"([^\"]+)\"",
        colls_block,
    )

    chans_block = src.split("channels! {")[1].split("\n}\n")[0]
    pattern = re.compile(
        r"^\s+(\w+)(?:\(([^)]+)\))?\s*=>\s*\"([^\"]+)\",\s*\"([^\"]+)\",\s*\"([^\"]+)\",\s*"
        r"\[([^\]]+)\],\s*(\w+),\s*(graphic\([^)]+\)|\w+),\s*\"([^\"]+)\",\s*\"([^\"]+)\";",
        re.M,
    )
    channels = []
    for m in pattern.finditer(chans_block):
        ident, binding, key, title, short, coll_list, source, _size, aliases, desc = m.groups()
        binding = binding or ""
        family = binding.split("=>")[1].split("::")[0].strip() if "=>" in binding else ("custom_obs" if binding else "core")
        collections = [c.strip() for c in coll_list.split(",") if c.strip()]
        channels.append({
            "ident": ident,
            "key": key,
            "title": title,
            "short": short,
            "collections": collections,
            "source": source.lower(),
            "family": family,
            "aliases": aliases,
            "description": desc,
        })
    return topics, colls, channels


def write_manifests(cc_path: Path, out_dir: Path) -> None:
    topics, colls, channels = parse_catalog(cc_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "channels").mkdir(parents=True, exist_ok=True)

    # domains.toml
    lines = ["# Canonical logical UI domains in editorial order.\n"]
    for did, label, short, order, desc in DOMAINS:
        lines.append(
            f'[[domains]]\nid = "{did}"\nlabel = "{escape_toml(label)}"\n'
            f'short = "{short}"\norder = {order}\ndescription = "{escape_toml(desc)}"\n'
        )
    (out_dir / "domains.toml").write_text("\n".join(lines), encoding="utf-8")

    # topics.toml
    tlines = ["# Canonical topics mapped to primary domains in editorial order.\n"]
    for idx, (ident, label) in enumerate(topics, start=1):
        domain, _ = TOPIC_DOMAIN[ident]
        tlines.append(
            f'[[topics]]\nid = "{to_snake(ident)}"\nrust_ident = "{ident}"\n'
            f'label = "{escape_toml(label)}"\ndomain = "{domain}"\norder = {idx}\n'
        )
    (out_dir / "topics.toml").write_text("\n".join(tlines), encoding="utf-8")

    # Map collection rust_ident -> primary topic -> domain
    coll_domain: dict[str, str] = {}
    clines = ["# Canonical channel collections with parent topic paths and lead channels.\n"]
    chan_ident_to_key = {c["ident"]: c["key"] for c in channels}
    for idx, (ident, label, parents_raw, lead_ident, aliases) in enumerate(colls, start=1):
        parents = [p.strip() for p in parents_raw.split(",") if p.strip()]
        coll_domain[ident] = TOPIC_DOMAIN[parents[0]][0]
        parents_toml = ", ".join(f'"{to_snake(p)}"' for p in parents)
        clines.append(
            f'[[collections]]\nid = "{to_snake(ident)}"\nrust_ident = "{ident}"\n'
            f'label = "{escape_toml(label)}"\nparents = [{parents_toml}]\n'
            f'lead = "{chan_ident_to_key[lead_ident]}"\norder = {idx}\n'
            f'aliases = "{escape_toml(aliases)}"\n'
        )
    (out_dir / "collections.toml").write_text("\n".join(clines), encoding="utf-8")

    # providers.toml
    plines = ["# Authoritative upstream data providers, licenses, and commercial-use guidance.\n"]
    for pid, name, url, lic, attr, comm, ctier, cnote in PROVIDERS:
        plines.append(
            f'[[providers]]\nid = "{pid}"\nname = "{escape_toml(name)}"\n'
            f'url = "{escape_toml(url)}"\nlicense = "{escape_toml(lic)}"\n'
            f'attribution = "{escape_toml(attr)}"\ncommercial_ok = {"true" if comm else "false"}\n'
            f'commercial_tier = "{ctier}"\ncommercial_note = "{escape_toml(cnote)}"\n'
        )
    (out_dir / "providers.toml").write_text("\n".join(plines), encoding="utf-8")

    # channels/<domain>.toml
    by_domain: dict[str, list[dict]] = {d[0]: [] for d in DOMAINS}
    rank_counters: dict[str, int] = {d[0]: 200 for d in DOMAINS}
    for ch in channels:
        key = ch["key"]
        if key in FLAGSHIP_RANK:
            dom, rank = FLAGSHIP_RANK[key]
        else:
            dom = coll_domain[ch["collections"][0]]
            rank_counters[dom] += 10
            rank = rank_counters[dom]
        tier = infer_tier(key, ch["source"], ch["family"])
        provider = infer_provider(key, ch["source"], ch["family"], ch["aliases"], ch["description"])
        mapped = key in MAPPED_KEYS or ch["family"] in ("world", "records", "calendar", "sections", "spectra")
        entry = {
            **ch,
            "domain": dom,
            "tier": tier,
            "rank": rank,
            "cadence": infer_cadence(ch["source"], key),
            "mapped": mapped,
            "requires_key": key in REQUIRES_KEY,
            "provider": provider,
        }
        by_domain[dom].append(entry)

    for dom, items in by_domain.items():
        items.sort(key=lambda c: (c["rank"], c["title"]))
        dlines = [f"# WorldData channels for domain: {dom}\n"]
        for c in items:
            colls_toml = ", ".join(f'"{to_snake(x)}"' for x in c["collections"])
            dlines.append(
                f'[[channels]]\n'
                f'key = "{c["key"]}"\n'
                f'rust_ident = "{c["ident"]}"\n'
                f'title = "{escape_toml(c["title"])}"\n'
                f'short = "{escape_toml(c["short"])}"\n'
                f'domain = "{c["domain"]}"\n'
                f'collections = [{colls_toml}]\n'
                f'source = "{c["source"]}"\n'
                f'tier = "{c["tier"]}"\n'
                f'rank = {c["rank"]}\n'
                f'cadence = "{c["cadence"]}"\n'
                f'mapped = {"true" if c["mapped"] else "false"}\n'
                f'requires_key = {"true" if c["requires_key"] else "false"}\n'
                f'provider = "{c["provider"]}"\n'
                f'aliases = "{escape_toml(c["aliases"])}"\n'
                f'description = "{escape_toml(c["description"])}"\n'
            )
        (out_dir / "channels" / f"{dom}.toml").write_text("\n".join(dlines), encoding="utf-8")

    print(f"Exported {len(DOMAINS)} domains, {len(topics)} topics, {len(colls)} collections, "
          f"{len(PROVIDERS)} providers, {len(channels)} channels to {out_dir}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cybercenter", type=Path, default=DEFAULT_CC)
    parser.add_argument("--out", type=Path, default=ROOT / "manifest")
    args = parser.parse_args()
    write_manifests(args.cybercenter, args.out)


if __name__ == "__main__":
    main()
