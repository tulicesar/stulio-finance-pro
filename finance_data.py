import types
"""
finance_data.py — Carga de datos desde Supabase y cálculo de métricas financieras
"""
import pandas as pd
import streamlit as st


# ── CARGAR BASE DE DATOS ──────────────────────────────────────────────────────
def _select_todo(supabase, tabla, u_id, orden=None):
    """
    Trae TODAS las filas del usuario en `tabla`, por páginas de 1000.
    Supabase devuelve máximo 1000 filas por consulta: sin esto, cuando el
    historial pasa de 1000 filas, algunas no se cargan y al guardar ese mes
    se borran.
    """
    _pag = 1000
    filas, ini = [], 0
    _ordenes = [orden] if orden else []
    _ordenes.append("id")
    while True:
        q = supabase.table(tabla).select("*").eq("usuario_id", u_id)
        for _o in _ordenes:
            q = q.order(_o)
        try:
            r = q.range(ini, ini + _pag - 1).execute()
        except Exception:
            # Tabla sin columna id: ordenar solo por lo que haya
            if "id" in _ordenes:
                _ordenes.remove("id")
                if not _ordenes:
                    _ordenes = ["anio", "periodo"]
                continue
            raise
        datos = r.data or []
        filas.extend(datos)
        if len(datos) < _pag:
            break
        ini += _pag
    return types.SimpleNamespace(data=filas)


def cargar_bd(supabase, u_id, token):
    try:
        supabase.postgrest.auth(token)
        r_g   = _select_todo(supabase, "gastos", u_id)
        r_i   = _select_todo(supabase, "ingresos_base", u_id)
        r_oi  = _select_todo(supabase, "otros_ingresos", u_id)
        r_b   = _select_todo(supabase, "billeteras", u_id, orden="created_at")
        r_sab = _select_todo(supabase, "saldo_anterior_billetera", u_id)
        r_ip  = _select_todo(supabase, "ingresos_proyectados", u_id)

        df_g = pd.DataFrame(r_g.data) if r_g.data else pd.DataFrame(columns=[
            "anio","periodo","categoria","descripcion","monto","valor_referencia",
            "pagado","recurrente","usuario_id","fecha_pago","es_proyectado",
            "presupuesto_asociado","es_referencia","billetera_pago"
        ])
        df_i = pd.DataFrame(r_i.data) if r_i.data else pd.DataFrame(columns=[
            "anio","periodo","saldo_anterior","nomina","otros","usuario_id","billetera"
        ])
        df_oi = pd.DataFrame(r_oi.data) if r_oi.data else pd.DataFrame(columns=[
            "anio","periodo","descripcion","monto","usuario_id","billetera","fecha"
        ])
        df_b = pd.DataFrame(r_b.data) if r_b.data else pd.DataFrame(columns=[
            "id","usuario_id","nombre","created_at"
        ])
        df_sab = pd.DataFrame(r_sab.data) if r_sab.data else pd.DataFrame(columns=[
            "id","usuario_id","periodo","anio","billetera","monto"
        ])
        df_ip = pd.DataFrame(r_ip.data) if r_ip.data else pd.DataFrame(columns=[
            "anio","periodo","descripcion","valor_referencia","destino_copia",
            "recurrente","usuario_id"
        ])

        df_g = df_g.rename(columns={
            "anio":"Año", "periodo":"Periodo", "categoria":"Categoría",
            "descripcion":"Descripción", "monto":"Monto",
            "valor_referencia":"Valor Referencia", "pagado":"Pagado",
            "recurrente":"Movimiento Recurrente", "usuario_id":"Usuario",
            "fecha_pago":"Fecha Pago", "es_proyectado":"Es Proyectado",
            "presupuesto_asociado":"Presupuesto Asociado",
            "es_referencia":"Es Referencia",
            "billetera_pago":"Billetera Pago"
        })
        df_i = df_i.rename(columns={
            "anio":"Año", "periodo":"Periodo", "saldo_anterior":"SaldoAnterior",
            "nomina":"Nomina", "otros":"Otros", "usuario_id":"Usuario",
            "billetera":"Billetera"
        })
        df_oi = df_oi.rename(columns={
            "anio":"Año", "periodo":"Periodo", "descripcion":"Descripción",
            "monto":"Monto", "usuario_id":"Usuario", "billetera":"Billetera",
            "fecha":"Fecha"
        })
        if "anio" in df_sab.columns:
            df_sab = df_sab.rename(columns={"anio":"Año","periodo":"Periodo"})
        df_ip = df_ip.rename(columns={
            "anio":"Año", "periodo":"Periodo", "descripcion":"Descripción",
            "valor_referencia":"Valor Proyectado", "destino_copia":"Destino Copia",
            "recurrente":"Movimiento Recurrente", "usuario_id":"Usuario"
        })

        for df in [df_g, df_i, df_oi, df_sab, df_ip]:
            if "Año" in df.columns:
                df["Año"] = pd.to_numeric(df["Año"], errors="coerce").fillna(0).astype(int)

        if "Fecha Pago" in df_g.columns:
            df_g["Fecha Pago"] = pd.to_datetime(df_g["Fecha Pago"], errors="coerce")

        return df_g, df_i, df_oi, df_b, df_sab, df_ip

    except Exception as e:
        st.error(f"Error al cargar datos: {e}")
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame()


