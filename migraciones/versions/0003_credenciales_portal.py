"""credenciales_portal: cuenta de cada usuario en el portal de un comercio (OXXO)

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-17
"""
from alembic import op
import sqlalchemy as sa


revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'credenciales_portal',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('usuario_id', sa.Integer(), nullable=False),
        sa.Column('portal', sa.String(length=20), nullable=False),
        sa.Column('usuario', sa.String(length=254), nullable=False),
        sa.Column('password_cifrada', sa.String(length=1000), nullable=False),
        sa.Column('actualizado', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('usuario_id', 'portal', name='credencial_por_portal'),
    )
    op.create_index('ix_credenciales_portal_usuario_id', 'credenciales_portal', ['usuario_id'])


def downgrade():
    op.drop_index('ix_credenciales_portal_usuario_id', table_name='credenciales_portal')
    op.drop_table('credenciales_portal')
