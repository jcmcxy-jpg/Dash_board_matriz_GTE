from io import BytesIO
from pathlib import Path
import re
import unicodedata
from urllib.parse import quote
import pandas as pd
import plotly.express as px
import streamlit as st
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

# --- CONFIGURACIÓN GENERAL Y PALETA CORPORATIVA GTE ---
GTE_PRIMARY = "#0F3D5E"     # Azul corporativo principal
GTE_SECONDARY = "#1E7F7B"   # Verde/turquesa secundario
GTE_ACCENT = "#D97706"      # Acento
GTE_BG = "#F4F7F9"
GTE_PALETTE = [GTE_PRIMARY, GTE_SECONDARY, GTE_ACCENT, "#3B82F6", "#64748B", "#B91C1C"]

SHEET_ID = "1_jhnotDsf69efTQsY1eJ458vc0dGNILwsgajs6c3F4g"
SHEET_NAME = "Peligro"

st.set_page_config(page_title="Dashboard Matriz GTE IDPVR", layout="wide")

st.markdown(
    f"""
    <style>
        .stApp {{ background-color: {GTE_BG}; }}
        h1, h2, h3 {{ color: {GTE_PRIMARY}; }}
        .stMetric {{
            background-color: #FFFFFF;
            padding: 12px;
            border-radius: 8px;
            border-left: 4px solid {GTE_SECONDARY};
        }}
    </style>
    """,
    unsafe_allow_html=True,
)

CREDENCIALES = {
    "Administrador": "AdmonGTE*",
    "Supervisor": "SuperGTE*",
}

FILTROS_ORDEN = [
    "Año",
    "Lugar",
    "SUB-PROCESO",
    "ACTIVIDAD",
    "Tipo de actividad",
    "Peligro",
    "Subclasificación",
    "ATEL",
    "¿Se Requiere Medición Higiénica?",
    "RIESGO RESIDUAL",
    "Incidentes en el año",
    "RIESGO_ACEPTABLE",
    "EFICACIA",
]

ALIASES_GTE = {
    "ano": "Año",
    "lugar": "Lugar",
    "sub-proceso": "SUB-PROCESO",
    "sub proceso": "SUB-PROCESO",
    "actividad": "ACTIVIDAD",
    "tipo de actividad": "Tipo de actividad",
    "tipo actividad": "Tipo de actividad",
    "peligro": "Peligro",
    "subclasificacion": "Subclasificación",
    "atel": "ATEL",
    "¿se requiere medicion higienica?": "¿Se Requiere Medición Higiénica?",
    "se requiere medicion higienica?": "¿Se Requiere Medición Higiénica?",
    "se requiere medicion higienica": "¿Se Requiere Medición Higiénica?",
    "riesgo residual": "RIESGO RESIDUAL",
    "incidentes en el ano": "Incidentes en el año",
    "riesgo_aceptable": "RIESGO_ACEPTABLE",
    "riesgo aceptable": "RIESGO_ACEPTABLE",
    "aceptable": "ACEPTABLE",
    "eficacia": "EFICACIA",
}


def _clave_col(nombre: str) -> str:
    s = unicodedata.normalize("NFKD", str(nombre))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", s.strip().lower())


def normalizar_columnas_gte(df: pd.DataFrame) -> pd.DataFrame:
    renombrado = {}
    for col in df.columns:
        clave = _clave_col(col)
        renombrado[col] = ALIASES_GTE.get(clave, re.sub(r"\s+", " ", str(col).strip()))
    df = df.rename(columns=renombrado)

    if df.columns.duplicated().any():
        unicas = {}
        for col in dict.fromkeys(df.columns):
            bloque = df.loc[:, df.columns == col]
            unicas[col] = bloque.bfill(axis=1).iloc[:, 0] if isinstance(bloque, pd.DataFrame) else bloque
        df = pd.DataFrame(unicas)
    return df


def localizar_logo() -> Path | None:
    for candidato in [
        Path("Logo GTE.png"),
        Path("assets/Logo GTE.png"),
        Path("Logo GTE.jpg"),
        Path("assets/Logo GTE.jpg"),
    ]:
        if candidato.exists():
            return candidato
    return None


def render_header(titulo: str):
    c1, c2 = st.columns([5, 1])
    with c1:
        st.title(titulo)
    with c2:
        logo = localizar_logo()
        if logo:
            st.image(str(logo), width=150)
        else:
            st.caption("Logo GTE")
    st.markdown("---")


