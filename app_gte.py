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
    "tipo_de_actividad": "Tipo de actividad",
    "peligro": "Peligro",
    "subclasificacion": "Subclasificación",
    "sub clasificacion": "Subclasificación",
    "atel": "ATEL",
    "¿se requiere medicion higienica?": "¿Se Requiere Medición Higiénica?",
    "se requiere medicion higienica?": "¿Se Requiere Medición Higiénica?",
    "se requiere medicion higienica": "¿Se Requiere Medición Higiénica?",
    "riesgo residual": "RIESGO RESIDUAL",
    "riesgo_residual": "RIESGO RESIDUAL",
    "incidentes en el ano": "Incidentes en el año",
    "riesgo_aceptable": "RIESGO_ACEPTABLE",
    "riesgo aceptable": "RIESGO_ACEPTABLE",
    "aceptable": "ACEPTABLE",
    "eficacia": "EFICACIA",
}

MARCADORES_HEADER = {
    "subclasificacion",
    "peligro",
    "lugar",
    "riesgo residual",
    "tipo de actividad",
    "sub-proceso",
}


def _clave_col(nombre: str) -> str:
    s = unicodedata.normalize("NFKD", str(nombre))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", s.strip().lower())


def resolver_columna(df: pd.DataFrame, objetivo: str) -> str | None:
    if objetivo in df.columns:
        return objetivo
    clave_obj = _clave_col(objetivo).replace("_", " ")
    for col in df.columns:
        clave_col = _clave_col(col).replace("_", " ")
        if clave_col == clave_obj or ALIASES_GTE.get(clave_col) == objetivo:
            return col
    # Respaldo para encabezados con banner/formato IPERDC pegado
    for col in df.columns:
        clave_col = _clave_col(col).replace("_", " ")
        if clave_obj in clave_col:
            return col
    return None


def normalizar_columnas_gte(df: pd.DataFrame) -> pd.DataFrame:
    renombrado = {}
    for col in df.columns:
        clave = _clave_col(col)
        if clave in ALIASES_GTE:
            renombrado[col] = ALIASES_GTE[clave]
        else:
            # Si el encabezado contiene el nombre canónico tras un banner, lo rescata
            matched = None
            for alias_k, canon in ALIASES_GTE.items():
                if alias_k and alias_k in clave:
                    matched = canon
                    break
            renombrado[col] = matched or re.sub(r"\s+", " ", str(col).strip())
    df = df.rename(columns=renombrado)

    if df.columns.duplicated().any():
        unicas = {}
        for col in dict.fromkeys(df.columns):
            bloque = df.loc[:, df.columns == col]
            unicas[col] = bloque.bfill(axis=1).iloc[:, 0] if isinstance(bloque, pd.DataFrame) else bloque
        df = pd.DataFrame(unicas)
    return df


