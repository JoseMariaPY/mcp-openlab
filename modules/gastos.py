"""
Módulo gastos
─────────────
Resources:
  finanzas://resumen/{mes}/{anio}       → resumen mensual
  finanzas://tendencias/{meses_atras}   → comparativa de meses
  finanzas://balance/{mes}/{anio}       → gasto por persona

Tools:
  add_gasto      → registrar un gasto
  delete_gasto   → eliminar un gasto
  split_gasto    → dividir un gasto entre miembros
"""
import json
from datetime import date, datetime
from dateutil.relativedelta import relativedelta
from sqlalchemy import func, extract
from fastmcp import FastMCP

from db.models import get_session, Gasto, Miembro, Categoria, Split

router = FastMCP("gastos")


# ── Helpers ──────────────────────────────────────────────────────────────────

def _find_miembro(session, nombre: str) -> Miembro | None:
    return (
        session.query(Miembro)
        .filter(Miembro.nombre.ilike(f"%{nombre}%"), Miembro.activo == True)
        .first()
    )


def _find_categoria(session, nombre: str) -> Categoria | None:
    cat = (
        session.query(Categoria)
        .filter(Categoria.nombre.ilike(f"%{nombre}%"))
        .first()
    )
    # fallback a "otros" si no encuentra
    return cat or session.query(Categoria).filter_by(nombre="otros").first()


# ── Resources ────────────────────────────────────────────────────────────────

@router.resource("finanzas://resumen/{mes}/{anio}")
def resumen_mes(mes: int, anio: int) -> str:
    """
    Resumen de gastos de un mes: total general, desglose por categoría
    y desglose por persona. Usar mes=0 y anio=0 para el mes actual.
    """
    hoy = date.today()
    mes  = mes  or hoy.month
    anio = anio or hoy.year

    with get_session() as session:
        gastos = (
            session.query(Gasto)
            .filter(
                extract("month", Gasto.fecha) == mes,
                extract("year",  Gasto.fecha) == anio,
            )
            .all()
        )

        if not gastos:
            return json.dumps({
                "mes": mes, "anio": anio, "total": 0,
                "mensaje": "No hay gastos registrados en ese período",
            }, ensure_ascii=False)

        total = sum(g.monto for g in gastos)

        por_categoria: dict[str, dict] = {}
        for g in gastos:
            key = g.categoria.nombre
            if key not in por_categoria:
                por_categoria[key] = {"icono": g.categoria.icono, "total": 0, "cantidad": 0}
            por_categoria[key]["total"]    += g.monto
            por_categoria[key]["cantidad"] += 1

        for k in por_categoria:
            por_categoria[k]["porcentaje"] = round(por_categoria[k]["total"] / total * 100, 1)
            por_categoria[k]["total"]      = round(por_categoria[k]["total"], 2)

        por_persona: dict[str, float] = {}
        for g in gastos:
            nombre = g.miembro.nombre
            por_persona[nombre] = round(por_persona.get(nombre, 0) + g.monto, 2)

        top = max(gastos, key=lambda g: g.monto)

        return json.dumps({
            "mes": mes,
            "anio": anio,
            "total": round(total, 2),
            "cantidad_gastos": len(gastos),
            "por_categoria": dict(sorted(por_categoria.items(), key=lambda x: x[1]["total"], reverse=True)),
            "por_persona":   dict(sorted(por_persona.items(),   key=lambda x: x[1],          reverse=True)),
            "gasto_mayor": {
                "id": top.id, "monto": top.monto,
                "descripcion": top.descripcion,
                "categoria": top.categoria.nombre,
                "quien": top.miembro.nombre,
                "fecha": str(top.fecha),
            },
        }, ensure_ascii=False)