@st.cache_data(ttl=120)
def cargar_peligros() -> pd.DataFrame:
    sheet_encoded = quote(SHEET_NAME)
    url_gviz = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/gviz/tq?tqx=out:csv&sheet={sheet_encoded}"
    df = pd.read_csv(url_gviz)
    df = df.dropna(how="all").copy()
    df = normalizar_columnas_gte(df)

    if "Año" not in df.columns:
        for col_f in ["Fecha", "Fecha de Planificación", "Fecha de Ejecución", "Fecha de creación"]:
            if col_f in df.columns:
                fechas = pd.to_datetime(df[col_f], dayfirst=True, errors="coerce")
                df["Año"] = fechas.dt.year.astype("Int64").astype(str).replace("<NA>", "")
                break

    if "RIESGO_ACEPTABLE" not in df.columns and "ACEPTABLE" in df.columns:
        df["RIESGO_ACEPTABLE"] = df["ACEPTABLE"]

    return df


def generar_pdf_matriz(df: pd.DataFrame) -> bytes:
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(letter),
        leftMargin=20,
        rightMargin=20,
        topMargin=20,
        bottomMargin=20,
    )
    styles = getSampleStyleSheet()
    elementos = [
        Paragraph("Matriz GTE IDPVR — Tabla Peligro", styles["Title"]),
        Spacer(1, 8),
    ]

    cols_preferidas = [
        "Año",
        "Lugar",
        "SUB-PROCESO",
        "ACTIVIDAD",
        "Tipo de actividad",
        "Peligro",
        "Subclasificación",
        "ATEL",
        "¿Se Requiere Medición Higiénica?",
        "RIESGO RESIDUAL",
        "Incidentes en el año",
        "RIESGO_ACEPTABLE",
        "EFICACIA",
    ]
    cols_pdf = [c for c in cols_preferidas if c in df.columns] or list(df.columns[:10])

    sub = df[cols_pdf].fillna("").astype(str)
    data = [cols_pdf] + sub.values.tolist()

    tabla = Table(data, repeatRows=1)
    tabla.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(GTE_PRIMARY)),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTSIZE", (0, 0), (-1, -1), 6.5),
                ("GRID", (0, 0), (-1, -1), 0.3, colors.grey),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#EEF3F6")]),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    elementos.append(tabla)
    doc.build(elementos)
    return buffer.getvalue()


def generar_excel_matriz(df: pd.DataFrame) -> bytes:
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Peligro")
    return buffer.getvalue()


# --- PANTALLA DE ACCESO (LOGIN) ---
if "rol_gte" not in st.session_state:
    st.session_state.rol_gte = None

if not st.session_state.rol_gte:
    _, col_centro, _ = st.columns([1, 1.3, 1])
    with col_centro:
        st.markdown("<br>", unsafe_allow_html=True)
        logo = localizar_logo()
        if logo:
            st.image(str(logo), width=200)
        st.subheader("Acceso — Dashboard Matriz GTE")
        with st.form("login_gte"):
            usuario = st.selectbox("Usuario", list(CREDENCIALES.keys()))
            clave = st.text_input("Contraseña", type="password")
            if st.form_submit_button("Ingresar", use_container_width=True):
                if CREDENCIALES.get(usuario) == clave:
                    st.session_state.rol_gte = usuario
                    st.rerun()
                else:
                    st.error("Credenciales inválidas.")
    st.stop()

rol = st.session_state.rol_gte

try:
    df_base = cargar_peligros()
except Exception as e:
    render_header("Dash_board_matriz_GTE")
    st.error(
        f"No se pudo leer la hoja **{SHEET_NAME}** desde Google Sheets. "
        f"Verifica que el enlace esté compartido como *Cualquier persona con el enlace (Lector)*. Detalle: {e}"
    )
    if st.button("Cerrar sesión"):
        st.session_state.rol_gte = None
        st.rerun()
    st.stop()

if df_base.empty:
    render_header("Dash_board_matriz_GTE")
    st.warning(f"La tabla **{SHEET_NAME}** no contiene registros.")
    st.stop()

# --- BARRA LATERAL: SESIÓN Y FILTROS MÚLTIPLES EN CASCADA ---
st.sidebar.markdown(f"**Perfil:** {rol}")
if st.sidebar.button("🚪 Cerrar sesión"):
    st.session_state.rol_gte = None
    st.rerun()

if st.sidebar.button("🔄 Sincronizar Google Sheets"):
    st.cache_data.clear()
    st.rerun()

st.sidebar.markdown("---")
st.sidebar.subheader("Filtros múltiples en cascada")
df_filtrado = df_base.copy()
for col in FILTROS_ORDEN:
    if col in df_filtrado.columns:
        opciones = sorted(df_filtrado[col].dropna().astype(str).unique().tolist())
        seleccion = st.sidebar.multiselect(col, opciones, key=f"filtro_{col}")
        if seleccion:
            df_filtrado = df_filtrado[df_filtrado[col].astype(str).isin(seleccion)]

