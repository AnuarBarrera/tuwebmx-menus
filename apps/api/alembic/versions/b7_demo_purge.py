"""purge demo businesses after a day

Revision ID: b7_demo_purge
Revises: b6_login_codes
Create Date: 2026-12-06

"""

from collections.abc import Sequence

from alembic import op
from sqlalchemy import text

revision: str = "b7_demo_purge"
down_revision: str | None = "b6_login_codes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _exec_script(script: str) -> None:
    chunks: list[str] = []
    buffer: list[str] = []
    in_dollar = False
    for line in script.splitlines():
        if line.count("$$") % 2 == 1:
            in_dollar = not in_dollar
        buffer.append(line)
        if not in_dollar and line.rstrip().endswith(";"):
            statement = "\n".join(buffer).strip()
            if statement:
                chunks.append(statement)
            buffer = []
    if any(line.strip() for line in buffer):
        raise RuntimeError("SQL sin cerrar en la migración")
    for statement in chunks:
        op.execute(text(statement))


def upgrade() -> None:
    # La función la posee el superusuario de migración, como las demás SECURITY DEFINER:
    # la app no tiene permiso para ver ni borrar negocios ajenos.
    _exec_script(
        """
        CREATE OR REPLACE FUNCTION purge_demo_businesses(p_older_than interval)
        RETURNS SETOF uuid
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public
        AS $$
        DECLARE
          v_businesses uuid[];
          v_users uuid[];
        BEGIN
          IF p_older_than < interval '1 hour' THEN
            RAISE EXCEPTION 'purge_demo_businesses: p_older_than must be at least 1 hour';
          END IF;

          SELECT coalesce(array_agg(id), '{}') INTO v_businesses
          FROM businesses
          WHERE is_demo IS TRUE AND created_at < now() - p_older_than;

          IF cardinality(v_businesses) = 0 THEN
            RETURN;
          END IF;

          -- Solo los usuarios creados por /auth/demo; nunca una cuenta real.
          SELECT coalesce(array_agg(DISTINCT m.user_id), '{}') INTO v_users
          FROM memberships m
          JOIN users u ON u.id = m.user_id
          WHERE m.business_id = ANY (v_businesses) AND u.email LIKE '%@demo.invalid';

          DELETE FROM payment_events WHERE business_id = ANY (v_businesses);
          DELETE FROM payment_attempts WHERE business_id = ANY (v_businesses);
          DELETE FROM order_lines WHERE business_id = ANY (v_businesses);
          DELETE FROM orders WHERE business_id = ANY (v_businesses);
          UPDATE businesses SET logo_file_id = NULL WHERE id = ANY (v_businesses);
          UPDATE products SET image_file_id = NULL WHERE business_id = ANY (v_businesses);
          DELETE FROM products WHERE business_id = ANY (v_businesses);
          DELETE FROM businesses WHERE id = ANY (v_businesses);
          DELETE FROM users WHERE id = ANY (v_users);

          RETURN QUERY SELECT unnest(v_businesses);
        END
        $$;

        REVOKE ALL ON FUNCTION purge_demo_businesses(interval) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION purge_demo_businesses(interval) TO menus_app;
        """
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS purge_demo_businesses(interval)")
