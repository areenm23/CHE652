# Data audit (December 2026)

Each input from the team's workbook (`aup_652.xlsx`, in `data.py`) checked against public sources.
Where a better value exists it is in `data_2025.py`, used with:

```powershell
$env:CHE652_DATA = "2025"; python run_baseline.py     # writes results_2025/
```

Without the variable, everything runs on the workbook data exactly as before (results/ unchanged).

## Verdict per input

| Input | Workbook | Checked value | Verdict | Source |
|---|---|---|---|---|
| **Import duty** | UK 20, Germany 19, China 13, Japan 10, Korea 10, Australia 10, Canada 5, Mexico 16, Peru 18, Indonesia 11, Saudi 20.75, Chile 26.14, India 26.85, Kazakhstan 17.6, Brazil 33.38, USA 0 | Customs duty only: WTO non-agricultural average 2.0–13.0 % for inputs; MRI machines (HS 9018.13) 0 % in USA, Japan, Mexico, UK, EU, Brazil (applied); India 8.25 %; Chile 6 % | **Wrong: duty and VAT mixed.** The workbook numbers are duty + VAT/GST: Chile 1.06 × 1.19 = 26.14 %, India 1.075 × 1.18 = 26.85 %, Saudi 1.05 × 1.15 = 20.75 %; UK 20, Germany 19, China 13, Japan/Korea 10, Australia 10, Canada 5, Mexico 16, Indonesia 11 are just the VAT/GST rates. Businesses reclaim VAT, so it is not a cost. | WTO World Tariff Profiles 2025 (2024 data); HTSUS; Japan Customs; Mexican TIGIE; Indian tariff (BCD + SWS); Brazil GECEX Res. 272/2021 |
| **Country risk** | India 1.00; others 1.07–1.40 | OECD risk category (0–7, valid 16 Oct 2026): India 3, Indonesia 3, Mexico 3, Peru 3, China 2, Saudi 2, Brazil 4, Kazakhstan 5, high-income OECD 0 | **Inconsistent.** India 1.00 although OECD rates it 3; USA (1.25) and Chile (1.29) high although OECD rates them 0. Replaced by 1 + 5 % × category (the 5 % per step is our assumption; 3 % and 8 % tested). | OECD Country Risk Classification |
| **Air freight** | $0.0035/kg/km (~$28/kg UK→India) | ~$0.0005/kg/km | **About 7× too high.** Asia–Europe spot rates Q4 2025 were $3.1–5.4/kg over ~9,000 km. | Freightos, WorldACD, Baltic Air Freight Index (Dec 2025) |
| **Sea freight** | $1.55e-6/kg/km | ~$6e-6/kg/km | **About 4× too low.** Drewry WCI $2,213 per 40 ft container (25 Dec 2025); 20 t per box and ~18,000 km assumed. | Drewry World Container Index |
| **Helium volume** | 200 L per machine | ~1,700 L | **Far too low.** A conventional 1.5 T magnet holds 1,500–2,000 L (Philips cites ~1,700 L); sealed low-helium designs use under 10 L. | Philips; industry reports |
| **Helium price** | $10.4–12.5/L | ~$30–50/L | **About 3× too low.** Workbook prices × 3 used ($31–38/L). | Block Imaging, industry reports 2024–25 |
| **Magnet price** | $42k–65k | not found | **Unverifiable, probably far too low.** No public price for the magnet alone; a complete new 1.5 T scanner sells for about $1–2M and the magnet is its most expensive part. Kept. | Price guides (Block Imaging, Radiopaedia) |
| **Niobium** | $720–774/kg | Nb metal ~$78/kg; ferroniobium ~$26/kg | **Unclear.** 10× the metal price, but MRI magnets use NbTi superconducting wire, which costs far more per kg. The workbook doesn't say which. Kept. | USGS MCS 2026; metal.com |
| Wages | e.g. India $0.80–10/h, Germany $12.8–45/h | not checked | Plausible order of magnitude; no consistent source found per skill level. Kept. | — |
| Component prices | 42 items × 16 countries | not checkable | No public country-level prices for most items. Note: China is cheapest for all 40 items and India is 2–31 % dearer on every one, which looks constructed rather than quoted. Kept. | — |
| Distances, packaging, overhead % | — | not checked | Kept. | — |

## What the updated data changes (India market)

| | Workbook data | Updated data |
|---|---|---|
| Best plan | all India | assemble and make parts in India; components from India (46 lines) and China (37), magnet from China by sea |
| Cost per machine | $86,658 | $147,290 (mostly the helium correction: 1,700 L at ~$32/L) |
| Duty | $0 | $5,546 |
| Saving vs cheapest-list-price rule | 14.7 % | 1.2 % |
| Assembly forced elsewhere | Indonesia +20.2 % (best alternative of 15) | Indonesia +3.8 %, China +6.3 %, Mexico +12.8 %, Japan +20.5 % (only these four tried) |
| Other markets (USA, Germany, Japan, Brazil) | assemble in Indonesia (except USA → India) | assemble in **Peru**, parts in Indonesia/Peru, components mostly from China |
| India at higher risk | stays in India | still India up to 8 % per category; at 8 % the magnet comes from Japan and India supplies only 6 lines |

Details: `results_2025/baseline`, `results_2025/rule_of_thumb`, `results_2025/key_scenarios.txt`.

## What this means

- The workbook's two biggest errors (VAT counted as duty; India's zero risk) both favoured India.
  Corrected, India still wins for the Indian market, but narrowly, and no longer by buying everything in India.
- The old headline "optimisation saves 14.7 %" was mostly an artefact of the inflated duty.
- Absolute costs are still not realistic: a real scanner costs $1–2M, and the magnet price, which
  dominates, could not be verified. Treat the costs as relative, not as a price estimate.
- All scenario sweeps and figures have been rerun on the corrected data (`results_2025/`), and the
  report in `report/` now uses it.
