"""
MCP SERVER - OPENLAB
Fase 1: transporte stdio para Claude Desktop
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from fastmcp import FastMCP
from db.models import init_db
from modules import gastos, miembros, presupuesto

# ── Init DB ──────────────────────────────────────────────────────────────────
init_db()

# ── Server principal ─────────────────────────────────────────────────────────
mcp = FastMCP("finanzas-familiar")

mcp.mount(gastos.router, namespace="gastos")
mcp.mount(miembros.router, namespace="miembros")
mcp.mount(presupuesto.router, namespace="presupuesto")

# ── Entry point ──────────────────────────────────────────────────────────────
if __name__ == "__main__":
    mcp.run()  # stdio por defecto — perfecto para Claude Desktop
