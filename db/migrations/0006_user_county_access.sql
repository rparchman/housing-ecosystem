-- Per-county access rights: which specific counties a staff/director
-- account is allowed to manage, distinct from the coarser role model
-- (public/staff/director/admin). 'admin' implicitly has rights to every
-- county regardless of what's granted here — this table only matters for
-- staff/director accounts.

CREATE TABLE IF NOT EXISTS user_county_access (
    id          SERIAL PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    county      TEXT NOT NULL,
    granted_by  INTEGER REFERENCES users(id),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (user_id, county)
);

CREATE INDEX IF NOT EXISTS idx_user_county_access_user_id ON user_county_access (user_id);
CREATE INDEX IF NOT EXISTS idx_user_county_access_county ON user_county_access (county);
