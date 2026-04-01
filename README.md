# Steel Beam-to-Column Moment Connection Designer

A Streamlit prototype for steel beam-to-column moment connection screening using either **LRFD** or **ASD**.

## Included features
- LRFD and ASD design modes
- Non-seismic and Seismic SMF design tracks
- Dynamic beam and column section selection
- Upload your own AISC shapes database in Excel or CSV format
- Connection options:
  - Welded flange + bolted web
  - Bolted end plate
  - WUF-W seismic screening
- Beam flexural basis checks
- Beam flange compactness screening
- Bolt, weld, panel-zone, and strong-column / weak-beam screening
- Excel export of results

## Important note
This package is intended as a **screening and educational design aid**.  
For final design, especially for **Seismic SMF**, detailed compliance with the applicable AISC provisions is still required.

## Files included
- `app.py` - main Streamlit app
- `requirements.txt` - required Python packages
- `sample_aisc_shapes.csv` - sample shapes database format
- `README.md` - quick guide

## How to run locally
1. Extract the ZIP file.
2. Open a terminal in the project folder.
3. Install dependencies:

```bash
pip install -r requirements.txt
```

4. Launch the app:

```bash
streamlit run app.py
```

## Suggested next upgrades
- Full AISC 358 prequalified connection checks
- Detailed prying action and T-stub checks
- Continuity plate and doubler plate design
- Direct ETABS / STAAD force import
- Connection sketches and report generator