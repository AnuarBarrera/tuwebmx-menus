"""orders, payment attempts, and events

Revision ID: b3_orders_payments
Revises: b2_menu_imports
Create Date: 2026-12-02

"""

from collections.abc import Sequence

from alembic import op
from sqlalchemy import text

revision: str = "b3_orders_payments"
down_revision: str | None = "b2_menu_imports"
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
        CREATE TABLE orders (
          id uuid PRIMARY KEY,
          business_id uuid NOT NULL REFERENCES businesses (id),
          public_token text NOT NULL UNIQUE,
          status text NOT NULL CHECK (
            status IN ('awaiting_payment', 'paid', 'preparing', 'ready', 'completed', 'cancelled')
          ),
          total_centavos integer NOT NULL CHECK (total_centavos >= 0),
          currency char(3) NOT NULL DEFAULT 'MXN' CHECK (currency = 'MXN'),
          customer_alias text,
          service_ref text,
          idempotency_key text NOT NULL,
          created_at timestamptz NOT NULL DEFAULT now(),
          updated_at timestamptz NOT NULL DEFAULT now(),
          UNIQUE (business_id, idempotency_key)
        );

        CREATE TABLE order_lines (
          id uuid PRIMARY KEY,
          order_id uuid NOT NULL REFERENCES orders (id) ON DELETE CASCADE,
          business_id uuid NOT NULL REFERENCES businesses (id),
          product_id uuid,
          name text NOT NULL,
          unit_price_centavos integer NOT NULL CHECK (unit_price_centavos >= 0),
          quantity integer NOT NULL CHECK (quantity > 0),
          subtotal_centavos integer NOT NULL CHECK (subtotal_centavos >= 0),
          CHECK (subtotal_centavos = unit_price_centavos * quantity)
        );

        CREATE TABLE payment_attempts (
          id uuid PRIMARY KEY,
          business_id uuid NOT NULL REFERENCES businesses (id),
          order_id uuid NOT NULL REFERENCES orders (id),
          provider text NOT NULL CHECK (provider IN ('fake', 'pey')),
          external_ref text,
          amount_centavos integer NOT NULL CHECK (amount_centavos >= 0),
          currency char(3) NOT NULL DEFAULT 'MXN' CHECK (currency = 'MXN'),
          status text NOT NULL CHECK (
            status IN ('created', 'pending', 'confirmed', 'failed', 'expired', 'unknown')
          ),
          idempotency_key text NOT NULL,
          qr_payload text,
          expires_at timestamptz,
          created_at timestamptz NOT NULL DEFAULT now(),
          updated_at timestamptz NOT NULL DEFAULT now(),
          UNIQUE (business_id, idempotency_key)
        );

        CREATE TABLE payment_events (
          id uuid PRIMARY KEY,
          business_id uuid NOT NULL REFERENCES businesses (id),
          attempt_id uuid NOT NULL REFERENCES payment_attempts (id),
          provider text NOT NULL,
          dedupe_key text NOT NULL UNIQUE,
          status text NOT NULL,
          created_at timestamptz NOT NULL DEFAULT now()
        );

        ALTER TABLE orders ENABLE ROW LEVEL SECURITY;
        ALTER TABLE orders FORCE ROW LEVEL SECURITY;
        ALTER TABLE order_lines ENABLE ROW LEVEL SECURITY;
        ALTER TABLE order_lines FORCE ROW LEVEL SECURITY;
        ALTER TABLE payment_attempts ENABLE ROW LEVEL SECURITY;
        ALTER TABLE payment_attempts FORCE ROW LEVEL SECURITY;
        ALTER TABLE payment_events ENABLE ROW LEVEL SECURITY;
        ALTER TABLE payment_events FORCE ROW LEVEL SECURITY;

        CREATE POLICY orders_member ON orders
          FOR ALL
          USING (business_id = app_business_id() AND app_access() = 'member')
          WITH CHECK (business_id = app_business_id() AND app_access() = 'member');
        CREATE POLICY orders_checkout_insert ON orders
          FOR INSERT
          WITH CHECK (business_id = app_business_id() AND app_access() = 'checkout');
        CREATE POLICY orders_checkout_update ON orders
          FOR UPDATE
          USING (business_id = app_business_id() AND app_access() = 'checkout')
          WITH CHECK (business_id = app_business_id() AND app_access() = 'checkout');

        CREATE POLICY order_lines_member ON order_lines
          FOR ALL
          USING (business_id = app_business_id() AND app_access() = 'member')
          WITH CHECK (business_id = app_business_id() AND app_access() = 'member');
        CREATE POLICY order_lines_checkout_insert ON order_lines
          FOR INSERT
          WITH CHECK (business_id = app_business_id() AND app_access() = 'checkout');

        CREATE POLICY payment_attempts_member ON payment_attempts
          FOR ALL
          USING (business_id = app_business_id() AND app_access() = 'member')
          WITH CHECK (business_id = app_business_id() AND app_access() = 'member');
        CREATE POLICY payment_attempts_checkout ON payment_attempts
          FOR ALL
          USING (business_id = app_business_id() AND app_access() = 'checkout')
          WITH CHECK (business_id = app_business_id() AND app_access() = 'checkout');

        CREATE POLICY payment_events_member ON payment_events
          FOR ALL
          USING (business_id = app_business_id() AND app_access() = 'member')
          WITH CHECK (business_id = app_business_id() AND app_access() = 'member');
        CREATE POLICY payment_events_checkout ON payment_events
          FOR INSERT
          WITH CHECK (business_id = app_business_id() AND app_access() = 'checkout');
        """
    )
    op.execute("RESET ROLE")
    _exec_script(
        """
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

        CREATE OR REPLACE FUNCTION order_lines_by_token(p_token text)
        RETURNS TABLE (
          name text,
          quantity integer,
          unit_price_centavos integer,
          subtotal_centavos integer
        )
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public
        AS $$
          SELECT ol.name, ol.quantity, ol.unit_price_centavos, ol.subtotal_centavos
          FROM order_lines ol
          JOIN orders o ON o.id = ol.order_id
          WHERE o.public_token = p_token
          ORDER BY ol.name
        $$;

        REVOKE ALL ON FUNCTION order_by_public_token(text) FROM PUBLIC;
        REVOKE ALL ON FUNCTION order_lines_by_token(text) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION order_by_public_token(text) TO menus_app;
        GRANT EXECUTE ON FUNCTION order_lines_by_token(text) TO menus_app;
        GRANT SELECT, INSERT, UPDATE, DELETE ON orders, order_lines, payment_attempts, payment_events TO menus_app;
        """
    )


def downgrade() -> None:
    _exec_script(
        """
        DROP FUNCTION IF EXISTS order_lines_by_token(text);
        DROP FUNCTION IF EXISTS order_by_public_token(text);
        DROP TABLE IF EXISTS payment_events;
        DROP TABLE IF EXISTS payment_attempts;
        DROP TABLE IF EXISTS order_lines;
        DROP TABLE IF EXISTS orders;
        """
    )
