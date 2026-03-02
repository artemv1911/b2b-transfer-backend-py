# B2B Transfer Backend — Step 1 Architecture

## API Flow Diagram

```mermaid
flowchart TD
    Client["🖥️ API Client\n(curl / SDK)"]

    subgraph MW["Middleware — per request"]
        Auth["🔑 Auth\nBearer token → HMAC-SHA256\nlookup org in api_keys"]
        Idem["🔁 Idempotency-Key\nheader enforcement"]
    end

    subgraph Routes["FastAPI Routes"]
        R1["POST /v1/invoices"]
        R2["GET  /v1/invoices/{id}"]
        R3["POST /v1/bank-accounts"]
        R4["GET  /v1/transfers/{id}"]
        R5["POST /webhooks/bank\n(HMAC-SHA256 body verify)"]
    end

    subgraph Services["Service Layer"]
        IS["invoice_service\ncreate_invoice() · get_invoice()"]
        TS["transfer_service\ninitiate_bank_pull()\nsettle_bank_pull()\nget_transfer()"]
        BS["bank_service\nget_bank_client() factory\nenv: BANK_ADAPTER"]
        LS["ledger_service\nwrite_bank_pull_entries()\nDEBIT org_bank / CREDIT fbo"]
        ES["event_service\nappend_event()"]
    end

    subgraph Bank["Bank Integration"]
        ABC["BankClient ABC\ninitiate_pull() · get_status()"]
        Mock["MockBankClient\nDev/test — instant PROCESSING\nexternal_ref: mock-transfer-xxx"]
        Plaid["PlaidBankClient\nACH via Plaid API\nwrapped in asyncio.to_thread()"]
    end

    subgraph DB["PostgreSQL — b2b_transfer"]
        direction LR
        T1[("organizations\nid · name · status")]
        T2[("api_keys\nid · org_id · key_hash")]
        T3[("bank_accounts\nid · org_id · external_id\naccount_number (masked)")]
        T4[("invoices\nid · amount · currency\nstatus: PENDING→PROCESSING→SETTLED")]
        T5[("transfers\nid · step · status\nidempotency_key · external_ref\nsettled_at")]
        T6[("ledger_entries\naccount_type · direction · amount\nDEBIT ORG_BANK + CREDIT FBO")]
        T7[("events\ntype · payload · created_at\nbank_pull.initiated\nbank_pull.processing\nbank_pull.settled")]
    end

    Client -->|"Authorization: Bearer sk_test_..."| Auth
    Auth --> R1 & R2 & R3 & R4
    Client -->|"X-Bank-Signature: sha256=..."| R5

    R1 --> Idem --> IS --> TS
    R2 --> IS
    R3 -->|"mask last 4 digits"| T3
    R4 --> TS

    TS --> BS
    BS -->|"BANK_ADAPTER=mock"| Mock
    BS -->|"BANK_ADAPTER=plaid"| Plaid
    Mock & Plaid -.->|"implements"| ABC

    TS --> LS & ES
    R5 -->|"match by external_ref"| TS

    Auth -.->|"lookup"| T2
    IS -.->|"read/write"| T4
    TS -.->|"read/write"| T5
    LS -.->|"write 2 rows"| T6
    ES -.->|"append"| T7
```

---

## Invoice → Bank Pull Flow (Step 1 happy path)

```mermaid
sequenceDiagram
    participant C as API Client
    participant A as Auth Middleware
    participant I as invoice_service
    participant T as transfer_service
    participant B as MockBankClient
    participant L as ledger_service
    participant E as event_service
    participant DB as PostgreSQL

    C->>A: POST /v1/invoices<br/>Bearer token + Idempotency-Key
    A->>DB: SELECT api_keys WHERE key_hash = ?
    DB-->>A: org{id, status=ACTIVE}
    A-->>I: org injected via Depends()

    I->>DB: INSERT invoices (status=PENDING)
    I->>T: initiate_bank_pull(invoice_id, amount)

    T->>DB: INSERT transfers (status=INITIATED)
    T->>E: append_event("bank_pull.initiated")
    E->>DB: INSERT events

    T->>B: initiate_pull(amount, idempotency_key)
    B-->>T: PullResult{external_ref, status=PROCESSING}

    T->>DB: UPDATE transfers SET status=PROCESSING, external_ref=?
    T->>L: write_bank_pull_entries(transfer_id, amount)
    L->>DB: INSERT ledger_entries x2<br/>DEBIT ORG_BANK + CREDIT FBO
    T->>DB: UPDATE invoices SET status=PROCESSING
    T->>E: append_event("bank_pull.processing")
    E->>DB: INSERT events

    T-->>C: 201 {invoice + transfer + ledger_entries + events}

    Note over C,DB: ~14s later — bank settlement webhook

    C->>A: POST /webhooks/bank<br/>X-Bank-Signature: sha256=...
    Note over A: HMAC-SHA256 body verify<br/>(no API key auth)
    A->>T: settle_bank_pull(external_ref)
    T->>DB: SELECT transfers WHERE external_ref=?
    T->>DB: UPDATE transfers SET status=SETTLED, settled_at=NOW()
    T->>DB: UPDATE invoices SET status=SETTLED
    T->>E: append_event("bank_pull.settled")
    E->>DB: INSERT events
    T-->>C: 200 {received: true}
```

---

## Data Model

```mermaid
erDiagram
    organizations ||--o{ api_keys : has
    organizations ||--o{ bank_accounts : has
    organizations ||--o{ invoices : owns
    organizations ||--o{ transfers : owns
    bank_accounts ||--o{ invoices : "pulled from"
    invoices ||--o{ transfers : triggers
    transfers ||--o{ ledger_entries : "double-entry"
    transfers ||--o{ events : logs
    invoices ||--o{ events : logs

    organizations {
        string id PK
        string name
        string status "PENDING_KYB | ACTIVE"
    }
    api_keys {
        string id PK
        string org_id FK
        string key_hash "HMAC-SHA256"
        datetime last_used_at
    }
    bank_accounts {
        string id PK
        string org_id FK
        string account_number "masked ****1234"
        string routing_number
        string external_id "Plaid token"
        string status "PENDING | VERIFIED"
    }
    invoices {
        string id PK
        string org_id FK
        string external_ref "caller idempotency ref"
        decimal amount "Numeric(18,6)"
        string status "PENDING→PROCESSING→SETTLED"
        json recipient_bank_details
    }
    transfers {
        string id PK
        string invoice_id FK
        string step "BANK_PULL | FBO_TO_BVNK | ..."
        string status "INITIATED→PROCESSING→SETTLED"
        string idempotency_key "SHA256(invoice_id:step)"
        string external_ref "bank transfer ID"
        datetime settled_at
    }
    ledger_entries {
        string id PK
        string transfer_id FK
        string account_type "ORG_BANK | FBO | ..."
        string direction "DEBIT | CREDIT"
        decimal amount "Numeric(18,6)"
    }
    events {
        string id PK
        string transfer_id FK
        string invoice_id FK
        string type "bank_pull.initiated | ..."
        json payload
        datetime created_at
    }
```
