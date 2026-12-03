"""roles, order numbers, cash, and payout accounts

Revision ID: b4_demo_cierre
Revises: b3_orders_payments
Create Date: 2026-12-03

"""

from collections.abc import Sequence

from alembic import op
from sqlalchemy import text

revision: str = "b4_demo_cierre"
down_revision: str | None = "b3_orders_payments"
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
        DO $$
        DECLARE
          role_check text;
          provider_check text;
        BEGIN
          SELECT con.conname INTO role_check
          FROM pg_constraint con
          JOIN pg_class rel ON rel.oid = con.conrelid
          JOIN pg_namespace nsp ON nsp.oid = rel.relnamespace
          WHERE nsp.nspname = 'public'
            AND rel.relname = 'memberships'
            AND con.contype = 'c'
            AND pg_get_constraintdef(con.oid) LIKE '%operator%';
          IF role_check IS NULL THEN
            RAISE EXCEPTION 'membership role check not found';
          END IF;
          EXECUTE format('ALTER TABLE memberships DROP CONSTRAINT %I', role_check);

          SELECT con.conname INTO provider_check
          FROM pg_constraint con
          JOIN pg_class rel ON rel.oid = con.conrelid
          JOIN pg_namespace nsp ON nsp.oid = rel.relnamespace
          WHERE nsp.nspname = 'public'
            AND rel.relname = 'payment_attempts'
            AND con.contype = 'c'
            AND pg_get_constraintdef(con.oid) LIKE '%pey%';
          IF provider_check IS NULL THEN
            RAISE EXCEPTION 'payment provider check not found';
          END IF;
          EXECUTE format('ALTER TABLE payment_attempts DROP CONSTRAINT %I', provider_check);
        END $$;

        ALTER TABLE memberships DISABLE ROW LEVEL SECURITY;
        UPDATE memberships SET role = 'cocina' WHERE role = 'operator';
        ALTER TABLE memberships ENABLE ROW LEVEL SECURITY;
        ALTER TABLE memberships FORCE ROW LEVEL SECURITY;

        ALTER TABLE memberships
          ADD CONSTRAINT memberships_role_check
          CHECK (role IN ('owner', 'caja', 'cocina'));

        ALTER TABLE payment_attempts
          ADD CONSTRAINT payment_attempts_provider_check
          CHECK (provider IN ('fake', 'pey', 'cash'));

        ALTER TABLE payment_attempts
          ADD COLUMN phone_number text;

        ALTER TABLE payment_attempts
          ADD CONSTRAINT payment_attempts_phone_number_check
          CHECK (phone_number IS NULL OR phone_number ~ '^[0-9]{10}$');

        ALTER TABLE orders ADD COLUMN service_date date;
        ALTER TABLE orders ADD COLUMN order_number integer;

        ALTER TABLE orders DISABLE ROW LEVEL SECURITY;
        ALTER TABLE businesses DISABLE ROW LEVEL SECURITY;
        UPDATE orders AS o
        SET service_date = (o.created_at AT TIME ZONE b.timezone)::date
        FROM businesses AS b
        WHERE o.business_id = b.id
          AND o.service_date IS NULL;

        WITH numbered AS (
          SELECT id,
                 row_number() OVER (
                   PARTITION BY business_id, service_date
                   ORDER BY created_at, id
                 ) AS order_number
          FROM orders
        )
        UPDATE orders AS o
        SET order_number = numbered.order_number
        FROM numbered
        WHERE o.id = numbered.id
          AND o.order_number IS NULL;
        ALTER TABLE orders ENABLE ROW LEVEL SECURITY;
        ALTER TABLE orders FORCE ROW LEVEL SECURITY;
        ALTER TABLE businesses ENABLE ROW LEVEL SECURITY;
        ALTER TABLE businesses FORCE ROW LEVEL SECURITY;

        ALTER TABLE orders ALTER COLUMN service_date SET NOT NULL;
        ALTER TABLE orders ALTER COLUMN order_number SET NOT NULL;
        ALTER TABLE orders
          ADD CONSTRAINT orders_order_number_check CHECK (order_number >= 1);
        ALTER TABLE orders
          ADD CONSTRAINT orders_service_number_key
          UNIQUE (business_id, service_date, order_number);

        CREATE TABLE payout_accounts (
          id uuid PRIMARY KEY,
          business_id uuid NOT NULL UNIQUE REFERENCES businesses (id) ON DELETE CASCADE,
          alias text NOT NULL,
          legal_name text NOT NULL,
          clabe text NOT NULL CHECK (clabe ~ '^[0-9]{18}$'),
          entity text NOT NULL CHECK (entity IN ('BUSINESS', 'PERSON')),
          tax_id text,
          pey_account_id text,
          codi_status text NOT NULL CHECK (
            codi_status IN ('stored', 'pending', 'processing', 'active', 'error')
          ),
          created_at timestamptz NOT NULL DEFAULT now(),
          updated_at timestamptz NOT NULL DEFAULT now()
        );

        ALTER TABLE payout_accounts ENABLE ROW LEVEL SECURITY;
        ALTER TABLE payout_accounts FORCE ROW LEVEL SECURITY;

        CREATE POLICY payout_accounts_member ON payout_accounts
          FOR ALL
          USING (business_id = app_business_id() AND app_access() = 'member')
          WITH CHECK (business_id = app_business_id() AND app_access() = 'member');
        """
    )
    op.execute("RESET ROLE")
    _exec_script(
        """
        DROP FUNCTION IF EXISTS order_by_public_token(text);

        CREATE OR REPLACE FUNCTION order_by_public_token(p_token text)
        RETURNS TABLE (
          id uuid,
          business_id uuid,
          status text,
          total_centavos integer,
          currency text,
          customer_alias text,
          service_ref text,
          order_number integer
        )
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public
        AS $$
          SELECT id, business_id, status, total_centavos, currency,
                 customer_alias, service_ref, order_number
          FROM orders
          WHERE public_token = p_token
        $$;

        REVOKE ALL ON FUNCTION order_by_public_token(text) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION order_by_public_token(text) TO menus_app;
        GRANT SELECT, INSERT, UPDATE, DELETE ON payout_accounts TO menus_app;
        """
    )


def downgrade() -> None:
    _exec_script(
        """
        DROP FUNCTION IF EXISTS order_by_public_token(text);

        CREATE OR REPLACE FUNCTION order_by_public_token(p_token text)
        RETURNS TABLE (
          id uuid,
          business_id uuid,
          status text,
          total_centavos integer,
          currency text,
          customer_alias text,
          service_ref text
        )
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public
        AS $$
          SELECT id, business_id, status, total_centavos, currency, customer_alias, service_ref
          FROM orders
          WHERE public_token = p_token
        $$;

        REVOKE ALL ON FUNCTION order_by_public_token(text) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION order_by_public_token(text) TO menus_app;
        """
    )
    op.execute("SET ROLE menus_migrator")
    _exec_script(
        """
        DROP TABLE IF EXISTS payout_accounts;

        ALTER TABLE payment_attempts DROP CONSTRAINT IF EXISTS payment_attempts_phone_number_check;
        ALTER TABLE payment_attempts DROP COLUMN IF EXISTS phone_number;
        UPDATE payment_attempts SET provider = 'fake' WHERE provider = 'cash';
        ALTER TABLE payment_attempts DROP CONSTRAINT IF EXISTS payment_attempts_provider_check;
        ALTER TABLE payment_attempts
          ADD CONSTRAINT payment_attempts_provider_check
          CHECK (provider IN ('fake', 'pey'));

        ALTER TABLE orders DROP CONSTRAINT IF EXISTS orders_service_number_key;
        ALTER TABLE orders DROP CONSTRAINT IF EXISTS orders_order_number_check;
        ALTER TABLE orders DROP COLUMN IF EXISTS order_number;
        ALTER TABLE orders DROP COLUMN IF EXISTS service_date;

        ALTER TABLE memberships DROP CONSTRAINT IF EXISTS memberships_role_check;
        UPDATE memberships SET role = 'operator' WHERE role <> 'owner';
        ALTER TABLE memberships
          ADD CONSTRAINT memberships_role_check
          CHECK (role IN ('owner', 'operator'));
        """
    )
    op.execute("RESET ROLE")
