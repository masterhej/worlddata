"""Fifth observation edition ('currents'): European energy prices, European air transport, and global methane & nitrous oxide."""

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


ENERGY_PRICES_NOTE = (
    "Eurostat half-yearly retail energy prices in EUR/kWh (completed semesters through "
    "2025-S2; partial 2026-S1 excluded) on a shared EUR/kWh scale. Combines household "
    "electricity (band DC, 2,500-4,999 kWh/yr, nrg_pc_204), household natural gas "
    "(band D2, 20-199 GJ/yr, nrg_pc_202), and non-household electricity (band IC, "
    "500-1,999 MWh/yr, nrg_pc_205), each with all taxes and levies included (I_TAX) "
    "and excluding taxes and levies (X_TAX). Prices are nominal EUR/kWh, not "
    "inflation-adjusted or PPP-converted, and reflect exchange-rate conversion for "
    "non-euro area countries. Selected consumption bands represent mid-tier tariffs "
    "rather than economy-wide averages; EU (EU27_2020) and EA (Euro area) are "
    "Eurostat aggregates."
)
AIR_TRANSPORT_NOTE = (
    "Eurostat quarterly commercial air passengers carried (avia_paoc, completed "
    "quarters through 2025-Q4; 2026 excluded) in thousands of passengers (k pax) on "
    "a shared scale: total carried (TOTAL), scheduled (SCHED), and non-scheduled "
    "(NSCHED). Counts commercial passenger movements (arrivals plus departures, "
    "excluding direct transit), not unique travelers, and national totals can "
    "double-count domestic flights across airports. Scheduled plus non-scheduled "
    "need not equal total where schedule type is unknown (UNK)."
)
METHANE_NITROUS_NOTE = (
    "Global marine boundary layer monthly mean dry-air mole fractions (ppb) from "
    "NOAA GML surface flask networks: methane (CH4, 1983-07 to 2025-12) and nitrous "
    "oxide (N2O, 2001-01 to 2025-12), with incomplete 2026 excluded. Atmospheric "
    "dry-air mole fractions (ppb) are distinct from radiative forcing (W/m2) and "
    "from annual emissions (Mt or Mt CO2e). Mean, deseasonalized trend, and 1-sigma "
    "uncertainty use independent scales. Missing sentinel values (<= -9.0, such as "
    "-9.99) remain gaps."
)


CURRENTS = {
    "energy_prices": euro(
        "nrg_pc_204",
        ENERGY_PRICES_NOTE,
        "Signal",
        WEB + "nrg_pc_202/default/table?lang=en",
        WEB + "nrg_pc_205/default/table?lang=en",
    ),
    "air_transport": euro(
        "avia_paoc",
        AIR_TRANSPORT_NOTE,
        "Signal",
    ),
    "methane_nitrous": (
        "Signal",
        "NOAA Global Monitoring Laboratory / Global Marine Boundary Layer Surface Means (CH4 & N2O), Public Domain.",
        METHANE_NITROUS_NOTE,
        "https://gml.noaa.gov/ccgg/trends_ch4/",
        "https://gml.noaa.gov/ccgg/trends_n2o/",
        "https://gml.noaa.gov/webdata/ccgg/trends/ch4/ch4_mm_gl.csv",
        "https://gml.noaa.gov/webdata/ccgg/trends/n2o/n2o_mm_gl.csv",
    ),
}