def _detectar_fila_encabezado(url_gviz: str) -> int:
    muestra = pd.read_csv(url_gviz, header=None, nrows=10)
    mejor_fila = 0
    mejor_puntaje = -1
    for idx, fila in muestra.iterrows():
        valores = {_clave_col(v) for v in fila.dropna().tolist()}
        puntaje = sum(
            1 for m in MARCADORES_HEADER if any(m == v or m in v for v in valores)
        )
        if puntaje > mejor_puntaje:
            mejor_puntaje = puntaje
            mejor_fila = int(idx)
    return mejor_fila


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
    fila_header = _detectar_fila_encabezado(url_gviz)
    df = pd.read_csv(url_gviz, skiprows=fila_header)
    df = df.dropna(how="all").copy()
    df = normalizar_columnas_gte(df)

    # Limpia filas de encabezado repetido o pie de página
    if "Peligro" in df.columns:
        df = df[df["Peligro"].astype(str).str.strip().str.lower() != "peligro"]

    if "Año" not in df.columns:
        for col_f in ["Fecha", "Fecha de Planificación", "Fecha de Ejecución", "Fecha de creación"]:
            col_real = resolver_columna(df, col_f)
            if col_real:
                fechas = pd.to_datetime(df[col_real], dayfirst=True, errors="coerce")
                df["Año"] = fechas.dt.year.astype("Int64").astype(str).replace("<NA>", "")
                break

    if "RIESGO_ACEPTABLE" not in df.columns:
        col_acep = resolver_columna(df, "ACEPTABLE")
        if col_acep:
            df["RIESGO_ACEPTABLE"] = df[col_acep]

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
for col_obj in FILTROS_ORDEN:
    col = resolver_columna(df_filtrado, col_obj)
    if col:
        opciones = sorted(df_filtrado[col].dropna().astype(str).unique().tolist())
        seleccion = st.sidebar.multiselect(col_obj, opciones, key=f"filtro_{col_obj}")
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
    col_aceptable = resolver_columna(df_filtrado, "ACEPTABLE") or resolver_columna(df_filtrado, "RIESGO_ACEPTABLE")
    col_eficacia = resolver_columna(df_filtrado, "EFICACIA")
    col_incidentes = resolver_columna(df_filtrado, "Incidentes en el año")

    c1, c2, c3 = st.columns(3)
    with c1:
        if col_aceptable:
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
        if col_eficacia:
            st.plotly_chart(
                px.pie(
                    df_filtrado,
                    names=col_eficacia,
                    title="b. EFICACIA",
                    color_discrete_sequence=GTE_PALETTE,
                ),
                use_container_width=True,
            )
    with c3:
        if col_incidentes:
            st.plotly_chart(
                px.pie(
                    df_filtrado,
                    names=col_incidentes,
                    title="c. Incidentes en el año",
                    color_discrete_sequence=GTE_PALETTE,
                ),
                use_container_width=True,
            )

    def barra_conteo(cols_req, titulo):
        resueltas = [resolver_columna(df_filtrado, c) for c in cols_req]
        if any(r is None for r in resueltas):
            faltantes = [c for c, r in zip(cols_req, resueltas) if r is None]
            st.info(
                f"Faltan columnas para '{titulo}': {', '.join(faltantes)}. "
                f"Detectadas: {', '.join(map(str, df_filtrado.columns))}"
            )
            return
        agg_df = df_filtrado.groupby(resueltas, dropna=False).size().reset_index(name="Registros")
        if len(resueltas) == 2:
            x_col, color_col = resueltas[0], resueltas[1]
        else:
            agg_df["Peligro - Subclasificación"] = (
                agg_df[resueltas[0]].astype(str) + " | " + agg_df[resueltas[1]].astype(str)
            )
            x_col, color_col = "Peligro - Subclasificación", resueltas[2]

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
        col_sub = resolver_columna(df_filtrado, "Subclasificación")
        col_tipo_act = resolver_columna(df_filtrado, "Tipo de actividad")
        if col_sub and col_tipo_act:
            df_g = (
                df_filtrado.groupby([col_sub, col_tipo_act], dropna=False)
                .size()
                .reset_index(name="Conteo Tipo de actividad")
            )
            df_g[col_sub] = df_g[col_sub].fillna("Sin subclasificación").astype(str)
            df_g[col_tipo_act] = df_g[col_tipo_act].fillna("Sin tipo").astype(str)
            orden_tipo = ["Rutinaria", "No Rutinaria", "Emergencia"]
            fig_g = px.bar(
                df_g,
                x=col_sub,
                y="Conteo Tipo de actividad",
                color=col_tipo_act,
                barmode="group",
                text="Conteo Tipo de actividad",
                title="g. Tipo de actividad por Subclasificación",
                category_orders={col_tipo_act: orden_tipo},
                color_discrete_sequence=GTE_PALETTE,
            )
            fig_g.update_traces(textposition="outside")
            st.plotly_chart(fig_g, use_container_width=True)
        else:
            st.info(
                f"No se encontraron columnas para 'g. Tipo de actividad por Subclasificación'. "
                f"Detectadas: {', '.join(map(str, df_filtrado.columns))}"
            )

    col_tipo_act_h = resolver_columna(df_filtrado, "Tipo de actividad")
    col_riesgo_res = resolver_columna(df_filtrado, "RIESGO RESIDUAL")
    if col_tipo_act_h and col_riesgo_res:
        df_h = (
            df_filtrado.groupby([col_tipo_act_h, col_riesgo_res], dropna=False)
            .size()
            .reset_index(name="Conteo RIESGO RESIDUAL")
        )
        df_h[col_tipo_act_h] = df_h[col_tipo_act_h].fillna("Sin tipo").astype(str)
        df_h[col_riesgo_res] = df_h[col_riesgo_res].fillna("Sin riesgo").astype(str)
        orden_riesgo = ["ALTO", "MEDIO", "BAJO"]
        fig_h = px.bar(
            df_h,
            x=col_tipo_act_h,
            y="Conteo RIESGO RESIDUAL",
            color=col_riesgo_res,
            barmode="group",
            text="Conteo RIESGO RESIDUAL",
            title="h. RIESGO RESIDUAL por Tipo de actividad",
            category_orders={col_riesgo_res: orden_riesgo},
            color_discrete_sequence=GTE_PALETTE,
        )
        fig_h.update_traces(textposition="outside")
        st.plotly_chart(fig_h, use_container_width=True)
    else:
        st.info(
            f"No se encontraron columnas para 'h. RIESGO RESIDUAL por Tipo de actividad'. "
            f"Detectadas: {', '.join(map(str, df_filtrado.columns))}"
        )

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