# ── CARGAR / GUARDAR CONFIG DE USUARIO ───────────────────────────────────────
def cargar_config(supabase, u_id, token):
    """
    Retorna dict con configuración del usuario.
    billeteras_desde_periodo / billeteras_desde_anio = MES DE INICIO de la
    cadena de saldos por billetera (desde ahí cada mes arranca con el saldo
    final del mes anterior).
    """
    try:
        supabase.postgrest.auth(token)
        r = supabase.table("config_usuario").select("*").eq("usuario_id", str(u_id)).execute()
        if r.data:
            return r.data[0]
        return {}
    except:
        return {}


def guardar_config(supabase, u_id, token, **kwargs):
    """Upsert de configuración del usuario. Pasar como kwargs los campos a actualizar."""
    try:
        supabase.postgrest.auth(token)
        payload = {"usuario_id": str(u_id), **kwargs}
        supabase.table("config_usuario").upsert(payload, on_conflict="usuario_id").execute()
        return True
    except Exception as e:
        st.error(f"Error al guardar configuración: {e}")
        return False


# ── CARGAR DATOS DE OTRO USUARIO (vista consolidada) ─────────────────────────
def cargar_bd_usuario(supabase, u_id, token):
    try:
        supabase.postgrest.auth(token)
        r_g  = _select_todo(supabase, "gastos", u_id)
        r_i  = _select_todo(supabase, "ingresos_base", u_id)
        r_oi = _select_todo(supabase, "otros_ingresos", u_id)

        df_g  = pd.DataFrame(r_g.data)  if r_g.data  else pd.DataFrame()
        df_i  = pd.DataFrame(r_i.data)  if r_i.data  else pd.DataFrame()
        df_oi = pd.DataFrame(r_oi.data) if r_oi.data else pd.DataFrame()

        df_g  = df_g.rename(columns={"anio":"Año","periodo":"Periodo","categoria":"Categoría",
            "descripcion":"Descripción","monto":"Monto","valor_referencia":"Valor Referencia",
            "pagado":"Pagado","recurrente":"Movimiento Recurrente","usuario_id":"Usuario",
            "fecha_pago":"Fecha Pago","es_proyectado":"Es Proyectado",
            "presupuesto_asociado":"Presupuesto Asociado","es_referencia":"Es Referencia",
            "billetera_pago":"Billetera Pago"})
        df_i  = df_i.rename(columns={"anio":"Año","periodo":"Periodo","saldo_anterior":"SaldoAnterior",
            "nomina":"Nomina","otros":"Otros","usuario_id":"Usuario","billetera":"Billetera"})
        df_oi = df_oi.rename(columns={"anio":"Año","periodo":"Periodo","descripcion":"Descripción",
            "monto":"Monto","usuario_id":"Usuario","billetera":"Billetera",
            "fecha":"Fecha"})

        for df in [df_g, df_i, df_oi]:
            if "Año" in df.columns:
                df["Año"] = pd.to_numeric(df["Año"], errors="coerce").fillna(0).astype(int)
        if "Fecha Pago" in df_g.columns:
            df_g["Fecha Pago"] = pd.to_datetime(df_g["Fecha Pago"], errors="coerce")

        return df_g, df_i, df_oi
    except:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()


# ── UTILIDADES DE PERIODO ────────────────────────────────────────────────────
def orden_periodo(mes, anio, meses_lista):
    """Convierte (mes, año) en un entero ordenable: año*12 + índice del mes."""
    try:
        return int(anio) * 12 + meses_lista.index(str(mes))
    except (ValueError, TypeError):
        return None


