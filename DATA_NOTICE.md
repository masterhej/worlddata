# WorldData Third-Party Data Sources & Attribution Notice

WorldData source code and catalog manifests are dual-licensed under **MIT OR Apache-2.0**.
Third-party upstream feeds and embedded scientific/economic datasets retain their own
licenses and attributions listed below. This file is generated automatically from
`manifest/providers.toml` by `tools/validate_catalog.py`.

| Provider | Channels | Upstream License | Commercial Status | URL |
| --- | ---: | --- | :---: | --- |
| adsb.lol & OpenSky Network | 1 | ODbL / OpenSky Non-Commercial Terms | **Commercial API Plan Required** | https://api.adsb.lol/ |
| WorldData / Procedural Built-In Visualizers & Reference | 12 | MIT OR Apache-2.0 | Open (Commercial OK) | https://cyberfracture.com |
| CelesTrak NORAD GP Orbital Elements | 1 | Public Orbital Elements / Provider Terms | Open (Commercial OK) | https://celestrak.org/ |
| Eurostat Official European Statistics | 12 | CC BY 4.0 / Eurostat Reuse Notice | Open (Commercial OK) | https://ec.europa.eu/eurostat |
| Fintraffic Digitraffic, Kystverket & NOAA MarineCadastre | 2 | CC BY 4.0 / Public Domain | Open (Commercial OK) | https://www.digitraffic.fi/ |
| Local Host OS, Audio, Network & Ephemeris Computation | 16 | MIT OR Apache-2.0 (Local Computation) | Open (Commercial OK) | https://cyberfracture.com |
| mempool.space Bitcoin Network Telemetry | 1 | Open API / Provider Terms | Open (Commercial OK) | https://mempool.space/ |
| MET Norway Locationforecast 2.0 | 1 | CC BY 4.0 / NLOD 2.0 | Open (Commercial OK) | https://api.met.no/weatherapi/locationforecast/2.0/documentation |
| Composite Global Feeds (CelesTrak, ADS-B, NetAPI, Natural Earth) | 1 | Public Domain / CC BY 4.0 / Provider Terms | **Commercial API Plan Required** | https://cyberfracture.com |
| NASA / JPL / GSFC / PDS Open Science Archives | 20 | U.S. Government Public Domain / Open Science | Open (Commercial OK) | https://api.nasa.gov/ |
| NESO Carbon Intensity, Energinet & U.S. EIA | 5 | CC BY 4.0 / Public Domain | Open (Commercial OK) | https://carbonintensity.org.uk/ |
| NetAPI, SANS ISC, abuse.ch, CISA KEV & FIRST EPSS | 3 | CC BY 4.0 / Public Domain / Open Feeds | Open (Commercial OK) | https://netapi.com/compromised-ips/ |
| NOAA CO-OPS, NDBC & USGS Water Services | 6 | U.S. Government Public Domain | Open (Commercial OK) | https://tidesandcurrents.noaa.gov/ |
| NOAA NHC, NASA EONET, GDACS & IEM NEXRAD | 1 | U.S. Government Public Domain / Open | Open (Commercial OK) | https://mesonet.agron.iastate.edu/ogc/ |
| NOAA Space Weather Prediction Center | 5 | U.S. Government Public Domain | Open (Commercial OK) | https://www.swpc.noaa.gov/ |
| Open-Meteo & CAMS ENSEMBLE | 2 | CC BY 4.0 (Data) / Non-Commercial Free API | **Commercial API Plan Required** | https://open-meteo.com/ |
| RainViewer & NOAA National Hurricane Center | 1 | Provider Terms / NOAA Public Domain | **Commercial API Plan Required** | https://www.rainviewer.com/ |
| RDAP Registries, DNS, NTP & Certificate Transparency Logs | 4 | Public Protocol Data | Open (Commercial OK) | https://crt.sh/ |
| RIPE NCC RIPEstat, Georgia Tech IODA, Tor & OONI | 3 | Open Internet Measurement Data | Open (Commercial OK) | https://stat.ripe.net/ |
| NOAA NCEI, WGMS, USGS, FAOSTAT, GWOSC, NIST & Open Science Archives | 74 | Public Domain / CC BY 4.0 / Open Science | Open (Commercial OK) | https://www.ncei.noaa.gov/ |
| Public Service Status Pages & GitHub Releases | 2 | Public Status / Atom Feeds | Open (Commercial OK) | https://www.githubstatus.com/ |
| U.S. Department of the Treasury | 1 | U.S. Government Public Domain | Open (Commercial OK) | https://home.treasury.gov/ |
| User-Configured Endpoint Probe | 1 | MIT OR Apache-2.0 (User Target) | Open (Commercial OK) | https://cyberfracture.com |
| USGS Earthquake Hazards, INTERMAGNET, NOAA & PB2002 | 5 | U.S. Government Public Domain / Academic | Open (Commercial OK) | https://earthquake.usgs.gov/ |
| World Bank World Development Indicators & Pink Sheet | 31 | CC BY 4.0 | Open (Commercial OK) | https://data.worldbank.org/ |
| Yahoo Finance & Finnhub | 1 | Non-Commercial Free Tier / Provider Terms | **Non-Commercial Free API** | https://finnhub.io/ |

