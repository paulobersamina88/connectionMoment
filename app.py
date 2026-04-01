import math
from io import BytesIO

import numpy as np
import pandas as pd
import streamlit as st

st.set_page_config(page_title="Steel Beam-Column Moment Connection Designer", layout="wide")

# ============================================================
# Helpers
# ============================================================

def round_sig(x, n=4):
    if x == 0:
        return 0
    try:
        return round(float(x), n)
    except Exception:
        return x

def first_existing(df: pd.DataFrame, candidates, default=None):
    cols = {c.lower(): c for c in df.columns}
    for c in candidates:
        if c.lower() in cols:
            return cols[c.lower()]
    return default

def infer_shapes_columns(df: pd.DataFrame):
    shape_col = first_existing(df, ["AISC_Manual_Label", "Shape", "EDI_Std_Nomenclature", "Section", "Name"])
    type_col = first_existing(df, ["Type", "ShapeType"])
    d_col = first_existing(df, ["d", "D"])
    bf_col = first_existing(df, ["bf", "Bf"])
    tw_col = first_existing(df, ["tw", "Tw"])
    tf_col = first_existing(df, ["tf", "Tf"])
    zx_col = first_existing(df, ["Zx", "ZX"])
    sx_col = first_existing(df, ["Sx", "SX"])
    ix_col = first_existing(df, ["Ix", "IX"])
    ry_col = first_existing(df, ["ry", "Ry"])
    area_col = first_existing(df, ["A", "Area"])

    return {
        "shape": shape_col,
        "type": type_col,
        "d": d_col,
        "bf": bf_col,
        "tw": tw_col,
        "tf": tf_col,
        "zx": zx_col,
        "sx": sx_col,
        "ix": ix_col,
        "ry": ry_col,
        "area": area_col,
    }

def load_shapes_database(uploaded_file):
    if uploaded_file is None:
        return None, None

    name = uploaded_file.name.lower()
    if name.endswith(".csv"):
        df = pd.read_csv(uploaded_file)
    else:
        df = pd.read_excel(uploaded_file)

    mapping = infer_shapes_columns(df)
    req = ["shape", "d", "bf", "tw", "tf"]
    missing = [k for k in req if mapping.get(k) is None]
    if missing:
        raise ValueError(
            "Could not identify required columns from the uploaded shapes file. "
            f"Missing inferred fields: {missing}."
        )

    work = df.copy()
    work = work.rename(columns={mapping[k]: k for k in mapping if mapping[k] is not None})

    for c in ["d", "bf", "tw", "tf", "zx", "sx", "ix", "ry", "area"]:
        if c in work.columns:
            work[c] = pd.to_numeric(work[c], errors="coerce")

    if "type" not in work.columns:
        work["type"] = work["shape"].astype(str).str.extract(r"^([A-Z]+)", expand=False).fillna("UNKNOWN")

    work = work.dropna(subset=["shape", "d", "bf", "tw", "tf"]).copy()
    work["shape"] = work["shape"].astype(str)
    work["type"] = work["type"].astype(str)
    return work, mapping

def default_shapes_db():
    data = [
        ["W18X35", "W", 18.2, 6.0, 0.300, 0.425, 75.0, 82.0, 510.0, 1.40, 10.3],
        ["W21X50", "W", 20.7, 6.54, 0.380, 0.615, 111.0, 102.0, 1060.0, 1.58, 14.7],
        ["W24X62", "W", 23.7, 7.09, 0.430, 0.590, 144.0, 122.0, 1450.0, 1.67, 18.2],
        ["W27X84", "W", 26.7, 10.0, 0.460, 0.670, 207.0, 169.0, 2260.0, 2.10, 24.7],
        ["W30X99", "W", 29.7, 10.5, 0.520, 0.760, 269.0, 210.0, 3120.0, 2.25, 29.1],
        ["W33X130", "W", 32.9, 11.5, 0.580, 0.900, 365.0, 287.0, 4740.0, 2.60, 38.2],
        ["W36X150", "W", 35.7, 12.2, 0.650, 0.940, 444.0, 341.0, 6100.0, 2.75, 44.1],
        ["W14X90", "W", 14.0, 14.5, 0.440, 0.710, 169.0, 181.0, 1270.0, 3.38, 26.5],
        ["W14X120", "W", 14.2, 14.7, 0.590, 0.940, 236.0, 241.0, 1710.0, 3.26, 35.3],
        ["W14X176", "W", 15.0, 16.7, 0.790, 1.260, 371.0, 383.0, 2880.0, 3.69, 51.8],
        ["W14X211", "W", 15.3, 16.9, 0.890, 1.410, 450.0, 455.0, 3470.0, 3.71, 62.1],
    ]
    cols = ["shape", "type", "d", "bf", "tw", "tf", "zx", "sx", "ix", "ry", "area"]
    return pd.DataFrame(data, columns=cols)