def _resolver_billetera(nombre, lista_billeteras, billetera_defecto):
    """
    Devuelve la billetera a la que se asigna un movimiento.
    Si el movimiento no tiene billetera (o tiene una que ya no existe),
    se asigna a la billetera por defecto. Así ningún peso queda por fuera
    y el total de billeteras siempre coincide con el Dinero Disponible.
    """
    b = str(nombre or "").strip()
    if b in lista_billeteras:
        return b
    if billetera_defecto and billetera_defecto in lista_billeteras:
        return billetera_defecto
    return None


# ── BILLETERA POR DEFECTO (billeteras obligatorias) ──────────────────────────
def asegurar_billetera_defecto(supabase, token, u_id, nombre="EFECTIVO"):
    """
    Si el usuario no tiene ninguna billetera, le crea una por defecto.
    Solo inserta (nunca borra) y solo si la consulta confirma que no hay
    billeteras, para no afectar datos ante un error de carga.
    Retorna True si creó la billetera.
    """
    try:
        supabase.postgrest.auth(token)
        r = supabase.table("billeteras").select("id").eq("usuario_id", str(u_id)).limit(1).execute()
        if r.data:
            return False
        supabase.table("billeteras").insert({
            "usuario_id": str(u_id),
            "nombre":     nombre
        }).execute()
        return True
    except Exception:
        return False


# ── CALCULAR SALDO REAL POR BILLETERA (un mes) ───────────────────────────────
def calcular_saldo_billeteras(df_g, df_i, df_oi, df_sab, lista_billeteras, mes_s, anio_s,
                              df_transferencias=None, billetera_defecto=""):
    """
    Retorna dict {nombre_billetera: saldo_final} para el periodo dado.
    Saldo final = saldo inicial + ingresos recibidos - gastos pagados +/- transferencias
    Solo cuenta movimientos PAGADOS en gastos.
    Movimientos sin billetera se asignan a la billetera por defecto.
    """
    saldos = {b: 0.0 for b in lista_billeteras}
    if not lista_billeteras:
        return saldos

    def _res(n):
        return _resolver_billetera(n, lista_billeteras, billetera_defecto)

    # 1. Saldo inicial por billetera
    if df_sab is not None and not df_sab.empty:
        # df_sab puede venir como tabla completa de BD (con Periodo/Año)
        # o ya filtrado (solo columnas billetera/monto)
        if "Periodo" in df_sab.columns and "Año" in df_sab.columns:
            filtro = (df_sab["Periodo"] == mes_s) & (df_sab["Año"] == anio_s)
            _df_sab_iter = df_sab[filtro]
        else:
            _df_sab_iter = df_sab
        for _, row in _df_sab_iter.iterrows():
            b = _res(row.get("billetera") or row.get("Billetera", ""))
            if b:
                saldos[b] += float(row.get("monto") or row.get("Monto", 0) or 0)

    # 2. Ingreso fijo (nómina) del mes
    if df_i is not None and not df_i.empty and "Periodo" in df_i.columns:
        filtro_i = (df_i["Periodo"] == mes_s) & (df_i["Año"] == anio_s)
        for _, row in df_i[filtro_i].iterrows():
            _nom = float(row.get("Nomina", 0) or 0)
            if _nom == 0:
                continue
            b = _res(row.get("Billetera", ""))
            if b:
                saldos[b] += _nom

    # 3. Otros ingresos del mes
    if df_oi is not None and not df_oi.empty and "Periodo" in df_oi.columns:
        filtro_oi = (df_oi["Periodo"] == mes_s) & (df_oi["Año"] == anio_s)
        for _, row in df_oi[filtro_oi].iterrows():
            _m = float(row.get("Monto", 0) or 0)
            if _m == 0:
                continue
            b = _res(row.get("Billetera", ""))
            if b:
                saldos[b] += _m

    # 4. Gastos PAGADOS del mes (restan)
    if df_g is not None and not df_g.empty and "Periodo" in df_g.columns:
        filtro_g = (
            (df_g["Periodo"] == mes_s) &
            (df_g["Año"] == anio_s) &
            (df_g["Pagado"].fillna(False).astype(bool)) &
            (df_g["Es Proyectado"].fillna(False).astype(bool) == False)
        )
        for _, row in df_g[filtro_g].iterrows():
            _m = float(row.get("Monto", 0) or 0)
            if _m == 0:
                continue
            b = _res(row.get("Billetera Pago", ""))
            if b:
                saldos[b] -= _m

    # 5. Transferencias entre billeteras (neutrales para ingresos/egresos)
    if df_transferencias is not None and not df_transferencias.empty:
        for _, row in df_transferencias.iterrows():
            monto_t = float(row.get("monto", 0) or 0)
            origen  = _res(row.get("billetera_origen",  ""))
            destino = _res(row.get("billetera_destino", ""))
            if origen:
                saldos[origen]  -= monto_t
            if destino:
                saldos[destino] += monto_t

    return saldos


