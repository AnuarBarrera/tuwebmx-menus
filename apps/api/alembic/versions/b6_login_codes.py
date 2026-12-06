"""login by emailed code, Pey bank account detail

Revision ID: b6_login_codes
Revises: b5_pey_real
Create Date: 2026-12-06

"""

from collections.abc import Sequence

from alembic import op
from sqlalchemy import text

revision: str = "b6_login_codes"
down_revision: str | None = "b5_pey_real"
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
        CREATE TABLE login_codes (
          id uuid PRIMARY KEY,
          email text NOT NULL,
          code_hash text NOT NULL,
          expires_at timestamptz NOT NULL,
          attempts integer NOT NULL DEFAULT 0,
          consumed_at timestamptz,
          created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX login_codes_email_created_idx ON login_codes (email, created_at);
        CREATE INDEX login_codes_created_idx ON login_codes (created_at);

        ALTER TABLE payout_accounts ADD COLUMN pey_error text;
        ALTER TABLE payout_accounts ADD COLUMN checked_at timestamptz;
        """
    )
    op.execute("RESET ROLE")
    op.execute("GRANT SELECT, INSERT, UPDATE ON login_codes TO menus_app")


def downgrade() -> None:
    _exec_script(
        """
        ALTER TABLE payout_accounts DROP COLUMN IF EXISTS checked_at;
        ALTER TABLE payout_accounts DROP COLUMN IF EXISTS pey_error;
        DROP TABLE IF EXISTS login_codes;
        """
    )
