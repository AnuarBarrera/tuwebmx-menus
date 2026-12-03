"""tenant, catalog, hours, and files

Revision ID: b1_tenant_catalog
Revises: b0_baseline
Create Date: 2026-12-02

"""

import os
from collections.abc import Sequence

from sqlalchemy import text

from alembic import op

revision: str = "b1_tenant_catalog"
down_revision: str | None = "b0_baseline"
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


def _ensure_role(name: str, password: str) -> None:
    conn = op.get_bind()
    exists = conn.execute(
        text("SELECT 1 FROM pg_roles WHERE rolname = :name"),
        {"name": name},
    ).first()
    verb = "ALTER ROLE" if exists else "CREATE ROLE"
    quoted = password.replace("'", "''")
    op.execute(
        f"{verb} {name} LOGIN PASSWORD '{quoted}' "
        "NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE"
    )


def upgrade() -> None:
    password = os.environ.get("APP_DB_PASSWORD", "change-me")
    _ensure_role("menus_migrator", password)
    _ensure_role("menus_app", password)
    op.execute("GRANT USAGE, CREATE ON SCHEMA public TO menus_migrator")
    op.execute("GRANT USAGE ON SCHEMA public TO menus_app")
    _exec_script(
        """
        DO $$
        BEGIN
          EXECUTE format(
            'GRANT CONNECT ON DATABASE %I TO menus_app, menus_migrator',
            current_database()
          );
        END
        $$;
        CREATE OR REPLACE FUNCTION app_business_id() RETURNS uuid
        LANGUAGE sql STABLE AS $$
          SELECT NULLIF(current_setting('app.business_id', true), '')::uuid
        $$;
        CREATE OR REPLACE FUNCTION app_user_id() RETURNS uuid
        LANGUAGE sql STABLE AS $$
          SELECT NULLIF(current_setting('app.user_id', true), '')::uuid
        $$;
        CREATE OR REPLACE FUNCTION app_access() RETURNS text
        LANGUAGE sql STABLE AS $$
          SELECT COALESCE(NULLIF(current_setting('app.access', true), ''), '')
        $$;
        """
    )
    op.execute("SET ROLE menus_migrator")
    _exec_script(
        """
        CREATE TABLE users (
          id uuid PRIMARY KEY,
          email text NOT NULL UNIQUE,
          password_hash text NOT NULL,
          status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'disabled')),
          created_at timestamptz NOT NULL DEFAULT now(),
          updated_at timestamptz NOT NULL DEFAULT now()
        );

        CREATE TABLE sessions (
          id uuid PRIMARY KEY,
          user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
          expires_at timestamptz NOT NULL,
          revoked_at timestamptz,
          csrf_token_hash text NOT NULL,
          created_at timestamptz NOT NULL DEFAULT now()
        );

        CREATE TABLE auth_attempts (
          id uuid PRIMARY KEY,
          email text NOT NULL,
          created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX auth_attempts_email_created_idx ON auth_attempts (email, created_at);

        CREATE TABLE businesses (
          id uuid PRIMARY KEY,
          slug text NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9]+(?:-[a-z0-9]+)*$'),
          name text NOT NULL CHECK (char_length(btrim(name)) > 0),
          timezone text NOT NULL,
          currency char(3) NOT NULL DEFAULT 'MXN' CHECK (currency = 'MXN'),
          status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'disabled')),
          address text,
          maps_url text,
          is_manually_closed boolean NOT NULL DEFAULT false,
          logo_file_id uuid,
          created_at timestamptz NOT NULL DEFAULT now(),
          updated_at timestamptz NOT NULL DEFAULT now()
        );

        CREATE TABLE memberships (
          id uuid PRIMARY KEY,
          user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
          business_id uuid NOT NULL REFERENCES businesses (id) ON DELETE CASCADE,
          role text NOT NULL CHECK (role IN ('owner', 'operator')),
          created_at timestamptz NOT NULL DEFAULT now(),
          UNIQUE (user_id, business_id)
        );
        CREATE INDEX memberships_user_idx ON memberships (user_id);

        CREATE TABLE business_hours (
          id uuid PRIMARY KEY,
          business_id uuid NOT NULL REFERENCES businesses (id) ON DELETE CASCADE,
          weekday smallint NOT NULL CHECK (weekday BETWEEN 0 AND 6),
          opens_local time NOT NULL,
          closes_local time NOT NULL,
          position smallint NOT NULL DEFAULT 0,
          CHECK (opens_local <> closes_local)
        );

        CREATE TABLE categories (
          id uuid PRIMARY KEY,
          business_id uuid NOT NULL REFERENCES businesses (id) ON DELETE CASCADE,
          name text NOT NULL CHECK (char_length(btrim(name)) > 0),
          position integer NOT NULL DEFAULT 0,
          created_at timestamptz NOT NULL DEFAULT now(),
          UNIQUE (id, business_id)
        );

        CREATE TABLE stored_files (
          id uuid PRIMARY KEY,
          business_id uuid NOT NULL REFERENCES businesses (id) ON DELETE CASCADE,
          storage_key text NOT NULL,
          mime text NOT NULL,
          byte_size integer NOT NULL CHECK (byte_size > 0),
          public boolean NOT NULL DEFAULT false,
          created_at timestamptz NOT NULL DEFAULT now(),
          UNIQUE (business_id, storage_key)
        );

        ALTER TABLE businesses
          ADD CONSTRAINT businesses_logo_file_fk
          FOREIGN KEY (logo_file_id) REFERENCES stored_files (id) ON DELETE SET NULL
          DEFERRABLE INITIALLY DEFERRED;

        CREATE TABLE products (
          id uuid PRIMARY KEY,
          business_id uuid NOT NULL REFERENCES businesses (id) ON DELETE CASCADE,
          category_id uuid NOT NULL,
          name text NOT NULL CHECK (char_length(btrim(name)) > 0),
          description text,
          price_centavos integer NOT NULL CHECK (price_centavos >= 0),
          disponible boolean NOT NULL DEFAULT true,
          publicado boolean NOT NULL DEFAULT false,
          position integer NOT NULL DEFAULT 0,
          image_file_id uuid,
          created_at timestamptz NOT NULL DEFAULT now(),
          updated_at timestamptz NOT NULL DEFAULT now(),
          FOREIGN KEY (category_id, business_id)
            REFERENCES categories (id, business_id),
          FOREIGN KEY (image_file_id) REFERENCES stored_files (id) ON DELETE SET NULL
        );

        ALTER TABLE businesses ENABLE ROW LEVEL SECURITY;
        ALTER TABLE businesses FORCE ROW LEVEL SECURITY;
        ALTER TABLE memberships ENABLE ROW LEVEL SECURITY;
        ALTER TABLE memberships FORCE ROW LEVEL SECURITY;
        ALTER TABLE business_hours ENABLE ROW LEVEL SECURITY;
        ALTER TABLE business_hours FORCE ROW LEVEL SECURITY;
        ALTER TABLE categories ENABLE ROW LEVEL SECURITY;
        ALTER TABLE categories FORCE ROW LEVEL SECURITY;
        ALTER TABLE products ENABLE ROW LEVEL SECURITY;
        ALTER TABLE products FORCE ROW LEVEL SECURITY;
        ALTER TABLE stored_files ENABLE ROW LEVEL SECURITY;
        ALTER TABLE stored_files FORCE ROW LEVEL SECURITY;

        CREATE POLICY businesses_member ON businesses
          FOR ALL
          USING (id = app_business_id() AND app_access() = 'member')
          WITH CHECK (id = app_business_id() AND app_access() = 'member');
        CREATE POLICY businesses_public_select ON businesses
          FOR SELECT
          USING (id = app_business_id() AND app_access() = 'public' AND status = 'active');

        CREATE POLICY memberships_member ON memberships
          FOR ALL
          USING (business_id = app_business_id() AND app_access() = 'member')
          WITH CHECK (business_id = app_business_id() AND app_access() = 'member');

        CREATE POLICY hours_member ON business_hours
          FOR ALL
          USING (business_id = app_business_id() AND app_access() = 'member')
          WITH CHECK (business_id = app_business_id() AND app_access() = 'member');
        CREATE POLICY hours_public ON business_hours
          FOR SELECT
          USING (business_id = app_business_id() AND app_access() = 'public');

        CREATE POLICY categories_member ON categories
          FOR ALL
          USING (business_id = app_business_id() AND app_access() = 'member')
          WITH CHECK (business_id = app_business_id() AND app_access() = 'member');
        CREATE POLICY categories_public ON categories
          FOR SELECT
          USING (business_id = app_business_id() AND app_access() = 'public');

        CREATE POLICY products_member ON products
          FOR ALL
          USING (business_id = app_business_id() AND app_access() = 'member')
          WITH CHECK (business_id = app_business_id() AND app_access() = 'member');
        CREATE POLICY products_public ON products
          FOR SELECT
          USING (
            business_id = app_business_id()
            AND app_access() = 'public'
            AND publicado IS TRUE
          );

        CREATE POLICY files_member ON stored_files
          FOR ALL
          USING (business_id = app_business_id() AND app_access() = 'member')
          WITH CHECK (business_id = app_business_id() AND app_access() = 'member');
        CREATE POLICY files_public ON stored_files
          FOR SELECT
          USING (
            business_id = app_business_id()
            AND app_access() = 'public'
            AND public IS TRUE
          );
        """
    )
    op.execute("RESET ROLE")
    _exec_script(
        """
        CREATE OR REPLACE FUNCTION business_count() RETURNS bigint
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public
        AS $$ SELECT count(*) FROM businesses $$;

        CREATE OR REPLACE FUNCTION resolve_public_business(p_slug text) RETURNS uuid
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public
        AS $$
          SELECT id FROM businesses WHERE slug = p_slug AND status = 'active'
        $$;

        CREATE OR REPLACE FUNCTION memberships_for_user(p_user uuid)
        RETURNS TABLE (business_id uuid, role text, slug text, name text)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public
        AS $$
          SELECT m.business_id, m.role, b.slug, b.name
          FROM memberships m
          JOIN businesses b ON b.id = m.business_id
          WHERE m.user_id = p_user
        $$;

        CREATE OR REPLACE FUNCTION public_file_for_download(p_id uuid)
        RETURNS TABLE (storage_key text, mime text, business_id uuid)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public
        AS $$
          SELECT storage_key, mime, business_id
          FROM stored_files
          WHERE id = p_id AND public IS TRUE
        $$;

        REVOKE ALL ON FUNCTION business_count() FROM PUBLIC;
        REVOKE ALL ON FUNCTION resolve_public_business(text) FROM PUBLIC;
        REVOKE ALL ON FUNCTION memberships_for_user(uuid) FROM PUBLIC;
        REVOKE ALL ON FUNCTION public_file_for_download(uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION business_count() TO menus_app;
        GRANT EXECUTE ON FUNCTION resolve_public_business(text) TO menus_app;
        GRANT EXECUTE ON FUNCTION memberships_for_user(uuid) TO menus_app;
        GRANT EXECUTE ON FUNCTION public_file_for_download(uuid) TO menus_app;
        GRANT EXECUTE ON FUNCTION app_business_id() TO menus_app;
        GRANT EXECUTE ON FUNCTION app_user_id() TO menus_app;
        GRANT EXECUTE ON FUNCTION app_access() TO menus_app;

        GRANT SELECT, INSERT, UPDATE ON users, sessions TO menus_app;
        GRANT SELECT, INSERT ON auth_attempts TO menus_app;
        GRANT SELECT, INSERT, UPDATE, DELETE ON
          businesses, memberships, business_hours, categories, products, stored_files
          TO menus_app;
        """
    )


def downgrade() -> None:
    _exec_script(
        """
        DROP FUNCTION IF EXISTS public_file_for_download(uuid);
        DROP FUNCTION IF EXISTS memberships_for_user(uuid);
        DROP FUNCTION IF EXISTS resolve_public_business(text);
        DROP FUNCTION IF EXISTS business_count();
        DROP TABLE IF EXISTS products;
        DROP TABLE IF EXISTS stored_files;
        DROP TABLE IF EXISTS categories;
        DROP TABLE IF EXISTS business_hours;
        DROP TABLE IF EXISTS memberships;
        DROP TABLE IF EXISTS businesses;
        DROP TABLE IF EXISTS auth_attempts;
        DROP TABLE IF EXISTS sessions;
        DROP TABLE IF EXISTS users;
        DROP FUNCTION IF EXISTS app_access();
        DROP FUNCTION IF EXISTS app_user_id();
        DROP FUNCTION IF EXISTS app_business_id();
        """
    )
