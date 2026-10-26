-- Expand password_hash to hold modern salted password hashes.
-- Apply only to the explicitly selected target database.
-- Verify the database name and take a backup before applying.

ALTER TABLE portal_users
    ALTER COLUMN password_hash TYPE VARCHAR(255);