def get_shape_row(df, shape):
    row = df.loc[df["shape"] == shape]
    if row.empty:
        return None
    return row.iloc[0]

def check_beam_flange_compactness(bf, tf, fy):
    lamb = bf / (2 * tf)
    lamb_p = 0.38 * math.sqrt(29000 / fy)
    return lamb, lamb_p, lamb <= lamb_p

def probable_moment(zx, fy, ry=1.1):
    if pd.isna(zx):
        return None
    return ry * fy * zx  # kip-in

def plastic_moment(zx, fy):
    if pd.isna(zx):
        return None
    return fy * zx  # kip-in

def bolt_shear_nominal(n_bolts, bolt_dia, fub, threads_excluded=True):
    ab = math.pi * bolt_dia**2 / 4.0
    rn_per_bolt = 0.62 * fub * ab if threads_excluded else 0.48 * fub * ab
    return n_bolts * rn_per_bolt

def plate_flexural_nominal(plate_width, plate_thk, fy):
    zp = plate_width * plate_thk**2 / 4.0
    return fy * zp

def weld_strength_per_inch(fexx, weld_size):
    throat = 0.707 * weld_size
    return 0.60 * fexx * throat

def panel_zone_shear_nominal(dc, twc, fyc):
    return 0.6 * fyc * dc * twc

def demand_summary(mu_kipft, vu_kip, col_depth, connection_ecc=0.0):
    mu_kipin = mu_kipft * 12.0
    v_face = vu_kip
    t_face = mu_kipin / max(col_depth / 2.0 + connection_ecc, 1e-6)
    return mu_kipin, v_face, t_face

def strength_result(nominal, method, phi, omega):
    if method == "LRFD":
        return phi * nominal
    return nominal / omega

