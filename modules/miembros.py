"""
Módulo miembros
───────────────
Resources:
  finanzas://miembros   → lista de miembros activos

Tools:
  add_miembro           → agregar un miembro a la familia
"""
import json
from fastmcp import FastMCP
from db.models import get_session, Miembro

router = FastMCP("miembros")


# ── Resource ─────────────────────────────────────────────────────────────────

@router.resource("finanzas://miembros")
def listar_miembros() -> str:
    """
    Lista todos los miembros activos de la familia.
    Consultar antes de registrar gastos para verificar nombres disponibles.
    """
    with get_session() as session:
        miembros = session.query(Miembro).filter_by(activo=True).all()
        return json.dumps(
            [
                {
                    "id": m.id,
                    "nombre": m.nombre,
                    "whatsapp": m.whatsapp,
                    "creado_en": str(m.creado_en),
                }
                for m in miembros
            ],
            ensure_ascii=False,
        )


# ── Tool ─────────────────────────────────────────────────────────────────────

@router.tool()
def add_miembro(nombre: str, whatsapp: str = "") -> dict:
    """
    Agrega un nuevo miembro a la familia.
    Llamar antes de registrar gastos de alguien que no existe todavía.

    Args:
        nombre:   Nombre del miembro (ej: 'Juan', 'Ana').
        whatsapp: Número opcional (ej: +595981234567).
    """
    with get_session() as session:
        existente = session.query(Miembro).filter(
            Miembro.nombre.ilike(nombre)
        ).first()

        if existente:
            return {"error": f"Ya existe un miembro llamado '{nombre}'"}

        miembro = Miembro(nombre=nombre, whatsapp=whatsapp or None)
        session.add(miembro)
        session.flush()

        return {
            "ok": True,
            "id": miembro.id,
            "nombre": miembro.nombre,
        }
