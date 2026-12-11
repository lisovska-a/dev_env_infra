-- Additive: keep the existing notes table and its data intact.
ALTER TABLE notes ADD COLUMN IF NOT EXISTS title varchar(100) NOT NULL DEFAULT 'Untitled note';
ALTER TABLE notes ADD COLUMN IF NOT EXISTS color varchar(16) NOT NULL DEFAULT 'sage';
ALTER TABLE notes ADD COLUMN IF NOT EXISTS updated_at timestamptz NOT NULL DEFAULT now();

CREATE TABLE IF NOT EXISTS tasks (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    title varchar(180) NOT NULL CHECK (length(trim(title)) > 0),
    description text NOT NULL DEFAULT '',
    due_date date NOT NULL,
    category varchar(16) NOT NULL DEFAULT 'work' CHECK (category IN ('work', 'personal', 'wellbeing')),
    priority varchar(8) NOT NULL DEFAULT 'medium' CHECK (priority IN ('low', 'medium', 'high')),
    completed boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    completed_at timestamptz
);
CREATE INDEX IF NOT EXISTS tasks_due_date_idx ON tasks (due_date);

CREATE TABLE IF NOT EXISTS workspace_settings (
    key varchar(64) PRIMARY KEY,
    value text NOT NULL
);