def connection_design(inputs, beam, column):
    method = inputs["method"]
    design_case = inputs["design_case"]
    connection_family = inputs["connection_family"]

    fy_beam = inputs["fy_beam"]
    fy_col = inputs["fy_col"]
    fexx = inputs["fexx"]
    bolt_fu = inputs["bolt_fu"]

    mu_kipft = inputs["mu_kipft"]
    vu_kip = inputs["vu_kip"]

    mu_kipin, v_face, pz_demand = demand_summary(mu_kipft, vu_kip, column["d"], inputs["connection_ecc"])

    results = []

    mp = plastic_moment(beam.get("zx", np.nan), fy_beam)
    mpr = probable_moment(beam.get("zx", np.nan), fy_beam, inputs["ry"])
    flex_basis = mpr if design_case == "Seismic SMF" else mp
    flex_basis_name = "Probable beam moment Mpr" if design_case == "Seismic SMF" else "Plastic beam moment Mp"
    if flex_basis is not None:
        results.append({
            "Check": flex_basis_name,
            "Demand": mu_kipin,
            "Available": flex_basis if method == "ASD" else 0.9 * flex_basis,
            "Units": "kip-in",
            "Status": "OK" if mu_kipin <= (flex_basis if method == "ASD" else 0.9 * flex_basis) else "NG",
            "Notes": "Uses beam Zx from selected section; seismic option uses RyFyZx basis.",
        })

    lamb, lamb_p, compact_ok = check_beam_flange_compactness(beam["bf"], beam["tf"], fy_beam)
    results.append({
        "Check": "Beam flange compactness",
        "Demand": lamb,
        "Available": lamb_p,
        "Units": "-",
        "Status": "OK" if compact_ok else "NG",
        "Notes": "Compactness gate, especially important for seismic moment connections.",
    })

    if connection_family == "Welded flange + bolted web":
        flange_force = mu_kipin / max(beam["d"] - beam["tf"], 1e-6)
        weld_len = beam["bf"]
        weld_cap = 2.0 * weld_strength_per_inch(fexx, inputs["flange_weld_size"]) * weld_len
        weld_available = strength_result(weld_cap, method, phi=0.75, omega=2.0)
        results.append({
            "Check": "Flange weld strength",
            "Demand": flange_force,
            "Available": weld_available,
            "Units": "kip",
            "Status": "OK" if flange_force <= weld_available else "NG",
            "Notes": "Simplified effective weld screening.",
        })

        bolt_nom = bolt_shear_nominal(inputs["web_bolt_n"], inputs["bolt_dia"], bolt_fu, inputs["threads_excluded"])
        bolt_available = strength_result(bolt_nom, method, phi=0.75, omega=2.0)
        results.append({
            "Check": "Web bolt shear group",
            "Demand": v_face,
            "Available": bolt_available,
            "Units": "kip",
            "Status": "OK" if v_face <= bolt_available else "NG",
            "Notes": "Simplified bolt-group shear check.",
        })

    elif connection_family == "Bolted end plate":
        flange_force = mu_kipin / max(beam["d"] - beam["tf"], 1e-6)
        tension_bolts = max(2, inputs["ep_tension_bolts"])
        bolt_nom = bolt_shear_nominal(tension_bolts, inputs["bolt_dia"], bolt_fu, inputs["threads_excluded"])
        bolt_available = strength_result(bolt_nom, method, phi=0.75, omega=2.0)
        results.append({
            "Check": "End-plate tension bolt group",
            "Demand": flange_force,
            "Available": bolt_available,
            "Units": "kip",
            "Status": "OK" if flange_force <= bolt_available else "NG",
            "Notes": "Proxy for tension-side bolt force check.",
        })

        ep_mn = plate_flexural_nominal(inputs["ep_width"], inputs["ep_thk"], fy_beam)
        ep_avail = strength_result(ep_mn, method, phi=0.9, omega=1.67)
        results.append({
            "Check": "End-plate flexure",
            "Demand": mu_kipin,
            "Available": ep_avail,
            "Units": "kip-in",
            "Status": "OK" if mu_kipin <= ep_avail else "NG",
            "Notes": "Simplified end-plate flexural capacity; detailed prying/T-stub checks still required.",
        })

    elif connection_family == "WUF-W seismic":
        flange_force = mu_kipin / max(beam["d"] - beam["tf"], 1e-6)
        weld_len = beam["bf"]
        weld_cap = 2.0 * weld_strength_per_inch(fexx, inputs["flange_weld_size"]) * weld_len
        weld_available = strength_result(weld_cap, method, phi=0.75, omega=2.0)
        results.append({
            "Check": "WUF-W flange weld strength",
            "Demand": flange_force,
            "Available": weld_available,
            "Units": "kip",
            "Status": "OK" if flange_force <= weld_available else "NG",
            "Notes": "Screening only. Final design must satisfy detailed AISC 341 / 358 requirements.",
        })

        web_weld_cap = 2.0 * weld_strength_per_inch(fexx, inputs["web_weld_size"]) * (beam["d"] - 2 * beam["tf"])
        web_weld_available = strength_result(web_weld_cap, method, phi=0.75, omega=2.0)
        results.append({
            "Check": "WUF-W web weld shear",
            "Demand": v_face,
            "Available": web_weld_available,
            "Units": "kip",
            "Status": "OK" if v_face <= web_weld_available else "NG",
            "Notes": "Simplified web-weld shear screening.",
        })

    pz_nom = panel_zone_shear_nominal(column["d"], column["tw"], fy_col)
    pz_available = strength_result(pz_nom, method, phi=0.9, omega=1.5)
    results.append({
        "Check": "Column panel zone shear",
        "Demand": pz_demand,
        "Available": pz_available,
        "Units": "kip",
        "Status": "OK" if pz_demand <= pz_available else "NG",
        "Notes": "Approximate panel-zone screening using column web thickness and overall depth.",
    })

    if not pd.isna(column.get("zx", np.nan)) and not pd.isna(beam.get("zx", np.nan)):
        col_m = 2.0 * probable_moment(column["zx"], fy_col, inputs["ry"])
        beam_m = probable_moment(beam["zx"], fy_beam, inputs["ry"])
        ratio = col_m / max(beam_m, 1e-6)
        limit = 1.0 if design_case == "Non-seismic" else 1.2
        results.append({
            "Check": "Strong-column / weak-beam ratio",
            "Demand": limit,
            "Available": ratio,
            "Units": "-",
            "Status": "OK" if ratio >= limit else "NG",
            "Notes": "Seismic screening target shown as 1.2; verify exact frame-level requirement for your system.",
        })

    return pd.DataFrame(results)

def export_excel(summary_df, beam_row, col_row, inputs):
    output = BytesIO()
    with pd.ExcelWriter(output, engine="xlsxwriter") as writer:
        summary_df.to_excel(writer, index=False, sheet_name="Checks")
        pd.DataFrame([beam_row]).to_excel(writer, index=False, sheet_name="Beam")
        pd.DataFrame([col_row]).to_excel(writer, index=False, sheet_name="Column")
        pd.DataFrame([inputs]).to_excel(writer, index=False, sheet_name="Inputs")
    output.seek(0)
    return output