# ── CADENA DE SALDOS MES A MES ───────────────────────────────────────────────
def calcular_cadena_billeteras(df_g, df_i, df_oi, df_sab, df_transferencias_todas,
                               lista_billeteras, meses_lista, hasta_ord,
                               ord_inicio=None, billetera_defecto=""):
    """
    Calcula la cadena de saldos por billetera desde el MES DE INICIO hasta hasta_ord.

      - Mes de inicio: saldo inicial = lo guardado en saldo_anterior_billetera
        para ese mes (lo que el usuario digitó).
      - Meses siguientes: saldo inicial = saldo FINAL del mes anterior
        (nunca se lee una foto guardada, así nada se desincroniza).

    Retorna (ord_inicio, cadena) donde cadena = {ord: (saldos_iniciales, saldos_finales)}.
    Si no hay mes de inicio, retorna (None, {}).
    """
    if not lista_billeteras:
        return None, {}

    _tiene_sab = (df_sab is not None and not df_sab.empty
                  and "Periodo" in df_sab.columns and "Año" in df_sab.columns)

    if ord_inicio is None:
        if not _tiene_sab:
            return None, {}
        _ords = [orden_periodo(p, a, meses_lista) for p, a in zip(df_sab["Periodo"], df_sab["Año"])]
        _ords = [o for o in _ords if o is not None]
        if not _ords:
            return None, {}
        ord_inicio = min(_ords)

    # Límite de seguridad: máximo 10 años de cadena
    ord_fin = min(max(int(hasta_ord), ord_inicio), ord_inicio + 120)

    _tr_ok = (df_transferencias_todas is not None and not df_transferencias_todas.empty
              and "periodo" in df_transferencias_todas.columns)

    cadena = {}
    saldos_prev = None
    for o in range(ord_inicio, ord_fin + 1):
        mes  = meses_lista[o % 12]
        anio = o // 12

        if o == ord_inicio:
            ini = {b: 0.0 for b in lista_billeteras}
            if _tiene_sab:
                _filas = df_sab[(df_sab["Periodo"] == mes) & (df_sab["Año"] == anio)]
                for _, r in _filas.iterrows():
                    b = _resolver_billetera(r.get("billetera") or r.get("Billetera", ""),
                                            lista_billeteras, billetera_defecto)
                    if b:
                        ini[b] += float(r.get("monto") or r.get("Monto", 0) or 0)
        else:
            ini = dict(saldos_prev)

        df_ini = pd.DataFrame([{"billetera": b, "monto": v} for b, v in ini.items()])

        if _tr_ok:
            _tr_mes = df_transferencias_todas[
                (df_transferencias_todas["periodo"] == mes) &
                (pd.to_numeric(df_transferencias_todas["anio"], errors="coerce") == anio)
            ]
        else:
            _tr_mes = None

        fin = calcular_saldo_billeteras(
            df_g, df_i, df_oi, df_ini, lista_billeteras, mes, anio,
            df_transferencias=_tr_mes, billetera_defecto=billetera_defecto
        )
        cadena[o] = (ini, fin)
        saldos_prev = fin

    return ord_inicio, cadena


# ── AUDITORÍA: DESGLOSE DE UN MES POR BILLETERA ─────────────────────────────
def desglose_billeteras_mes(df_g, df_i, df_oi, df_transferencias_todas,
                            lista_billeteras, mes, anio, billetera_defecto=""):
    """
    Devuelve {billetera: {"ingresos", "gastos", "transferencias"}} del mes,
    usando exactamente las mismas reglas que calcular_saldo_billeteras.
    """
    _tr = None
    if (df_transferencias_todas is not None and not df_transferencias_todas.empty
            and "periodo" in df_transferencias_todas.columns):
        _tr = df_transferencias_todas[
            (df_transferencias_todas["periodo"] == mes) &
            (pd.to_numeric(df_transferencias_todas["anio"], errors="coerce") == anio)
        ]
    ing = calcular_saldo_billeteras(None, df_i, df_oi, None, lista_billeteras, mes, anio,
                                    billetera_defecto=billetera_defecto)
    gas = calcular_saldo_billeteras(df_g, None, None, None, lista_billeteras, mes, anio,
                                    billetera_defecto=billetera_defecto)
    trf = calcular_saldo_billeteras(None, None, None, None, lista_billeteras, mes, anio,
                                    df_transferencias=_tr, billetera_defecto=billetera_defecto)
    return {b: {"ingresos": ing.get(b, 0.0),
                "gastos": -gas.get(b, 0.0),
                "transferencias": trf.get(b, 0.0)} for b in lista_billeteras}


