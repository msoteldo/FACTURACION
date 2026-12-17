"""cuentas: usuarios, enlaces de invitación y perfiles fiscales por usuario

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-17
"""
from alembic import op
import sqlalchemy as sa


revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'usuarios',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('email', sa.String(length=254), nullable=False),
        sa.Column('password_hash', sa.String(length=200), nullable=True),
        sa.Column('admin', sa.Boolean(), nullable=False),
        sa.Column('activo', sa.Boolean(), nullable=False),
        sa.Column('version_sesion', sa.Integer(), nullable=False),
        sa.Column('creado', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('email'),
    )
    op.create_table(
        'enlaces',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('usuario_id', sa.Integer(), nullable=False),
        sa.Column('expira', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('token_hash'),
    )
    op.create_index('ix_enlaces_usuario_id', 'enlaces', ['usuario_id'])
    op.create_table(
        'perfiles',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('usuario_id', sa.Integer(), nullable=False),
        sa.Column('nombre', sa.String(length=100), nullable=False),
        sa.Column('predeterminado', sa.Boolean(), nullable=False),
        sa.Column('rfc', sa.String(length=13), nullable=False),
        sa.Column('cp', sa.String(length=5), nullable=False),
        sa.Column('razon_social', sa.String(length=300), nullable=False),
        sa.Column('calle', sa.String(length=200), nullable=False),
        sa.Column('num_ext', sa.String(length=50), nullable=False),
        sa.Column('num_int', sa.String(length=50), nullable=False),
        sa.Column('referencia', sa.String(length=200), nullable=False),
        sa.Column('estado', sa.String(length=100), nullable=False),
        sa.Column('municipio', sa.String(length=100), nullable=False),
        sa.Column('colonia', sa.String(length=100), nullable=False),
        sa.Column('email', sa.String(length=254), nullable=False),
        sa.Column('regimen_texto', sa.String(length=200), nullable=False),
        sa.Column('actualizado', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_perfiles_usuario_id', 'perfiles', ['usuario_id'])


def downgrade():
    op.drop_index('ix_perfiles_usuario_id', table_name='perfiles')
    op.drop_table('perfiles')
    op.drop_index('ix_enlaces_usuario_id', table_name='enlaces')
    op.drop_table('enlaces')
    op.drop_table('usuarios')
