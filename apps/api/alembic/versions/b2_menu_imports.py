"""menu import drafts

Revision ID: b2_menu_imports
Revises: b1_tenant_catalog
Create Date: 2026-12-02

"""

from collections.abc import Sequence

from alembic import op
from sqlalchemy import text

revision: str = "b2_menu_imports"
down_revision: str | None = "b1_tenant_catalog"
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
        CREATE TABLE menu_imports (
          id uuid PRIMARY KEY,
          business_id uuid NOT NULL REFERENCES businesses (id) ON DELETE CASCADE,
          status text NOT NULL CHECK (status IN ('processing', 'ready', 'failed', 'published')),
          schema_version integer NOT NULL DEFAULT 1,
          result_json jsonb,
          error text,
          created_at timestamptz NOT NULL DEFAULT now(),
          updated_at timestamptz NOT NULL DEFAULT now()
        );

        CREATE TABLE menu_import_files (
          import_id uuid NOT NULL REFERENCES menu_imports (id) ON DELETE CASCADE,
          file_id uuid NOT NULL REFERENCES stored_files (id) ON DELETE CASCADE,
          business_id uuid NOT NULL REFERENCES businesses (id) ON DELETE CASCADE,
          PRIMARY KEY (import_id, file_id)
        );

        ALTER TABLE menu_imports ENABLE ROW LEVEL SECURITY;
        ALTER TABLE menu_imports FORCE ROW LEVEL SECURITY;
        ALTER TABLE menu_import_files ENABLE ROW LEVEL SECURITY;
        ALTER TABLE menu_import_files FORCE ROW LEVEL SECURITY;

        CREATE POLICY menu_imports_member ON menu_imports
          FOR ALL
          USING (business_id = app_business_id() AND app_access() = 'member')
          WITH CHECK (business_id = app_business_id() AND app_access() = 'member');
        CREATE POLICY menu_import_files_member ON menu_import_files
          FOR ALL
          USING (business_id = app_business_id() AND app_access() = 'member')
          WITH CHECK (business_id = app_business_id() AND app_access() = 'member');
        """
    )
    op.execute("RESET ROLE")
    op.execute(
        """
        GRANT SELECT, INSERT, UPDATE, DELETE ON menu_imports, menu_import_files TO menus_app
        """
    )


def downgrade() -> None:
    _exec_script(
        """
        DROP TABLE IF EXISTS menu_import_files;
        DROP TABLE IF EXISTS menu_imports;
        """
    )
