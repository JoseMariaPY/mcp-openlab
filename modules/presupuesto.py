"""
Módulo presupuesto
──────────────────
Resources:
  finanzas://categorias              → categorías disponibles
  finanzas://presupuestos/{mes}/{anio} → presupuestos activos del mes

Tools:
  set_presupuesto   → definir o actualizar límite mensual
  check_presupuesto → verificar alertas de presupuesto
"""
import json
from datetime import date
from sqlalchemy import func, extract
from fastmcp import FastMCP

from db.models import get_session, Categoria, Presupuesto, Gasto

router = FastMCP("presupuesto")


# ── Resources ────────────────────────────────────────────────────────────────

@router.resource("finanzas://categorias")
def listar_categorias() -> str:
    """
    Lista todas las categorías de gasto disponibles con su icono y color.
    Consultar para saber qué categorías existen antes de registrar un gasto.
    """
    with get_session() as session:
        cats = session.query(Categoria).all()
        return json.dumps(
            [{"id": c.id, "nombre": c.nombre, "icono": c.icono, "color": c.color} for c in cats],
            ensure_ascii=False,
        )


@router.resource("finanzas://presupuestos/{mes}/{anio}")
def listar_presupuestos(mes: int, anio: int) -> str:
    """
    Presupuestos configurados para un mes dado con el gasto actual de cada categoría.
    Usar mes=0 y anio=0 para el mes actual.
    """
    hoy  = date.today()
    mes  = mes  or hoy.month
    anio = anio or hoy.year

    with get_session() as session:
        presupuestos = (
            session.query(Presupuesto)
            .filter_by(mes=mes, anio=anio)
            .all()
        )

        if not presupuestos:
            return json.dumps({
                "mes": mes, "anio": anio,
                "mensaje": "No hay presupuestos configurados para este mes",
            }, ensure_ascii=False)

        resultado = []
        for p in presupuestos:
            gastado = (
                session.query(func.sum(Gasto.monto))
                .filter(
                    Gasto.categoria_id == p.categoria_id,
                    extract("month", Gasto.fecha) == mes,
                    extract("year",  Gasto.fecha) == anio,
                )
                .scalar() or 0.0
            )
            resultado.append({
                "categoria": p.categoria.nombre,
                "icono": p.categoria.icono,
                "limite": p.limite,
                "gastado": round(gastado, 2),
                "disponible": round(p.limite - gastado, 2),
                "porcentaje": round(gastado / p.limite * 100, 1) if p.limite > 0 else 0,
            })

        return json.dumps(
            {"mes": mes, "anio": anio, "presupuestos": resultado},
            ensure_ascii=False,
        )


# ── Tools ────────────────────────────────────────────────────────────────────

@router.tool()
def set_presupuesto(
    categoria: str,
    limite: float,
    mes: int = 0,
    anio: int = 0,
) -> dict:
    """
    Define o actualiza el límite de gasto mensual para una categoría.
    Si ya existe un presupuesto para ese mes, lo actualiza.

    Args:
        categoria: Nombre de la categoría.
        limite:    Monto máximo permitido en el mes.
        mes:       Mes (1-12). Omitir para mes actual.
        anio:      Año. Omitir para año actual.
    """
    if limite <= 0:
        return {"error": "El límite debe ser mayor a 0"}

    hoy  = date.today()
    mes  = mes  or hoy.month
    anio = anio or hoy.year

    with get_session() as session:
        cat = session.query(Categoria).filter(
            Categoria.nombre.ilike(f"%{categoria}%")
        ).first()

        if not cat:
            disponibles = [c.nombre for c in session.query(Categoria).all()]
            return {
                "error": f"No se encontró la categoría '{categoria}'",
                "categorias_disponibles": disponibles,
            }

        existente = session.query(Presupuesto).filter_by(
            categoria_id=cat.id, mes=mes, anio=anio
        ).first()

        if existente:
            anterior = existente.limite
            existente.limite = round(limite, 2)
            return {
                "ok": True, "accion": "actualizado",
                "categoria": cat.nombre,
                "limite_anterior": anterior,
                "limite_nuevo": round(limite, 2),
                "mes": mes, "anio": anio,
            }

        session.add(Presupuesto(
            categoria_id=cat.id,
            limite=round(limite, 2),
            mes=mes, anio=anio,
        ))
        return {
            "ok": True, "accion": "creado",
            "categoria": cat.nombre, "icono": cat.icono,
            "limite": round(limite, 2),
            "mes": mes, "anio": anio,
        }


@router.tool()
def check_presupuesto(categoria: str = "", umbral: float = 0.8) -> dict:
    """
    Verifica si alguna categoría está cerca o superó su presupuesto del mes.
    Devuelve alertas ordenadas por porcentaje de uso.

    Args:
        categoria: Nombre de categoría específica. Vacío = todas.
        umbral:    Fracción para alertar (0.8 = alerta al 80%). Default 0.8.
    """
    hoy = date.today()

    with get_session() as session:
        query = session.query(Presupuesto).filter_by(mes=hoy.month, anio=hoy.year)
        if categoria:
            query = query.join(Categoria).filter(
                Categoria.nombre.ilike(f"%{categoria}%")
            )
        presupuestos = query.all()

        if not presupuestos:
            return {
                "mensaje": "No hay presupuestos configurados para este mes",
                "sugerencia": "Usá set_presupuesto para definir límites",
            }

        resultado = []
        for p in presupuestos:
            gastado = (
                session.query(func.sum(Gasto.monto))
                .filter(
                    Gasto.categoria_id == p.categoria_id,
                    extract("month", Gasto.fecha) == hoy.month,
                    extract("year",  Gasto.fecha) == hoy.year,
                )
                .scalar() or 0.0
            )
            pct = gastado / p.limite if p.limite > 0 else 0
            estado = (
                "🔴 SUPERADO"  if pct >= 1.0    else
                "🟡 EN ALERTA" if pct >= umbral else
                "🟢 OK"
            )
            resultado.append({
                "categoria": p.categoria.nombre,
                "icono": p.categoria.icono,
                "limite": p.limite,
                "gastado": round(gastado, 2),
                "disponible": round(p.limite - gastado, 2),
                "porcentaje": round(pct * 100, 1),
                "estado": estado,
            })

        resultado.sort(key=lambda x: x["porcentaje"], reverse=True)
        alertas = [r for r in resultado if "OK" not in r["estado"]]

        return {
            "mes": hoy.month, "anio": hoy.year,
            "categorias": resultado,
            "alertas": alertas,
            "hay_alertas": len(alertas) > 0,
        }