## Detailed Attributions & Commercial Guidance

- **adsb.lol & OpenSky Network** (`adsb_opensky`): Live ADS-B transponder state vectors via adsb.lol and optional OpenSky Network — *ODbL / OpenSky Non-Commercial Terms* (https://api.adsb.lol/)
  - Commercial guidance (`commercial_api_plan`): OpenSky free API is strictly non-commercial/research; adsb.lol uses ODbL — use a commercial ADS-B feed or commercial agreement for paid builds
- **WorldData / Procedural Built-In Visualizers & Reference** (`builtin_visual`): Built-in procedural visualizers, terminal tools and offline reference documentation — *MIT OR Apache-2.0* (https://cyberfracture.com)
  - Commercial guidance (`open`): First-party MIT OR Apache-2.0 procedural visuals and documentation
- **CelesTrak NORAD GP Orbital Elements** (`celestrak`): Orbital elements via CelesTrak propagated locally with SGP4 — *Public Orbital Elements / Provider Terms* (https://celestrak.org/)
  - Commercial guidance (`open`): Public GP orbital elements; cache aggressively and respect CelesTrak query-rate policies or Space-Track credentials
- **Eurostat Official European Statistics** (`eurostat`): European economic, demographic, energy, housing and transport statistics via Eurostat — *CC BY 4.0 / Eurostat Reuse Notice* (https://ec.europa.eu/eurostat)
  - Commercial guidance (`open`): CC BY 4.0 official EU statistics; retain Eurostat attribution
- **Fintraffic Digitraffic, Kystverket & NOAA MarineCadastre** (`fintraffic_kystverket`): Maritime AIS vessel tracking via Fintraffic (CC BY 4.0), Kystverket and NOAA MarineCadastre — *CC BY 4.0 / Public Domain* (https://www.digitraffic.fi/)
  - Commercial guidance (`open`): CC BY 4.0 (Fintraffic) and Public Domain (NOAA); retain attribution
- **Local Host OS, Audio, Network & Ephemeris Computation** (`local_system`): Local OS telemetry, PipeWire/PulseAudio scope, LAN sockets, Docker/fleet and SunCalc ephemeris — *MIT OR Apache-2.0 (Local Computation)* (https://cyberfracture.com)
  - Commercial guidance (`open`): 100% local host computation; zero external provider restrictions
- **mempool.space Bitcoin Network Telemetry** (`mempool_space`): Real-time Bitcoin mempool and fee telemetry via mempool.space — *Open API / Provider Terms* (https://mempool.space/)
  - Commercial guidance (`open`): Public mempool.space REST API; respect rate limits or point at a self-hosted mempool instance at commercial scale
- **MET Norway Locationforecast 2.0** (`met_norway`): Global hourly and seven-day weather forecasts from The Norwegian Meteorological Institute (CC BY 4.0 / NLOD 2.0) — *CC BY 4.0 / NLOD 2.0* (https://api.met.no/weatherapi/locationforecast/2.0/documentation)
  - Commercial guidance (`open`): Commercial use explicitly permitted under CC BY 4.0 / NLOD 2.0 with attribution and identifying User-Agent
- **Composite Global Feeds (CelesTrak, ADS-B, NetAPI, Natural Earth)** (`multi_global`): Combines orbital TLEs, ADS-B tracks, NetAPI threat intel (CC BY 4.0) and Natural Earth vectors — *Public Domain / CC BY 4.0 / Provider Terms* (https://cyberfracture.com)
  - Commercial guidance (`commercial_api_plan`): Composite includes ADS-B/CelesTrak feeds; substitute commercial ADS-B/orbital agreements before commercial distribution
- **NASA / JPL / GSFC / PDS Open Science Archives** (`nasa_jpl_gsfc`): NASA EPIC, CNEOS/SBDB, Exoplanet Archive, DSN, MOLA, PDS, Wind/WAVES, AERONET and GSFC — *U.S. Government Public Domain / Open Science* (https://api.nasa.gov/)
  - Commercial guidance (`open`): U.S. Federal Public Domain open science feeds and archives
- **NESO Carbon Intensity, Energinet & U.S. EIA** (`neso_eia_grid`): Regional power grid generation mix and intensity via NESO, Energinet and U.S. EIA — *CC BY 4.0 / Public Domain* (https://carbonintensity.org.uk/)
  - Commercial guidance (`open`): CC BY 4.0 and Public Domain regional grid datasets; retain attribution
- **NetAPI, SANS ISC, abuse.ch, CISA KEV & FIRST EPSS** (`netapi_sans`): NetAPI Compromised IPs (CC BY 4.0), SANS ISC, abuse.ch, CISA KEV and FIRST EPSS — *CC BY 4.0 / Public Domain / Open Feeds* (https://netapi.com/compromised-ips/)
  - Commercial guidance (`open`): CC BY 4.0 and U.S. CISA Public Domain feeds; preserve NetAPI attribution
- **NOAA CO-OPS, NDBC & USGS Water Services** (`noaa_coops_ndbc`): Coastal tide datums, ocean wave buoys, DART tsunameters and USGS river streamgages — *U.S. Government Public Domain* (https://tidesandcurrents.noaa.gov/)
  - Commercial guidance (`open`): U.S. Federal Public Domain data; commercial use permitted
- **NOAA NHC, NASA EONET, GDACS & IEM NEXRAD** (`noaa_nexrad_iem`): Tropical cyclones from NOAA NHC, NASA EONET and GDACS with Public Domain NOAA NEXRAD mosaic via Iowa Environmental Mesonet — *U.S. Government Public Domain / Open* (https://mesonet.agron.iastate.edu/ogc/)
  - Commercial guidance (`open`): Public Domain U.S. NEXRAD radar mosaic and open storm tracks; commercial use permitted with attribution
- **NOAA Space Weather Prediction Center** (`noaa_swpc`): Solar imagery, X-ray flux, geomagnetic Kp, DRAP and auroral oval via NOAA SWPC — *U.S. Government Public Domain* (https://www.swpc.noaa.gov/)
  - Commercial guidance (`open`): U.S. Federal Public Domain data; commercial use permitted with attribution
- **Open-Meteo & CAMS ENSEMBLE** (`open_meteo`): Weather forecasts and CAMS air quality model data via Open-Meteo (CC BY 4.0) — *CC BY 4.0 (Data) / Non-Commercial Free API* (https://open-meteo.com/)
  - Commercial guidance (`commercial_api_plan`): Data is CC BY 4.0, but Open-Meteo's free hosted API is non-commercial; commercial builds default weather to MET Norway (CC BY 4.0) and accept a commercial or self-hosted Open-Meteo URL in Settings
- **RainViewer & NOAA National Hurricane Center** (`rainviewer_nhc`): Doppler radar mosaic via RainViewer; tropical cyclone tracks via NOAA NHC, NASA EONET and GDACS — *Provider Terms / NOAA Public Domain* (https://www.rainviewer.com/)
  - Commercial guidance (`commercial_api_plan`): NOAA NHC tracks are Public Domain, but RainViewer's free radar tile API restricts commercial use; commercial builds default to NOAA/IEM NEXRAD + NHC/EONET/GDACS
- **RDAP Registries, DNS, NTP & Certificate Transparency Logs** (`rdap_dns_ct`): RDAP/DNS/TLS/NTP/CT log lookups, path recon and WHODIS domain intelligence — *Public Protocol Data* (https://crt.sh/)
  - Commercial guidance (`open`): Public internet protocol lookups (RDAP, DNS, NTP, CT logs)
- **RIPE NCC RIPEstat, Georgia Tech IODA, Tor & OONI** (`ripe_ioda_ooni`): BGP routing via RIPEstat, outage telemetry via IODA, Tor metrics and OONI censorship probes — *Open Internet Measurement Data* (https://stat.ripe.net/)
  - Commercial guidance (`open`): Open internet measurement APIs; respect fair-use polling intervals and cite providers
- **NOAA NCEI, WGMS, USGS, FAOSTAT, GWOSC, NIST & Open Science Archives** (`scientific_archives`): Peer-reviewed public geophysical, oceanographic, climate, paleoclimate and physics archives — *Public Domain / CC BY 4.0 / Open Science* (https://www.ncei.noaa.gov/)
  - Commercial guidance (`open`): Open scientific datasets; retain per-dataset citations in DATA_NOTICE.md
- **Public Service Status Pages & GitHub Releases** (`status_releases`): Official Statuspage JSON endpoints (GitHub, Cloudflare, npm, Docker, OpenAI) and public GitHub release Atom feeds — *Public Status / Atom Feeds* (https://www.githubstatus.com/)
  - Commercial guidance (`open`): Public vendor status feeds and GitHub release Atom feeds
- **U.S. Department of the Treasury** (`us_treasury`): Daily Treasury par yield curve rates XML feed — *U.S. Government Public Domain* (https://home.treasury.gov/)
  - Commercial guidance (`open`): U.S. Federal Public Domain data; commercial use permitted
- **User-Configured Endpoint Probe** (`user_probe`): User-configured HTTP/TCP/TLS health probes targeting endpoints chosen by the operator — *MIT OR Apache-2.0 (User Target)* (https://cyberfracture.com)
  - Commercial guidance (`open`): Operator-supplied endpoints; no third-party data redistribution
- **USGS Earthquake Hazards, INTERMAGNET, NOAA & PB2002** (`usgs_smithsonian`): Real-time earthquakes via USGS, geomagnetic observatories, volcanic advisories and PB2002 plate boundaries — *U.S. Government Public Domain / Academic* (https://earthquake.usgs.gov/)
  - Commercial guidance (`open`): USGS public domain feeds and open scientific data; retain attribution
- **World Bank World Development Indicators & Pink Sheet** (`world_bank_wdi`): World Bank WDI indicators and commodity price benchmarks (CC BY 4.0) with Natural Earth 1:50m — *CC BY 4.0* (https://data.worldbank.org/)
  - Commercial guidance (`open`): CC BY 4.0 open economic indicators; retain World Bank attribution
- **Yahoo Finance & Finnhub** (`yahoo_finnhub`): Delayed market quotes via Yahoo Finance and optional Finnhub API token — *Non-Commercial Free Tier / Provider Terms* (https://finnhub.io/)
  - Commercial guidance (`non_commercial_free_api`): Unofficial Yahoo Finance endpoints and Finnhub free tier are non-commercial; require a paid market-data license or user-supplied commercial API key
