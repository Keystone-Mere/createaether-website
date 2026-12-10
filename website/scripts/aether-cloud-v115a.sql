-- V1.15A: fresh isolated staging schema. No runtime grants or credentials.
CREATE SCHEMA aether_v115;
REVOKE ALL ON SCHEMA aether_v115 FROM PUBLIC;

CREATE TABLE aether_v115.tenants (
    id text PRIMARY KEY
);
CREATE TABLE aether_v115.devices (
    id text PRIMARY KEY,
    tenant_id text REFERENCES aether_v115.tenants(id),
    customer_label text NOT NULL DEFAULT '' CHECK (char_length(customer_label) <= 80),
    site_label text NOT NULL DEFAULT '' CHECK (char_length(site_label) <= 80),
    display_name text NOT NULL DEFAULT '' CHECK (char_length(display_name) <= 80),
    metadata_revision integer NOT NULL DEFAULT 0 CHECK (metadata_revision >= 0),
    CHECK (site_label = '' OR customer_label <> '')
);
CREATE INDEX devices_tenant_idx ON aether_v115.devices(tenant_id, id);

CREATE TABLE aether_v115.desired_configs (
    device_id text PRIMARY KEY REFERENCES aether_v115.devices(id),
    revision integer NOT NULL CHECK (revision >= 1),
    canonical_config text NOT NULL CHECK (jsonb_typeof(canonical_config::jsonb) = 'object'),
    digest text NOT NULL CHECK (digest ~ '^[0-9a-f]{64}$'),
    previous_config text CHECK (previous_config IS NULL OR jsonb_typeof(previous_config::jsonb) = 'object')
);
CREATE TABLE aether_v115.migrations (
    version text PRIMARY KEY,
    imported_at timestamptz NOT NULL DEFAULT now(),
    tenant_count integer NOT NULL CHECK (tenant_count >= 0),
    device_count integer NOT NULL CHECK (device_count >= 0),
    config_count integer NOT NULL CHECK (config_count >= 0)
);
REVOKE ALL ON ALL TABLES IN SCHEMA aether_v115 FROM PUBLIC;