# --- NAVEGACIÓN POR ROL ---
paginas = ["1. Dashboard Principal", "2. Matriz Peligro (PDF)"]
if rol == "Administrador":
    paginas.append("3. Exportar Excel (Admin)")

vista = st.sidebar.radio("Secciones", paginas)
render_header(f"Matriz GTE IDPVR — {vista}")

if df_filtrado.empty:
    st.warning("No hay registros que coincidan con la combinación de filtros actual.")
    st.stop()

# --- VISTA 1: DASHBOARD ---
if vista == "1. Dashboard Principal":
    col_aceptable = "ACEPTABLE" if "ACEPTABLE" in df_filtrado.columns else "RIESGO_ACEPTABLE"

    c1, c2, c3 = st.columns(3)
    with c1:
        if col_aceptable in df_filtrado.columns:
            st.plotly_chart(
                px.pie(
                    df_filtrado,
                    names=col_aceptable,
                    title="a. ACEPTABLE",
                    color_discrete_sequence=GTE_PALETTE,
                ),
                use_container_width=True,
            )
    with c2:
        if "EFICACIA" in df_filtrado.columns:
            st.plotly_chart(
                px.pie(
                    df_filtrado,
                    names="EFICACIA",
                    title="b. EFICACIA",
                    color_discrete_sequence=GTE_PALETTE,
                ),
                use_container_width=True,
            )
    with c3:
        if "Incidentes en el año" in df_filtrado.columns:
            st.plotly_chart(
                px.pie(
                    df_filtrado,
                    names="Incidentes en el año",
                    title="c. Incidentes en el año",
                    color_discrete_sequence=GTE_PALETTE,
                ),
                use_container_width=True,
            )

    def barra_conteo(cols_req, titulo):
        if not all(c in df_filtrado.columns for c in cols_req):
            st.info(f"Faltan columnas para '{titulo}': {', '.join(cols_req)}")
            return
        agg_df = df_filtrado.groupby(cols_req, dropna=False).size().reset_index(name="Registros")
        if len(cols_req) == 2:
            x_col, color_col = cols_req[0], cols_req[1]
        else:
            agg_df["Peligro - Subclasificación"] = (
                agg_df[cols_req[0]].astype(str) + " | " + agg_df[cols_req[1]].astype(str)
            )
            x_col, color_col = "Peligro - Subclasificación", cols_req[2]

        fig = px.bar(
            agg_df,
            x=x_col,
            y="Registros",
            color=color_col,
            barmode="group",
            text="Registros",
            title=titulo,
            color_discrete_sequence=GTE_PALETTE,
        )
        fig.update_traces(textposition="outside")
        st.plotly_chart(fig, use_container_width=True)

    r1, r2 = st.columns(2)
    with r1:
        barra_conteo(["Peligro", "RIESGO RESIDUAL"], "d. Peligro vs RIESGO RESIDUAL")
    with r2:
        barra_conteo(
            ["Peligro", "Subclasificación", "RIESGO RESIDUAL"],
            "e. Peligro, Subclasificación y RIESGO RESIDUAL",
        )

    r3, r4 = st.columns(2)
    with r3:
        barra_conteo(["Peligro", "Subclasificación", "ATEL"], "f. Peligro, Subclasificación y ATEL")
    with r4:
        barra_conteo(
            ["Peligro", "Subclasificación", "Tipo de actividad"],
            "g. Peligro, Subclasificación y Tipo de actividad",
        )

    barra_conteo(["Tipo de actividad", "RIESGO RESIDUAL"], "h. Tipo de actividad vs RIESGO RESIDUAL")

# --- VISTA 2: MATRIZ PELIGRO (PDF) ---
elif vista == "2. Matriz Peligro (PDF)":
    st.dataframe(df_filtrado, use_container_width=True)
    pdf_bytes = generar_pdf_matriz(df_filtrado)
    st.download_button(
        label="📥 Descargar Matriz Peligro en PDF",
        data=pdf_bytes,
        file_name="Matriz_GTE_Peligro.pdf",
        mime="application/pdf",
    )

# --- VISTA 3: EXPORTAR EXCEL (SOLO ADMINISTRADOR) ---
elif vista == "3. Exportar Excel (Admin)" and rol == "Administrador":
    st.dataframe(df_filtrado, use_container_width=True)
    xlsx_bytes = generar_excel_matriz(df_filtrado)
    st.download_button(
        label="📥 Descargar Matriz GTE IDPVR en Excel (.xlsx)",
        data=xlsx_bytes,
        file_name="Matriz_GTE_IDPVR_Peligro.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
