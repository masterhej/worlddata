"""Fourth observation edition ('pulse'): climate benchmarks, ocean chemistry, Europe, and US business dynamics."""

from civic import WEB

EU = "Eurostat / European Union. Selected series and adapted dates. Eurostat bears no responsibility for these changes."
FLAGS = "A break or withheld value leaves a gap. e estimated, p provisional, i imputed."


def euro(table, detail, shape="Signal", *extra_urls):
    return (
        shape,
        EU,
        detail + " " + FLAGS,
        WEB + table + "/default/table?lang=en",
        *extra_urls,
    )


TEMP_NOTE = (
    "Independent global and hemispheric surface temperature anomaly benchmarks kept on "
    "their published baselines without rebasing: HadCRUT 5.2.0.0 uses 1961-1990 (1850-2025, "
    "with 2.5% and 97.5% confidence limits on a shared deg C scale), NOAA GlobalTemp v6.1 "
    "uses 1901-2000 (1850-2025), and NASA GISTEMP v4 uses 1951-1980 (1880-2025, annual J-D "
    "with DJF and JJA seasonal anomalies on a shared deg C scale). Incomplete 2026 values "
    "are excluded; baseline offsets must be accounted for before comparing levels across agencies."
)
AGGI_NOTE = (
    "Global radiative forcing (W/m2) relative to 1750 from well-mixed long-lived greenhouse "
    "gases (1979-2025). Radiative forcing is distinct from annual emissions and from "
    "atmospheric concentrations. Individual gas forcings (CO2, CH4, N2O, CFCs, HCFCs, HFCs) "
    "share one W/m2 scale; summary metrics (total forcing, CO2-eq ppm, AGGI 1990=1, YoY %) "
    "use independent scales."
)
SEA_ICE_NOTE = (
    "Monthly Arctic and Antarctic sea ice extent and area (million km2, 1979-01 to 2025-12, "
    "incomplete 2026 excluded) share one scale. Extent counts ocean grid cells with at least "
    "15% ice concentration; area weights each cell by its concentration fraction, so extent "
    "exceeds area and neither measures ice thickness or volume. Missing satellite months stay blank."
)
ALOHA_NOTE = (
    "Bottle-sampled surface seawater carbonate chemistry at Station ALOHA (22.75 N, 158.0 W, "
    "1988-2024), indexed by elapsed days since 1988-10-01. pH uses a logarithmic total-hydrogen-ion "
    "scale (a 0.1 unit decrease represents ~26% higher H+ activity). Acidification metrics "
    "(in-situ calculated/measured pH, pCO2, aragonite saturation Omega) and carbon/hydrography "
    "(DIC, TA, temperature, salinity) use independent scales. Missing -999 readings stay blank."
)
RENEWABLE_NOTE = (
    "Share of energy from renewable sources (%, 2004-2024 completed years) on a shared scale "
    "under Renewable Energy Directive accounting. Overall (REN) is not the sum of electricity "
    "(REN_ELC), heating and cooling (REN_HEAT_CL), and transport (REN_TRA), which each use "
    "their own sector denominator."
)
WASTE_NOTE = (
    "Municipal waste generated and treated by operation in kg per capita (1995-2024) on a "
    "shared scale. Treatment operations (material recycling, composting/digestion, incineration "
    "and energy recovery, landfill) need not sum to waste generated due to storage, exports, "
    "moisture loss, and reporting differences."
)
RD_NOTE = (
    "Intramural R&D expenditure (GERD) by sector of performance as % of GDP (1995-2024) on a "
    "shared scale. All sectors (TOTAL) also includes private non-profit alongside business "
    "enterprise (BES), higher education (HES), and government (GOV). Measures spending "
    "intensity, not research output or funding source."
)
BDS_NOTE = (
    "US economy-wide private-sector business dynamics (1978-2023). Firms (enterprise ownership "
    "units) are distinct from establishments (single physical operating locations); one firm "
    "can operate multiple establishments. Counts (firms, establishments, employment, job "
    "creation, job destruction) use independent scales; rates (entry, exit, job creation, job "
    "destruction, net job creation, reallocation %) share one scale and allow negative net job creation."
)


PULSE = {
    "temp_benchmarks": (
        "Signal",
        "Met Office Hadley Centre / CRU (HadCRUT 5.2.0.0, OGL v3.0); NOAA NCEI (GlobalTemp v6.1, Public Domain); NASA GISS (GISTEMP v4, Public Domain).",
        TEMP_NOTE,
        "https://www.metoffice.gov.uk/hadobs/hadcrut5/",
        "https://www.ncei.noaa.gov/access/monitoring/climate-at-a-glance/global/time-series",
        "https://data.giss.nasa.gov/gistemp/",
    ),
    "ghg_forcing": (
        "Signal",
        "NOAA Global Monitoring Laboratory / Annual Greenhouse Gas Index (AGGI), Public Domain.",
        AGGI_NOTE,
        "https://gml.noaa.gov/aggi/aggi.html",
        "https://gml.noaa.gov/aggi/AGGI_Table.csv",
    ),
    "sea_ice_index": (
        "Seasons",
        "NSIDC / NOAA@NSIDC Sea Ice Index v4.0 (G02135), Public Domain.",
        SEA_ICE_NOTE,
        "https://nsidc.org/data/g02135",
        "https://noaadata.apps.nsidc.org/NOAA/G02135/",
    ),
    "ocean_chemistry": (
        "Signal",
        "Hawaii Ocean Time-series (HOT) / Station ALOHA Surface CO2 (22.75 N, 158.0 W), University of Hawaii / NSF, CC BY 4.0.",
        ALOHA_NOTE,
        "https://hahana.soest.hawaii.edu/hot/hotco2/hotco2.html",
        "https://hahana.soest.hawaii.edu/hot/hotco2/HOT_surface_CO2.txt",
    ),
    "renewable_shares": euro(
        "nrg_ind_ren",
        RENEWABLE_NOTE,
        "Signal",
    ),
    "municipal_waste": euro(
        "env_wasmun",
        WASTE_NOTE,
        "Volume",
    ),
    "rd_intensity": euro(
        "rd_e_gerdtot",
        RD_NOTE,
        "Signal",
    ),
    "business_dynamics": (
        "Signal",
        "US Census Bureau / Business Dynamics Statistics (BDS 2023), Public Domain.",
        BDS_NOTE,
        "https://www.census.gov/programs-surveys/bds.html",
        "https://www2.census.gov/programs-surveys/bds/tables/time-series/2023/bds2023.csv",
    ),
}