# ============================================================
# UI
# ============================================================

st.title("Steel Beam-to-Column Moment Connection Designer")
st.caption("Streamlit prototype for LRFD / ASD screening of non-seismic and seismic steel moment connections")

with st.expander("Important engineering note", expanded=True):
    st.warning(
        "This app is a design aid and screening tool, not a final signed design. "
        "For seismic SMF connections, final compliance must still be checked against the full AISC 341 and AISC 358 provisions, "
        "including detailing, protected zones, demand amplification, continuity plates, doubler plates, weld access, and inspection requirements."
    )

st.subheader("1) Section database")
uploaded_shapes = st.file_uploader(
    "Upload AISC shapes database (.xlsx, .xls, .csv)", type=["xlsx", "xls", "csv"]
)

try:
    if uploaded_shapes is not None:
        shapes_df, inferred_map = load_shapes_database(uploaded_shapes)
        st.success("Shapes database loaded successfully.")
        with st.expander("Detected columns"):
            st.json({k: str(v) for k, v in inferred_map.items()})
    else:
        shapes_df = default_shapes_db()
        st.info("Using the included demo shapes database. Upload your AISC spreadsheet for real project use.")
except Exception as e:
    st.error(str(e))
    st.stop()

wf_df = shapes_df[shapes_df["type"].astype(str).str.upper().str.contains("W")].copy()
if wf_df.empty:
    st.error("No W-shapes found in the selected file. This prototype currently expects W-shape beam and column sections.")
    st.stop()

left, right = st.columns([1.05, 1.35])

with left:
    st.subheader("2) Design setup")
    method = st.radio("Design method", ["LRFD", "ASD"], horizontal=True)
    design_case = st.radio("Design category", ["Non-seismic", "Seismic SMF"], horizontal=True)

    if design_case == "Non-seismic":
        connection_family = st.selectbox(
            "Connection family",
            ["Welded flange + bolted web", "Bolted end plate"],
        )
    else:
        connection_family = st.selectbox(
            "Connection family",
            ["WUF-W seismic", "Bolted end plate"],
        )

    st.markdown("### Section selection")
    beam_shape = st.selectbox("Beam section", sorted(wf_df["shape"].unique()))
    col_shape = st.selectbox("Column section", sorted(wf_df["shape"].unique()), index=min(5, len(wf_df) - 1))

    beam = get_shape_row(wf_df, beam_shape)
    column = get_shape_row(wf_df, col_shape)

    st.markdown("### Material properties")
    c1, c2 = st.columns(2)
    fy_beam = c1.number_input("Beam Fy (ksi)", value=50.0, min_value=36.0)
    fu_beam = c2.number_input("Beam Fu (ksi)", value=65.0, min_value=50.0)
    c3, c4 = st.columns(2)
    fy_col = c3.number_input("Column Fy (ksi)", value=50.0, min_value=36.0)
    fu_col = c4.number_input("Column Fu (ksi)", value=65.0, min_value=50.0)
    c5, c6 = st.columns(2)
    fexx = c5.number_input("Weld electrode Fexx (ksi)", value=70.0, min_value=60.0)
    bolt_fu = c6.number_input("Bolt Fub (ksi)", value=120.0, min_value=58.0)

    st.markdown("### Applied actions")
    c7, c8 = st.columns(2)
    mu_kipft = c7.number_input("Factored / service moment Mu or Ma (kip-ft)", value=350.0, min_value=0.0)
    vu_kip = c8.number_input("Factored / service shear Vu or Va (kip)", value=45.0, min_value=0.0)
    connection_ecc = st.number_input("Additional connection eccentricity from column face (in)", value=0.0, min_value=0.0)

    st.markdown("### Seismic modifiers")
    ry = st.number_input("Ry factor", value=1.10, min_value=1.0, step=0.01)

    st.markdown("### Fastener / weld inputs")
    cc1, cc2 = st.columns(2)
    bolt_dia = cc1.number_input("Bolt diameter (in)", value=0.875, min_value=0.5, step=0.125, format="%.3f")
    threads_excluded = cc2.checkbox("Threads excluded from shear plane", value=True)

    flange_weld_size = st.number_input("Flange weld size (in)", value=0.375, min_value=0.125, step=0.0625, format="%.4f")
    web_weld_size = st.number_input("Web weld size (in)", value=0.250, min_value=0.125, step=0.0625, format="%.4f")
    web_bolt_n = st.number_input("Number of web bolts", value=4, min_value=2, step=1)

    st.markdown("### End-plate inputs")
    ep1, ep2, ep3 = st.columns(3)
    ep_width = ep1.number_input("End-plate width (in)", value=10.0, min_value=4.0)
    ep_thk = ep2.number_input("End-plate thickness (in)", value=0.75, min_value=0.25, step=0.125)
    ep_tension_bolts = ep3.number_input("Tension-side bolts", value=4, min_value=2, step=1)

    inputs = {
        "method": method,
        "design_case": design_case,
        "connection_family": connection_family,
        "fy_beam": fy_beam,
        "fu_beam": fu_beam,
        "fy_col": fy_col,
        "fu_col": fu_col,
        "fexx": fexx,
        "bolt_fu": bolt_fu,
        "mu_kipft": mu_kipft,
        "vu_kip": vu_kip,
        "connection_ecc": connection_ecc,
        "ry": ry,
        "bolt_dia": bolt_dia,
        "threads_excluded": threads_excluded,
        "flange_weld_size": flange_weld_size,
        "web_weld_size": web_weld_size,
        "web_bolt_n": web_bolt_n,
        "ep_width": ep_width,
        "ep_thk": ep_thk,
        "ep_tension_bolts": ep_tension_bolts,
    }

    run = st.button("Run connection checks", type="primary", use_container_width=True)

