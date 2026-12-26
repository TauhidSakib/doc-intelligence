-- Generated with: pg_dump --schema-only (PostgreSQL 16 + pgvector). Created automatically by the API at startup.
\restrict 17jmZGoaY49Ny8lJNooIttS2cnfGOofzMR2z65Wv2C3JxOTtq6qffzQ072eYQiA
CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA public;
COMMENT ON EXTENSION pg_trgm IS 'text similarity measurement and index searching based on trigrams';
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;
COMMENT ON EXTENSION vector IS 'vector data type and ivfflat and hnsw access methods';
CREATE TABLE public.corrections (
    id integer NOT NULL,
    invoice_id uuid NOT NULL,
    field character varying(64) NOT NULL,
    old_value text,
    new_value text,
    corrected_by character varying(128) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);
CREATE SEQUENCE public.corrections_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.corrections_id_seq OWNED BY public.corrections.id;
CREATE TABLE public.documents (
    id uuid NOT NULL,
    original_name character varying(512) NOT NULL,
    storage_path character varying(1024) NOT NULL,
    file_type character varying(16) NOT NULL,
    mime_type character varying(128),
    size_bytes integer NOT NULL,
    sha256 character varying(64) NOT NULL,
    status character varying(24) NOT NULL,
    progress double precision NOT NULL,
    stage character varying(64),
    error text,
    page_count integer,
    attempts integer NOT NULL,
    processing_ms integer,
    duplicate_of uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);
CREATE TABLE public.invoices (
    id uuid NOT NULL,
    document_id uuid NOT NULL,
    source_kind character varying(16) NOT NULL,
    page_start integer,
    page_end integer,
    row_ref character varying(128),
    invoice_number character varying(128),
    invoice_number_norm character varying(128),
    invoice_date date,
    supplier_name character varying(512),
    customer_name character varying(512),
    currency character varying(8),
    subtotal numeric(18,2),
    tax numeric(18,2),
    total numeric(18,2),
    line_items jsonb NOT NULL,
    field_confidence jsonb NOT NULL,
    overall_confidence double precision,
    raw_extraction jsonb NOT NULL,
    extractor character varying(128),
    review_status character varying(24) NOT NULL,
    search_text text NOT NULL,
    embedding public.vector(768),
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    tsv tsvector GENERATED ALWAYS AS (to_tsvector('simple'::regconfig, COALESCE(search_text, ''::text))) STORED
);
CREATE TABLE public.pages (
    id integer NOT NULL,
    document_id uuid NOT NULL,
    page_no integer NOT NULL,
    label character varying(256),
    text text NOT NULL,
    method character varying(24) NOT NULL,
    ocr_confidence double precision,
    embedding public.vector(768),
    tsv tsvector GENERATED ALWAYS AS (to_tsvector('simple'::regconfig, COALESCE(text, ''::text))) STORED
);
CREATE SEQUENCE public.pages_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.pages_id_seq OWNED BY public.pages.id;
CREATE TABLE public.processing_events (
    id integer NOT NULL,
    document_id uuid NOT NULL,
    stage character varying(64) NOT NULL,
    status character varying(16) NOT NULL,
    message text,
    duration_ms integer,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);
CREATE SEQUENCE public.processing_events_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.processing_events_id_seq OWNED BY public.processing_events.id;
CREATE TABLE public.validation_issues (
    id integer NOT NULL,
    invoice_id uuid NOT NULL,
    code character varying(64) NOT NULL,
    severity character varying(16) NOT NULL,
    field character varying(64),
    message text NOT NULL,
    details jsonb NOT NULL,
    resolved boolean NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);
CREATE SEQUENCE public.validation_issues_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.validation_issues_id_seq OWNED BY public.validation_issues.id;
ALTER TABLE ONLY public.corrections ALTER COLUMN id SET DEFAULT nextval('public.corrections_id_seq'::regclass);
ALTER TABLE ONLY public.pages ALTER COLUMN id SET DEFAULT nextval('public.pages_id_seq'::regclass);
ALTER TABLE ONLY public.processing_events ALTER COLUMN id SET DEFAULT nextval('public.processing_events_id_seq'::regclass);
ALTER TABLE ONLY public.validation_issues ALTER COLUMN id SET DEFAULT nextval('public.validation_issues_id_seq'::regclass);
ALTER TABLE ONLY public.corrections
    ADD CONSTRAINT corrections_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.documents
    ADD CONSTRAINT documents_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.invoices
    ADD CONSTRAINT invoices_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.pages
    ADD CONSTRAINT pages_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.processing_events
    ADD CONSTRAINT processing_events_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.validation_issues
    ADD CONSTRAINT validation_issues_pkey PRIMARY KEY (id);
CREATE INDEX ix_corrections_invoice_id ON public.corrections USING btree (invoice_id);
CREATE INDEX ix_documents_created_at ON public.documents USING btree (created_at);
CREATE INDEX ix_documents_sha256 ON public.documents USING btree (sha256);
CREATE INDEX ix_documents_status ON public.documents USING btree (status);
CREATE INDEX ix_invoices_document_id ON public.invoices USING btree (document_id);
CREATE INDEX ix_invoices_emb ON public.invoices USING hnsw (embedding public.vector_cosine_ops);
CREATE INDEX ix_invoices_invoice_date ON public.invoices USING btree (invoice_date);
CREATE INDEX ix_invoices_invoice_number_norm ON public.invoices USING btree (invoice_number_norm);
CREATE INDEX ix_invoices_review_status ON public.invoices USING btree (review_status);
CREATE INDEX ix_invoices_supplier_trgm ON public.invoices USING gin (supplier_name public.gin_trgm_ops);
CREATE INDEX ix_invoices_total ON public.invoices USING btree (total);
CREATE INDEX ix_invoices_tsv ON public.invoices USING gin (tsv);
CREATE INDEX ix_pages_document_id ON public.pages USING btree (document_id);
CREATE INDEX ix_pages_emb ON public.pages USING hnsw (embedding public.vector_cosine_ops);
CREATE INDEX ix_pages_tsv ON public.pages USING gin (tsv);
CREATE INDEX ix_processing_events_document_id ON public.processing_events USING btree (document_id);
CREATE INDEX ix_validation_issues_code ON public.validation_issues USING btree (code);
CREATE INDEX ix_validation_issues_invoice_id ON public.validation_issues USING btree (invoice_id);
ALTER TABLE ONLY public.corrections
    ADD CONSTRAINT corrections_invoice_id_fkey FOREIGN KEY (invoice_id) REFERENCES public.invoices(id) ON DELETE CASCADE;
ALTER TABLE ONLY public.invoices
    ADD CONSTRAINT invoices_document_id_fkey FOREIGN KEY (document_id) REFERENCES public.documents(id) ON DELETE CASCADE;
ALTER TABLE ONLY public.pages
    ADD CONSTRAINT pages_document_id_fkey FOREIGN KEY (document_id) REFERENCES public.documents(id) ON DELETE CASCADE;
ALTER TABLE ONLY public.processing_events
    ADD CONSTRAINT processing_events_document_id_fkey FOREIGN KEY (document_id) REFERENCES public.documents(id) ON DELETE CASCADE;
ALTER TABLE ONLY public.validation_issues
    ADD CONSTRAINT validation_issues_invoice_id_fkey FOREIGN KEY (invoice_id) REFERENCES public.invoices(id) ON DELETE CASCADE;
\unrestrict 17jmZGoaY49Ny8lJNooIttS2cnfGOofzMR2z65Wv2C3JxOTtq6qffzQ072eYQiA
