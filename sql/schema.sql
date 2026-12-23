CREATE TABLE IF NOT EXISTS invoices (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    status          text NOT NULL CHECK (status IN ('approved', 'needs_review', 'rejected')),
    supplier_name   text,
    supplier_tax_id text,
    invoice_number  text,
    issue_date      date,
    currency        char(3),
    subtotal        numeric(14, 2),
    vat_amount      numeric(14, 2),
    total           numeric(14, 2),
    problems        jsonb NOT NULL DEFAULT '[]',
    extraction      jsonb NOT NULL,           -- the model's original answer, never edited
    source          text NOT NULL,            -- model name, or "demo"
    input_tokens    integer NOT NULL DEFAULT 0,
    output_tokens   integer NOT NULL DEFAULT 0,
    filename        text NOT NULL,
    media_type      text NOT NULL,
    sha256          char(64) NOT NULL UNIQUE, -- sending the same file twice creates one record
    document        bytea NOT NULL,
    received_at     timestamptz NOT NULL DEFAULT now(),
    reviewed_at     timestamptz,
    review_note     text
);

CREATE INDEX IF NOT EXISTS invoices_status ON invoices (status, received_at);

-- The same supplier cannot have two approved invoices with one number.
CREATE UNIQUE INDEX IF NOT EXISTS invoices_one_approved
    ON invoices (supplier_tax_id, invoice_number) WHERE status = 'approved';