with right:
    st.subheader("3) Selected sections")
    s1, s2 = st.columns(2)
    with s1:
        st.markdown("**Beam properties**")
        st.dataframe(pd.DataFrame([beam]).T.rename(columns={beam.name: beam_shape}), use_container_width=True)
    with s2:
        st.markdown("**Column properties**")
        st.dataframe(pd.DataFrame([column]).T.rename(columns={column.name: col_shape}), use_container_width=True)

    st.subheader("4) Connection intent")
    if design_case == "Seismic SMF":
        st.info(
            "For seismic SMF, this prototype performs screening around WUF-W or bolted end-plate style moment connections. "
            "Detailed prequalification limits, geometry windows, continuity plates, protected zones, and inspection items must still be checked manually."
        )
    else:
        st.info(
            "For non-seismic moment connections, this prototype provides quick strength screening for welded flange + bolted web and bolted end-plate configurations."
        )

if run:
    summary_df = connection_design(inputs, beam, column)

    st.subheader("5) Design results")
    kpi1, kpi2, kpi3 = st.columns(3)
    ok_count = int((summary_df["Status"] == "OK").sum())
    ng_count = int((summary_df["Status"] == "NG").sum())
    utils = []
    for _, r in summary_df.iterrows():
        try:
            util = float(r["Demand"]) / float(r["Available"]) if float(r["Available"]) > 0 else np.nan
        except Exception:
            util = np.nan
        utils.append(util)
    max_util = np.nanmax(utils) if len(utils) else np.nan

    kpi1.metric("Checks OK", ok_count)
    kpi2.metric("Checks NG", ng_count)
    kpi3.metric("Max demand / available", "-" if np.isnan(max_util) else f"{max_util:.2f}")

    styled = summary_df.copy()
    styled["Demand"] = styled["Demand"].map(lambda x: round_sig(x, 4))
    styled["Available"] = styled["Available"].map(lambda x: round_sig(x, 4))
    st.dataframe(styled, use_container_width=True)

    st.markdown("### Governing / failed checks")
    governing = styled.copy()
    governing["Utilization"] = pd.to_numeric(summary_df["Demand"], errors="coerce") / pd.to_numeric(summary_df["Available"], errors="coerce")
    governing = governing.sort_values("Utilization", ascending=False)
    st.dataframe(governing[["Check", "Utilization", "Status", "Notes"]], use_container_width=True)

    out = export_excel(summary_df, beam.to_dict(), column.to_dict(), inputs)
    st.download_button(
        "Download results as Excel",
        data=out,
        file_name="steel_moment_connection_results.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        use_container_width=True,
    )

    st.markdown("### Recommended next upgrades")
    st.markdown(
        """
        1. Full AISC 358 geometry-limit checks for specific prequalified connections.
        2. Detailed bolt prying / T-stub checks for end plates.
        3. Continuity plate and doubler plate design.
        4. Demand generation from frame analysis results or uploaded ETABS/STAAD reaction tables.
        5. Section filtering by depth, weight, compactness, and strong-column weak-beam ratio.
        6. Connection sketch visualization that updates with selected parameters.
        """
    )
else:
    st.info("Set the design inputs at the left, then click 'Run connection checks'.")