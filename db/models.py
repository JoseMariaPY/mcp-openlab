from sqlalchemy import (
    create_engine, Column, Integer, String, Float,
    Boolean, Date, DateTime, ForeignKey, Text, event
)
from sqlalchemy.orm import DeclarativeBase, relationship, Session, sessionmaker
from sqlalchemy.sql import func
from contextlib import contextmanager
from datetime import date

import os
from dotenv import load_dotenv
load_dotenv()
DB_PATH = os.getenv("DB_PATH", str(Path(__file__).parent.parent / "finanzas.db"))
_engine = None


def get_engine():
    global _engine
    if _engine is None:
        _engine = create_engine(
            f"sqlite:///{DB_PATH}",
            echo=False,
            connect_args={"check_same_thread": False},
        )
        # Habilita foreign keys en SQLite
        @event.listens_for(_engine, "connect")
        def set_fk(conn, _):
            conn.execute("PRAGMA foreign_keys=ON")
    return _engine


@contextmanager
def get_session():
    """Context manager para sesiones — siempre cierra correctamente."""
    Session_ = sessionmaker(bind=get_engine())
    session = Session_()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


# ── Modelos ──────────────────────────────────────────────────────────────────

class Base(DeclarativeBase):
    pass


class Miembro(Base):
    __tablename__ = "miembros"

    id        = Column(Integer, primary_key=True)
    nombre    = Column(String(100), nullable=False)
    whatsapp  = Column(String(20), nullable=True)
    activo    = Column(Boolean, default=True)
    creado_en = Column(DateTime, default=func.now())

    gastos = relationship("Gasto", back_populates="miembro")
    splits = relationship("Split", foreign_keys="Split.deudor_id", back_populates="deudor")


class Categoria(Base):
    __tablename__ = "categorias"

    id     = Column(Integer, primary_key=True)
    nombre = Column(String(50), nullable=False, unique=True)
    icono  = Column(String(10), default="💰")
    color  = Column(String(7),  default="#00d4ff")

    gastos       = relationship("Gasto", back_populates="categoria")
    presupuestos = relationship("Presupuesto", back_populates="categoria")


class Gasto(Base):
    __tablename__ = "gastos"

    id           = Column(Integer, primary_key=True)
    miembro_id   = Column(Integer, ForeignKey("miembros.id"),   nullable=False)
    categoria_id = Column(Integer, ForeignKey("categorias.id"), nullable=False)
    monto        = Column(Float,   nullable=False)
    descripcion  = Column(Text,    nullable=True)
    tipo         = Column(String(20), default="personal")
    fecha        = Column(Date,    default=date.today, index=True)
    es_split     = Column(Boolean, default=False)
    creado_en    = Column(DateTime, default=func.now())

    miembro   = relationship("Miembro",   back_populates="gastos")
    categoria = relationship("Categoria", back_populates="gastos")
    splits    = relationship("Split", back_populates="gasto", cascade="all, delete-orphan")


class Presupuesto(Base):
    __tablename__ = "presupuestos"

    id           = Column(Integer, primary_key=True)
    categoria_id = Column(Integer, ForeignKey("categorias.id"), nullable=False)
    limite       = Column(Float,   nullable=False)
    mes          = Column(Integer, nullable=False, index=True)
    anio         = Column(Integer, nullable=False, index=True)

    categoria = relationship("Categoria", back_populates="presupuestos")


class Split(Base):
    __tablename__ = "splits"

    id          = Column(Integer, primary_key=True)
    gasto_id    = Column(Integer, ForeignKey("gastos.id"),    nullable=False)
    deudor_id   = Column(Integer, ForeignKey("miembros.id"),  nullable=False)
    monto_parte = Column(Float,   nullable=False)
    saldado     = Column(Boolean, default=False)

    gasto  = relationship("Gasto",   back_populates="splits")
    deudor = relationship("Miembro", foreign_keys=[deudor_id], back_populates="splits")


# ── Init & Seed ──────────────────────────────────────────────────────────────

def init_db():
    engine = get_engine()
    Base.metadata.create_all(engine)
    with get_session() as session:
        if session.query(Categoria).count() == 0:
            _seed(session)


def _seed(session):
    categorias = [
        Categoria(nombre="supermercado",    icono="🛒", color="#10b981"),
        Categoria(nombre="restaurante",     icono="🍕", color="#f59e0b"),
        Categoria(nombre="transporte",      icono="🚗", color="#3b82f6"),
        Categoria(nombre="salud",           icono="💊", color="#ef4444"),
        Categoria(nombre="entretenimiento", icono="🎬", color="#8b5cf6"),
        Categoria(nombre="servicios",       icono="💡", color="#06b6d4"),
        Categoria(nombre="ropa",            icono="👕", color="#ec4899"),
        Categoria(nombre="otros",           icono="📦", color="#64748b"),
    ]
    session.add_all(categorias)
    print("DB inicializada con categorías por defecto")