def movimientos_fuera_de_mes(df_g, meses_lista):
    """
    Gastos pagados cuya Fecha Pago cae en un mes distinto al de la hoja
    donde están registrados (ej: fecha 31/10 guardado en Noviembre).
    """
    cols = ["Hoja", "Fecha", "Descripción", "Monto", "Billetera"]
    if df_g is None or df_g.empty or "Fecha Pago" not in df_g.columns:
        return pd.DataFrame(columns=cols)
    df = df_g.copy()
    df["_f"] = pd.to_datetime(df["Fecha Pago"], errors="coerce")
    df = df[
        df["Pagado"].fillna(False).astype(bool) &
        (df["Es Proyectado"].fillna(False).astype(bool) == False) &
        df["_f"].notna()
    ]
    if df.empty:
        return pd.DataFrame(columns=cols)
    _idx = df["Periodo"].map({m: i + 1 for i, m in enumerate(meses_lista)})
    df = df[(df["_f"].dt.month != _idx) | (df["_f"].dt.year != df["Año"])]
    if df.empty:
        return pd.DataFrame(columns=cols)
    df = df.sort_values("_f")
    return pd.DataFrame({
        "Hoja":        df["Periodo"].astype(str) + " " + df["Año"].astype(str),
        "Fecha":       df["_f"].dt.strftime("%d/%m/%Y"),
        "Descripción": df["Descripción"].astype(str),
        "Monto":       pd.to_numeric(df["Monto"], errors="coerce").fillna(0),
        "Billetera":   df.get("Billetera Pago", pd.Series("", index=df.index)).fillna("").astype(str),
    }).reset_index(drop=True)


# ── CALCULAR MÉTRICAS ─────────────────────────────────────────────────────────
def calcular_metricas(df_g, nom, otr, s_ant):
    it = float(s_ant) + float(nom) + float(otr)

    if df_g.empty:
        return it, 0.0, 0.0, it, it, 100.0

    df = df_g.copy()
    df["Monto"]            = pd.to_numeric(df["Monto"],            errors="coerce").fillna(0)
    df["Valor Referencia"] = pd.to_numeric(df["Valor Referencia"], errors="coerce").fillna(0)
    df["Pagado"]           = df["Pagado"].fillna(False).astype(bool)

    vp = float(df.loc[df["Pagado"], "Monto"].sum())

    df_pend = df[~df["Pagado"]].copy()
    if df_pend.empty:
        vpy = 0.0
    else:
        df_pend["_base"] = df_pend["Monto"].where(
            df_pend["Monto"] > 0, df_pend["Valor Referencia"]
        )
        tiene_proyectados = (
            "Es Proyectado" in df.columns and
            "Presupuesto Asociado" in df.columns and
            df_pend.get("Es Proyectado", pd.Series(False)).any()
        )
        if tiene_proyectados:
            _pa    = df["Presupuesto Asociado"].astype(str).str.strip()
            validos = ~_pa.isin(["nan", "None", "NaN", ""])
            df_asoc = df[validos].copy()
            df_asoc["_val"] = df_asoc["Monto"].where(df_asoc["Monto"] > 0, df_asoc["Valor Referencia"])
            asociados_map = df_asoc.groupby(_pa[validos])["_val"].sum().to_dict()

            def pendiente_proyectado(row):
                nombre    = str(row.get("Descripción", "")).strip()
                vref      = float(row["Valor Referencia"])
                asociados = float(asociados_map.get(nombre, 0))
                return max(vref - asociados, 0)

            df_pend["_base"] = df_pend.apply(
                lambda r: pendiente_proyectado(r) if bool(r.get("Es Proyectado", False)) else r["_base"],
                axis=1
            )
        vpy = float(df_pend["_base"].sum())

    bf       = it - vp - vpy
    ahorro_p = (bf / it * 100) if it > 0 else 0.0
    return it, vp, vpy, float(it - vp), bf, ahorro_p


# ── CARGAR VÍNCULOS ───────────────────────────────────────────────────────────
def cargar_vinculos(supabase, u_id, token):
    try:
        supabase.postgrest.auth(token)
        _uid = str(u_id)
        r_a = supabase.table("vinculos_usuarios").select("*").eq("usuario_id_a", _uid).execute()
        r_b = supabase.table("vinculos_usuarios").select("*").eq("usuario_id_b", _uid).execute()
        vinculos = []
        if r_a.data: vinculos.extend(r_a.data)
        if r_b.data: vinculos.extend(r_b.data)
        return vinculos
    except:
        return []


