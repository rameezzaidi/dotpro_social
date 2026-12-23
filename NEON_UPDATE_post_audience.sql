-- Neon SQL Editor mein ek baar chalao (Phase 23: post audience + countries).
-- Safe to re-run: IF NOT EXISTS / ON CONFLICT use kiya gaya hai.
BEGIN;
ALTER TABLE feed_post ADD COLUMN IF NOT EXISTS audience varchar(12) NOT NULL DEFAULT 'public';
ALTER TABLE feed_post ADD COLUMN IF NOT EXISTS regions varchar(300) NOT NULL DEFAULT '';
CREATE INDEX IF NOT EXISTS feed_post_audience_a008d732 ON feed_post (audience);
INSERT INTO django_migrations (app, name, applied)
SELECT 'feed', '0011_post_audience', now()
WHERE NOT EXISTS (SELECT 1 FROM django_migrations WHERE app='feed' AND name='0011_post_audience');
COMMIT;