@router.resource("finanzas://tendencias/{meses_atras}")
def tendencias(meses_atras: int) -> str:
    """
    Comparativa de gastos de los últimos N meses.
    Muestra totales y variación porcentual mes a mes.
    """
    hoy = date.today()

    with get_session() as session:
        meses = []
        for i in range(meses_atras - 1, -1, -1):
            ref   = hoy - relativedelta(months=i)
            total = (
                session.query(func.sum(Gasto.monto))
                .filter(
                    extract("month", Gasto.fecha) == ref.month,
                    extract("year",  Gasto.fecha) == ref.year,
                )
                .scalar() or 0.0
            )
            meses.append({
                "mes": ref.month, "anio": ref.year,
                "label": ref.strftime("%B %Y"),
                "total": round(total, 2),
            })

        for i in range(1, len(meses)):
            prev = meses[i - 1]["total"]
            curr = meses[i]["total"]
            if prev > 0:
                variacion = round((curr - prev) / prev * 100, 1)
                meses[i]["variacion_pct"] = variacion
                meses[i]["tendencia"] = (
                    "⬆️ subió"  if variacion >  5 else
                    "⬇️ bajó"   if variacion < -5 else
                    "➡️ estable"
                )
            else:
                meses[i]["variacion_pct"] = None
                meses[i]["tendencia"]     = "➡️ sin datos previos"

        promedio = sum(m["total"] for m in meses) / len(meses) if meses else 0

        return json.dumps({
            "meses": meses,
            "promedio_mensual": round(promedio, 2),
            "mes_mayor_gasto": max(meses, key=lambda m: m["total"])["label"] if meses else None,
        }, ensure_ascii=False)


@router.resource("finanzas://balance/{mes}/{anio}")
def balance_personas(mes: int, anio: int) -> str:
    """
    Cuánto gastó cada miembro de la familia en el mes
    y si tienen deudas pendientes de gastos divididos.
    """
    hoy  = date.today()
    mes  = mes  or hoy.month
    anio = anio or hoy.year

    with get_session() as session:
        miembros = session.query(Miembro).filter_by(activo=True).all()

        personas = []
        for m in miembros:
            gastado = (
                session.query(func.sum(Gasto.monto))
                .filter(
                    Gasto.miembro_id == m.id,
                    extract("month", Gasto.fecha) == mes,
                    extract("year",  Gasto.fecha) == anio,
                )
                .scalar() or 0.0
            )
            deuda = (
                session.query(func.sum(Split.monto_parte))
                .join(Gasto)
                .filter(
                    Split.deudor_id == m.id,
                    Split.saldado   == False,
                    extract("month", Gasto.fecha) == mes,
                    extract("year",  Gasto.fecha) == anio,
                )
                .scalar() or 0.0
            )
            personas.append({
                "nombre": m.nombre,
                "gastado": round(gastado, 2),
                "deuda_pendiente": round(deuda, 2),
            })

        personas.sort(key=lambda x: x["gastado"], reverse=True)
        total = sum(p["gastado"] for p in personas)

        return json.dumps({
            "mes": mes, "anio": anio,
            "personas": personas,
            "total_familiar": round(total, 2),
        }, ensure_ascii=False)


# ── Tools ────────────────────────────────────────────────────────────────────

@router.tool()
def add_gasto(
    monto: float,
    categoria: str,
    quien: str,
    tipo: str = "personal",
    descripcion: str = "",
    fecha: str = "",
) -> dict:
    """
    Registra un nuevo gasto familiar.
    Llamar cuando alguien mencione que gastó dinero en algo.

    Args:
        monto:       Importe del gasto (positivo).
        categoria:   Nombre de la categoría (supermercado, restaurante, transporte, etc).
        quien:       Nombre del miembro que realizó el gasto.
        tipo:        'personal' (solo del miembro) o 'hogar' (se divide
                     automáticamente entre todos los miembros activos).
        descripcion: Detalle opcional.
        fecha:       Fecha en formato YYYY-MM-DD. Omitir para usar hoy.
    """
    if monto <= 0:
        return {"error": "El monto debe ser mayor a 0"}

    fecha_obj = date.today()
    if fecha:
        try:
            fecha_obj = datetime.strptime(fecha, "%Y-%m-%d").date()
        except ValueError:
            return {"error": f"Formato de fecha inválido: '{fecha}'. Usar YYYY-MM-DD"}

    with get_session() as session:
        miembro = _find_miembro(session, quien)
        if not miembro:
            return {
                "error": f"No se encontró el miembro '{quien}'",
                "sugerencia": "Usá add_miembro para agregarlo primero",
            }

        cat   = _find_categoria(session, categoria)
        gasto = Gasto(
            miembro_id=miembro.id,
            categoria_id=cat.id,
            monto=round(monto, 2),
            tipo=tipo,
            descripcion=descripcion,
            fecha=fecha_obj,
        )
        session.add(gasto)
        session.flush()

        return {
            "ok": True,
            "gasto_id": gasto.id,
            "monto": gasto.monto,
            "categoria": cat.nombre,
            "icono": cat.icono,
            "quien": miembro.nombre,
            "tipo": gasto.tipo,
            "fecha": str(gasto.fecha),
            "descripcion": descripcion,
        }


