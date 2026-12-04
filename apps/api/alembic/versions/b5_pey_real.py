"""real Pey charges: demo flag, provider reference, usage caps

Revision ID: b5_pey_real
Revises: b4_demo_cierre
Create Date: 2026-12-04

"""

from collections.abc import Sequence

from alembic import op
from sqlalchemy import text

revision: str = "b5_pey_real"
down_revision: str | None = "b4_demo_cierre"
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
    op.execute("SET ROLE menus_migrator")
    _exec_script(
        """
        ALTER TABLE businesses ADD COLUMN is_demo boolean NOT NULL DEFAULT false;
        ALTER TABLE payment_attempts ADD COLUMN checked_at timestamptz;
        ALTER TABLE payment_attempts ADD COLUMN detail text;
        CREATE UNIQUE INDEX payment_attempts_pey_ref_key
          ON payment_attempts (external_ref)
          WHERE provider = 'pey' AND external_ref IS NOT NULL;
        """
    )
    op.execute("RESET ROLE")
    _exec_script(
        """
        CREATE OR REPLACE FUNCTION payment_attempt_by_external_ref(p_ref text)
        RETURNS TABLE (
          id uuid,
          business_id uuid,
          order_id uuid,
          status text,
          amount_centavos integer,
          pey_account_id text,
          is_demo boolean
        )
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public
        AS $$
          SELECT pa.id, pa.business_id, pa.order_id, pa.status, pa.amount_centavos,
                 po.pey_account_id, b.is_demo
          FROM payment_attempts pa
          JOIN businesses b ON b.id = pa.business_id
          LEFT JOIN payout_accounts po ON po.business_id = pa.business_id
          WHERE pa.provider = 'pey' AND pa.external_ref = p_ref
        $$;

        CREATE OR REPLACE FUNCTION pey_push_usage(p_phone text)
        RETURNS TABLE (phone_count bigint, global_count bigint)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public
        AS $$
          SELECT count(*) FILTER (WHERE phone_number = p_phone), count(*)
          FROM payment_attempts
          WHERE provider = 'pey' AND created_at > now() - interval '1 hour'
        $$;

        REVOKE ALL ON FUNCTION payment_attempt_by_external_ref(text) FROM PUBLIC;
        REVOKE ALL ON FUNCTION pey_push_usage(text) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION payment_attempt_by_external_ref(text) TO menus_app;
        GRANT EXECUTE ON FUNCTION pey_push_usage(text) TO menus_app;
        """
    )


def downgrade() -> None:
    _exec_script(
        """
        DROP FUNCTION IF EXISTS pey_push_usage(text);
        DROP FUNCTION IF EXISTS payment_attempt_by_external_ref(text);
        DROP INDEX IF EXISTS payment_attempts_pey_ref_key;
        ALTER TABLE payment_attempts DROP COLUMN IF EXISTS detail;
        ALTER TABLE payment_attempts DROP COLUMN IF EXISTS checked_at;
        ALTER TABLE businesses DROP COLUMN IF EXISTS is_demo;
        """
    )