# ── BUSCAR USUARIO POR EMAIL ──────────────────────────────────────────────────
def buscar_usuario_por_email(supabase, email, token):
    try:
        supabase.postgrest.auth(token)
        r = supabase.table("usuarios").select("usuario_id,nombre_completo,email").eq("email", email.strip().lower()).execute()
        return r.data[0] if r.data else None
    except:
        return None


# ── PROTECCIÓN: QUÉ FILAS GUARDADAS SE PERDERÍAN AL GUARDAR ─────────────────
_CAMPOS_GASTO = ["anio", "periodo", "categoria", "descripcion", "monto", "valor_referencia",
                 "pagado", "recurrente", "fecha_pago", "es_proyectado", "es_referencia",
                 "presupuesto_asociado", "billetera_pago", "usuario_id"]


def _llave_gasto(es_proy, desc):
    return (bool(es_proy), str(desc or "").strip().upper())


def filas_que_se_perderian(supabase, token, u_id, mes_s, anio_s, df_g_pantalla):
    """
    Lee de la BD, EN ESTE MOMENTO, los gastos guardados del mes y devuelve los que
    no están en la pantalla (comparando por tipo + descripción, contando repetidos).
    Si la pantalla está desactualizada (otra pestaña, otro dispositivo, tabla que
    se reinició, fila borrada sin querer), aquí aparecen las filas que se borrarían.
    """
    from collections import Counter
    supabase.postgrest.auth(token)
    r = supabase.table("gastos").select("*").eq("usuario_id", str(u_id)) \
        .eq("anio", int(anio_s)).eq("periodo", str(mes_s)).execute()
    filas_bd = r.data or []

    en_pantalla = Counter()
    if df_g_pantalla is not None and not df_g_pantalla.empty:
        for _, row in df_g_pantalla.iterrows():
            en_pantalla[_llave_gasto(row.get("Es Proyectado", False), row.get("Descripción", ""))] += 1

    perdidas = []
    for f in filas_bd:
        k = _llave_gasto(f.get("es_proyectado", False), f.get("descripcion", ""))
        if en_pantalla[k] > 0:
            en_pantalla[k] -= 1
        else:
            perdidas.append(f)
    return perdidas


