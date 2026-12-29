CREATE TABLE IF NOT EXISTS events(
 key text PRIMARY KEY, signature text NOT NULL, code int NOT NULL, body jsonb NOT NULL
);
CREATE TABLE IF NOT EXISTS audit(
 seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 at timestamptz NOT NULL DEFAULT now(), kind text NOT NULL, object_id bigint, result int NOT NULL
);
CREATE TABLE IF NOT EXISTS tickets(
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 customer text NOT NULL, channel text NOT NULL, fingerprint text NOT NULL,
 category text NOT NULL, priority text NOT NULL, team text NOT NULL, classifier text NOT NULL,
 article text NOT NULL, version text NOT NULL, source text NOT NULL, draft text NOT NULL,
 opened timestamptz NOT NULL, due timestamptz NOT NULL CHECK (due>opened),
 sensitive boolean NOT NULL, revision int NOT NULL DEFAULT 1,
 status text NOT NULL CHECK (status IN ('review','ready','sent')),
 approved timestamptz, sent timestamptz,
 CHECK (NOT sensitive OR status='review' OR approved IS NOT NULL),
 CHECK ((sent IS NOT NULL)=(status='sent'))
);
CREATE INDEX IF NOT EXISTS by_deadline ON tickets(due) WHERE sent IS NULL;
CREATE INDEX IF NOT EXISTS by_fingerprint ON tickets(fingerprint,opened);
CREATE TABLE IF NOT EXISTS mailbox(
 ticket bigint PRIMARY KEY REFERENCES tickets(id),
 article text NOT NULL, body text NOT NULL, delivered timestamptz NOT NULL DEFAULT now()
);
