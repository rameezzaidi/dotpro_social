-- Phase 39: chat attachments (photos and files). Safe to run more than once.
BEGIN;
ALTER TABLE chat_message ADD COLUMN IF NOT EXISTS attachment varchar(100) NOT NULL DEFAULT '';
ALTER TABLE chat_message ADD COLUMN IF NOT EXISTS attachment_name varchar(120) NOT NULL DEFAULT '';
ALTER TABLE chat_message ADD COLUMN IF NOT EXISTS attachment_kind varchar(5) NOT NULL DEFAULT '';
ALTER TABLE chat_message ADD COLUMN IF NOT EXISTS attachment_size integer NOT NULL DEFAULT 0 CHECK (attachment_size >= 0);
ALTER TABLE chat_message ALTER COLUMN attachment DROP DEFAULT;
ALTER TABLE chat_message ALTER COLUMN attachment_name DROP DEFAULT;
ALTER TABLE chat_message ALTER COLUMN attachment_kind DROP DEFAULT;
ALTER TABLE chat_message ALTER COLUMN attachment_size DROP DEFAULT;
INSERT INTO django_migrations (app, name, applied)
SELECT 'chat', '0003_attachments', NOW()
WHERE NOT EXISTS (SELECT 1 FROM django_migrations WHERE app='chat' AND name='0003_attachments');
COMMIT;
