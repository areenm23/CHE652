"""Updated inputs (checked December 2026) that replace the workbook values where a
public source exists. Selected with the environment variable CHE652_DATA=2025;
without it the model uses the workbook data in data.py unchanged.

Everything not listed here (component prices, magnet price, wages, distances,
packaging, overhead percentages) is still the workbook's. See DATA_AUDIT.md for
the reasoning and the sources.
"""

# --- Import duty on components and parts -------------------------------------
# The workbook's IMPORT_DUTY_PCT is customs duty + VAT/GST combined (e.g. Chile
# 1.06 x 1.19 = 26.14 %, India 1.075 x 1.18 = 26.85 %, UK = 20 % VAT). VAT/GST is
# reclaimable by a business, so only customs duty is a cost.
# Source: WTO/ITC/UNCTAD World Tariff Profiles 2025, summary table "Non-agricultural
# products", simple average MFN applied duty (data year 2024; Peru 2023).
INPUT_DUTY_PCT = {
    "UK": 2.9, "USA": 3.1, "Germany": 4.1,          # Germany = European Union
    "Saudi Arabia": 5.7, "China": 6.5, "Australia": 2.6, "India": 13.0,
    "Brazil": 12.5, "Kazakhstan": 5.1, "Canada": 2.0, "Chile": 6.0, "Peru": 2.3,
    "Mexico": 6.8, "Indonesia": 7.9, "Japan": 2.4, "South Korea": 6.5,
}

# --- Import duty on a finished MRI machine (HS 9018.13) ----------------------
# Customs duty only (VAT/GST excluded). Where no rate for 9018.13 was found the
# country's non-agricultural average above is used; those are marked "fallback".
MACHINE_DUTY_PCT = {
    "USA": 0.0,         # HTSUS 9018.13.00 "Free" (MFN; ignores 2025-26 extra tariffs)
    "Japan": 0.0,       # Japan Customs tariff 9018.13: Free
    "Mexico": 0.0,      # TIGIE 9018.13.01: "Ex." (exempt); 16 % IVA is VAT
    "UK": 0.0,          # secondary sources; not checked in the UK Global Tariff
    "Germany": 0.0,     # EU, secondary sources; not checked in TARIC
    "India": 8.25,      # BCD 7.5 % + Social Welfare Surcharge 10 % of BCD; IGST excluded
    "Brazil": 0.0,      # applied 0 % under GECEX Res. 272/2021 (capital goods); TEC 7.2 %
    "Chile": 6.0,       # uniform 6 % tariff (WTO profile: ~0 % duty-free lines)
    "China": 6.5, "Saudi Arabia": 5.7, "Australia": 2.6, "Kazakhstan": 5.1,   # fallback
    "Canada": 2.0, "Peru": 2.3, "Indonesia": 7.9, "South Korea": 6.5,          # fallback
}

# --- Country risk ------------------------------------------------------------
# OECD Country Risk Classification (Arrangement on Officially Supported Export
# Credits), valid as of 16 October 2026: 0 (lowest) to 7. High-income OECD
# countries are "not reviewed or classified" and are taken as 0.
OECD_RISK_CATEGORY = {
    "UK": 0, "USA": 0, "Germany": 0, "Australia": 0, "Canada": 0, "Chile": 0,
    "Japan": 0, "South Korea": 0,
    "China": 2, "Saudi Arabia": 2,
    "India": 3, "Indonesia": 3, "Mexico": 3, "Peru": 3,
    "Brazil": 4, "Kazakhstan": 5,
}
# ASSUMPTION: each OECD category adds 5 % to the landed price.
RISK_PCT_PER_CATEGORY = 5.0
RISK_UPLIFT = {c: 1 + RISK_PCT_PER_CATEGORY * k / 100 for c, k in OECD_RISK_CATEGORY.items()}

# --- Freight -----------------------------------------------------------------
# Air: Asia-Europe spot rates in Q4 2025 were about $3.1-5.4/kg (Freightos,
# WorldACD, Baltic Air Freight Index) for roughly 9,000 km -> ~$0.0005/kg/km.
AIR_RATE = 0.0005
# Sea: Drewry World Container Index $2,213 per 40 ft container (25 Dec 2025).
# ASSUMPTION: 20 t of cargo per container and an ~18,000 km average route
# -> 2213 / 20000 / 18000 = ~6e-6 $/kg/km.
SEA_RATE = 6.0e-6

# --- Helium ------------------------------------------------------------------
# A conventional 1.5 T magnet holds about 1,500-2,000 L (Philips cites ~1,700 L);
# end users paid about $30-50/L in 2024-25. The workbook has 200 L at $10.4-12.5/L.
HELIUM_LITRES = 1700
HELIUM_PRICE_FACTOR = 3.0   # workbook prices x 3 -> $31-38/L, keeps country spread


def apply(ns: dict) -> None:
    """Overwrite the workbook values in data.py's namespace."""
    ns["IMPORT_DUTY_PCT"] = dict(INPUT_DUTY_PCT)
    ns["MACHINE_DUTY_PCT"] = dict(MACHINE_DUTY_PCT)
    ns["RISK_UPLIFT"] = dict(RISK_UPLIFT)
    ns["AIR_RATE"] = AIR_RATE
    ns["SEA_RATE"] = SEA_RATE
    ns["ASSEMBLY_BOM"] = {**ns["ASSEMBLY_BOM"], "Liquid helium": HELIUM_LITRES}
    for c in ns["COUNTRIES"]:
        p = ns["PRICE"][c].get("Liquid helium")
        if p is not None:
            ns["PRICE"][c]["Liquid helium"] = p * HELIUM_PRICE_FACTOR