# ── GUARDAR BD ────────────────────────────────────────────────────────────────
def guardar_bd(supabase, token, u_id, mes_s, anio_s,
               df_g_limpio, df_oi_limpio, s_in, n_in, otr_v,
               bill_nomina="", df_sab_nuevo=None):
    """
      bill_nomina   — billetera asignada al ingreso fijo
      df_sab_nuevo  — DataFrame [billetera, monto] con el saldo inicial por billetera.
                      Solo se pasa en el MES DE INICIO. En los demás meses es None
                      y cualquier foto vieja de ese mes se elimina (el saldo inicial
                      se calcula en cadena desde el mes anterior).
    """
    supabase.postgrest.auth(token)

    # Respaldo en memoria de los gastos guardados del mes (para restaurar si algo falla)
    _r_prev = supabase.table("gastos").select("*").eq("usuario_id", str(u_id)) \
        .eq("anio", int(anio_s)).eq("periodo", str(mes_s)).execute()
    _respaldo_gastos = [{c: f.get(c) for c in _CAMPOS_GASTO} for f in (_r_prev.data or [])]

    # Si hay ingresos adicionales con fecha, confirmar que la columna existe
    # ANTES de borrar nada (si no, se perderían al fallar el insert)
    _oi_con_fecha = (not df_oi_limpio.empty and "Fecha" in df_oi_limpio.columns
                     and df_oi_limpio["Fecha"].notna().any())
    if _oi_con_fecha:
        try:
            supabase.table("otros_ingresos").select("fecha").limit(1).execute()
        except Exception as _e_col:
            raise RuntimeError(
                "No se pudo verificar la columna 'fecha' en otros_ingresos. No se modificó nada. "
                "Ejecuta en Supabase: ALTER TABLE otros_ingresos ADD COLUMN IF NOT EXISTS fecha date;"
            ) from _e_col

    # Borrar registros anteriores del mes
    supabase.table("gastos").delete().eq("usuario_id", u_id).eq("anio", anio_s).eq("periodo", mes_s).execute()
    supabase.table("otros_ingresos").delete().eq("usuario_id", u_id).eq("anio", anio_s).eq("periodo", mes_s).execute()
    supabase.table("ingresos_base").delete().eq("usuario_id", u_id).eq("anio", anio_s).eq("periodo", mes_s).execute()
    supabase.table("saldo_anterior_billetera").delete().eq("usuario_id", u_id).eq("anio", anio_s).eq("periodo", mes_s).execute()

    # Insertar gastos
    if not df_g_limpio.empty:
        gastos_db = []
        for _, row in df_g_limpio.iterrows():
            fecha_p = None
            if bool(row["Pagado"]):
                fp = row.get("Fecha Pago", None)
                if fp is not None and str(fp) not in ["None","NaT",""]:
                    try: fecha_p = str(fp)[:10]
                    except: fecha_p = None
            bill_pago = str(row.get("Billetera Pago", "") or "").strip()
            gastos_db.append({
                "anio": int(anio_s), "periodo": str(mes_s),
                "categoria": str(row["Categoría"]), "descripcion": str(row["Descripción"]),
                "monto": float(row["Monto"]), "valor_referencia": float(row["Valor Referencia"]),
                "pagado": bool(row["Pagado"]), "recurrente": bool(row["Movimiento Recurrente"]),
                "fecha_pago": fecha_p,
                "es_proyectado": bool(row.get("Es Proyectado", False)),
                "es_referencia": bool(row.get("Es Referencia", False)),
                "presupuesto_asociado": str(row["Presupuesto Asociado"]) if row.get("Presupuesto Asociado") not in [None,"None",""] else None,
                "billetera_pago": bill_pago if bill_pago else None,
                "usuario_id": str(u_id)
            })
        try:
            supabase.table("gastos").insert(gastos_db).execute()
            # Verificar que quedaron todas las filas (el insert en lote puede fallar
            # en silencio por RLS); si no, reintentar fila por fila.
            _chk = supabase.table("gastos").select("descripcion").eq("usuario_id", str(u_id)) \
                .eq("anio", int(anio_s)).eq("periodo", str(mes_s)).execute()
            if len(_chk.data or []) != len(gastos_db):
                supabase.table("gastos").delete().eq("usuario_id", u_id).eq("anio", anio_s).eq("periodo", mes_s).execute()
                for _g in gastos_db:
                    supabase.table("gastos").insert(_g).execute()
        except Exception:
            # Algo falló: dejar el mes exactamente como estaba antes de guardar
            supabase.table("gastos").delete().eq("usuario_id", u_id).eq("anio", anio_s).eq("periodo", mes_s).execute()
            for _g in _respaldo_gastos:
                supabase.table("gastos").insert(_g).execute()
            raise

    # Insertar otros ingresos
    if not df_oi_limpio.empty:
        otros_db = []
        for _, row in df_oi_limpio.iterrows():
            bill_oi = str(row.get("Billetera", "") or "").strip()
            otros_db.append({
                "anio": int(anio_s), "periodo": str(mes_s),
                "descripcion": str(row["Descripción"]), "monto": float(row["Monto"]),
                "billetera": bill_oi if bill_oi else None,
                "usuario_id": str(u_id)
            })
            if _oi_con_fecha:
                f_oi = row.get("Fecha")
                otros_db[-1]["fecha"] = str(f_oi)[:10] if pd.notna(f_oi) else None
        supabase.table("otros_ingresos").insert(otros_db).execute()

    # Insertar ingreso base
    supabase.table("ingresos_base").insert({
        "anio": int(anio_s), "periodo": str(mes_s),
        "saldo_anterior": float(s_in), "nomina": float(n_in),
        "otros": float(otr_v),
        "billetera": bill_nomina if bill_nomina else None,
        "usuario_id": str(u_id)
    }).execute()

    # Insertar saldo inicial por billetera (solo mes de inicio).
    # Se guardan también las billeteras en 0 para que el mes de inicio
    # nunca "desaparezca" de la tabla.
    if df_sab_nuevo is not None and not df_sab_nuevo.empty:
        for _, row in df_sab_nuevo.iterrows():
            b = str(row.get("billetera","")).strip()
            m = float(row.get("monto", 0) or 0)
            if b:
                supabase.table("saldo_anterior_billetera").insert({
                    "usuario_id": str(u_id), "periodo": str(mes_s),
                    "anio": int(anio_s), "billetera": b, "monto": m
                }).execute()


