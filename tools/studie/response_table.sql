-- Antworten der Nutzerstudie (Website /usabilitytest -> /api/study/responses). Anonym: nur Teilnahme-Code.
CREATE SCHEMA IF NOT EXISTS core_study;
CREATE TABLE IF NOT EXISTS core_study.response (
    id serial PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT now(),
    code text,
    payload jsonb NOT NULL
);
COMMENT ON TABLE core_study.response IS 'Nutzerstudie BS2027: ein ausgefuellter Fragebogen je Zeile (tools/studie/response_table.sql)';
GRANT USAGE ON SCHEMA core_study TO enpageo;
GRANT SELECT, INSERT ON core_study.response TO enpageo;
GRANT USAGE ON SEQUENCE core_study.response_id_seq TO enpageo;