@router.tool()
def delete_gasto(gasto_id: int) -> dict:
    """
    Elimina un gasto registrado por error.
    También elimina los splits asociados.

    Args:
        gasto_id: ID del gasto a eliminar.
    """
    with get_session() as session:
        gasto = session.get(Gasto, gasto_id)
        if not gasto:
            return {"error": f"No existe el gasto con id={gasto_id}"}

        info = {
            "ok": True,
            "eliminado": {
                "id": gasto.id,
                "monto": gasto.monto,
                "descripcion": gasto.descripcion,
                "fecha": str(gasto.fecha),
            },
        }
        session.delete(gasto)
        return info


@router.tool()
def split_gasto(
    monto: float,
    pagador: str,
    entre: list[str],
    categoria: str = "otros",
    descripcion: str = "",
) -> dict:
    """
    Registra un gasto compartido y lo divide en partes iguales
    entre los miembros indicados.

    Args:
        monto:       Monto total del gasto.
        pagador:     Nombre de quien pagó.
        entre:       Lista de nombres entre quienes se divide (incluir al pagador).
        categoria:   Categoría del gasto.
        descripcion: Descripción opcional.
    """
    if monto <= 0:
        return {"error": "El monto debe ser mayor a 0"}
    if len(entre) < 2:
        return {"error": "Se necesitan al menos 2 personas para dividir"}

    with get_session() as session:
        pagador_obj = _find_miembro(session, pagador)
        if not pagador_obj:
            return {"error": f"No se encontró el miembro '{pagador}'"}

        miembros_obj = []
        for nombre in entre:
            m = _find_miembro(session, nombre)
            if not m:
                return {"error": f"No se encontró el miembro '{nombre}'"}
            miembros_obj.append(m)

        cat   = _find_categoria(session, categoria)
        parte = round(monto / len(miembros_obj), 2)

        gasto = Gasto(
            miembro_id=pagador_obj.id,
            categoria_id=cat.id,
            monto=monto,
            descripcion=descripcion,
            es_split=True,
        )
        session.add(gasto)
        session.flush()

        splits_creados = []
        for m in miembros_obj:
            if m.id == pagador_obj.id:
                continue
            session.add(Split(gasto_id=gasto.id, deudor_id=m.id, monto_parte=parte))
            splits_creados.append({"quien": m.nombre, "debe": parte})

        return {
            "ok": True,
            "gasto_id": gasto.id,
            "total": monto,
            "pagador": pagador_obj.nombre,
            "parte_por_persona": parte,
            "deudas": splits_creados,
        }


@router.tool()
def get_resumen_mes(mes: int = 0, anio: int = 0) -> dict:
    """
    Devuelve el resumen de gastos de un mes: total, por categoría y por persona.
    Usar cuando pregunten cómo van los gastos, cuánto gastaron,
    cuánto se gastó en total, o pidan un resumen del mes.
    NO usar para registrar gastos nuevos.
    Args:
        mes:  Mes (1-12). Omitir para mes actual.
        anio: Año. Omitir para año actual.
    """
    return json.loads(resumen_mes(mes or date.today().month, anio or date.today().year))


@router.tool()
def get_balance_personas(mes: int = 0, anio: int = 0) -> dict:
    """
    Muestra cuánto gastó cada miembro de la familia y sus deudas pendientes.
    Usar cuando pregunten quién gastó más, cómo se distribuyen los gastos
    entre personas, o si alguien tiene deudas de gastos compartidos.

    Args:
        mes:  Mes (1-12). Omitir para mes actual.
        anio: Año. Omitir para año actual.
    """
    return json.loads(balance_personas(mes or date.today().month, anio or date.today().year))