# ── GUARDAR BILLETERAS ────────────────────────────────────────────────────────
def guardar_billeteras(supabase, token, u_id, nombres_lista):
    """Sincroniza la lista completa de billeteras del usuario."""
    try:
        supabase.postgrest.auth(token)
        # Borrar todas las existentes
        supabase.table("billeteras").delete().eq("usuario_id", str(u_id)).execute()
        # Insertar una por una para evitar fallos silenciosos de RLS en batch
        for n in nombres_lista:
            n = n.strip()
            if n:
                supabase.table("billeteras").insert({
                    "usuario_id": str(u_id),
                    "nombre": n
                }).execute()
        return True
    except Exception as e:
        st.error(f"Error al guardar billeteras: {e}")
        return False


# ── TRANSFERENCIAS ENTRE BILLETERAS ──────────────────────────────────────────
_COLS_TRANSF = ["id","usuario_id","anio","periodo","billetera_origen",
                "billetera_destino","monto","descripcion","created_at"]


def cargar_transferencias(supabase, u_id, token, mes_s, anio_s):
    """Retorna DataFrame con transferencias del periodo."""
    try:
        supabase.postgrest.auth(token)
        r = (supabase.table("transferencias_billeteras")
             .select("*")
             .eq("usuario_id", u_id)
             .eq("anio", anio_s)
             .eq("periodo", mes_s)
             .order("created_at")
             .execute())
        if r.data:
            df = pd.DataFrame(r.data)
            df["monto"] = pd.to_numeric(df["monto"], errors="coerce").fillna(0)
            return df
        return pd.DataFrame(columns=_COLS_TRANSF)
    except Exception as e:
        st.error(f"Error al cargar transferencias: {e}")
        return pd.DataFrame(columns=_COLS_TRANSF)


def cargar_transferencias_todas(supabase, u_id, token):
    """Retorna DataFrame con TODAS las transferencias del usuario (para la cadena de saldos)."""
    try:
        supabase.postgrest.auth(token)
        r = _select_todo(supabase, "transferencias_billeteras", u_id)
        if r.data:
            df = pd.DataFrame(r.data)
            df["monto"] = pd.to_numeric(df["monto"], errors="coerce").fillna(0)
            df["anio"]  = pd.to_numeric(df["anio"],  errors="coerce").fillna(0).astype(int)
            return df
        return pd.DataFrame(columns=_COLS_TRANSF)
    except Exception as e:
        st.error(f"Error al cargar transferencias: {e}")
        return pd.DataFrame(columns=_COLS_TRANSF)


def guardar_transferencia(supabase, u_id, token, mes_s, anio_s,
                          origen, destino, monto, descripcion=""):
    """Inserta una transferencia entre billeteras."""
    try:
        supabase.postgrest.auth(token)
        supabase.table("transferencias_billeteras").insert({
            "usuario_id":        str(u_id),
            "anio":              int(anio_s),
            "periodo":           str(mes_s),
            "billetera_origen":  origen,
            "billetera_destino": destino,
            "monto":             float(monto),
            "descripcion":       descripcion or None,
        }).execute()
        return True
    except Exception as e:
        st.error(f"Error al guardar transferencia: {e}")
        return False


def eliminar_transferencia(supabase, u_id, token, transfer_id):
    """Elimina una transferencia por ID."""
    try:
        supabase.postgrest.auth(token)
        supabase.table("transferencias_billeteras").delete().eq(
            "id", transfer_id).eq("usuario_id", str(u_id)).execute()
        return True
    except Exception as e:
        st.error(f"Error al eliminar transferencia: {e}")
        return False


# ── INGRESOS PROYECTADOS ──────────────────────────────────────────────────────
def guardar_ingresos_proyectados(supabase, token, u_id, mes_s, anio_s, df_ip_limpio):
    """Guarda/actualiza los ingresos proyectados del periodo."""
    try:
        supabase.postgrest.auth(token)
        supabase.table("ingresos_proyectados").delete()\
            .eq("usuario_id", u_id).eq("anio", anio_s).eq("periodo", mes_s).execute()
        if not df_ip_limpio.empty:
            for _, row in df_ip_limpio.iterrows():
                desc = str(row.get("Descripción", "")).strip()
                if not desc:
                    continue
                supabase.table("ingresos_proyectados").insert({
                    "anio":             int(anio_s),
                    "periodo":          str(mes_s),
                    "descripcion":      desc,
                    "valor_referencia": float(row.get("Valor Proyectado", 0) or 0),
                    "destino_copia":    str(row.get("Destino Copia", "Ingresos Adicionales") or "Ingresos Adicionales"),
                    "recurrente":       bool(row.get("Movimiento Recurrente", False)),
                    "usuario_id":       str(u_id),
                }).execute()
        return True
    except Exception as e:
        st.error(f"Error al guardar ingresos proyectados: {e}")
        return False
