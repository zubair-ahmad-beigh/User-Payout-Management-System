# Low Level Design — User Payout Management System

## 1. Problem Statement

Design and implement a production-quality backend system that manages affiliate user payouts.
The system must handle advance payouts (10% of pending sales), reconciliation (approve/reject),
withdrawal management with a 24-hour cooldown, and failure recovery that restores money
when payouts or withdrawals fail.

---

## 2. Requirements

### Functional Requirements
- **FR-01**: System accepts sales with initial PENDING status.
- **FR-02**: System issues advance payouts (10%) for all eligible pending sales.
- **FR-03**: Each sale receives at most ONE advance payout (idempotency).
- **FR-04**: Admin reconciles sales: PENDING → APPROVED or PENDING → REJECTED.
- **FR-05**: Approved sales trigger final payout = earning - advance_paid.
- **FR-06**: Rejected sales create a negative adjustment (carry-forward debit).
- **FR-07**: Negative adjustments are deducted from future payouts.
- **FR-08**: Users can withdraw their balance at most once per 24 hours.
- **FR-09**: Failed/Cancelled/Rejected payouts restore balance (no money lost).
- **FR-10**: Failed/Cancelled/Rejected withdrawals restore balance (no money lost).

### Non-Functional Requirements
- **NFR-01**: All financial mutations are transactional (ACID).
- **NFR-02**: Duplicate advance payouts prevented at both application and DB levels.
- **NFR-03**: Concurrent withdrawal requests handled safely (row-level lock).
- **NFR-04**: All state changes are audit-logged (immutable).
- **NFR-05**: API response time < 200ms for single-entity operations.
- **NFR-06**: System is runnable immediately after `pip install -r requirements.txt`.

---

## 3. Assumptions

1. Currency is always INR. Float precision is acceptable for ₹ amounts at this scale. Production would use `DECIMAL(10,2)` or integer paise.
2. Advance payout = exactly 10% (configurable via `ADVANCE_PAYOUT_PERCENT` env var).
3. The system does NOT integrate with a real payment gateway — `PayoutStatus.SUCCESS` is simulated.
4. Authentication is stubbed; a real system would use JWT tokens.
5. SQLite is used for simplicity; the design is DB-agnostic and works with PostgreSQL.
6. The 24-hour window resets from the timestamp of the most recent SUCCESSFUL withdrawal.
7. A rejected sale's advance is recovered via ledger adjustment, not by directly debiting the balance.

---

## 4. Architecture

```
┌─────────────────────────────────────────────────────┐
│                    HTTP Clients                      │
│         (Browser, Postman, Mobile App)               │
└──────────────────────┬──────────────────────────────┘
                       │ HTTP
┌──────────────────────▼──────────────────────────────┐
│                   Flask Routes                       │
│         (URL registration, method mapping)           │
└──────────────────────┬──────────────────────────────┘
                       │ function call
┌──────────────────────▼──────────────────────────────┐
│                  Controllers                         │
│   (HTTP in/out, Pydantic validation, response shape) │
└──────────────────────┬──────────────────────────────┘
                       │ function call
┌──────────────────────▼──────────────────────────────┐
│                    Services                          │
│   (Business logic, orchestration, transactions)      │
└──────────────────────┬──────────────────────────────┘
                       │ function call
┌──────────────────────▼──────────────────────────────┐
│                  Repositories                        │
│   (DB queries, write operations, locking)            │
└──────────────────────┬──────────────────────────────┘
                       │ SQLAlchemy ORM
┌──────────────────────▼──────────────────────────────┐
│                     Models                           │
│   (SQLAlchemy entities, enums, indexes)              │
└──────────────────────┬──────────────────────────────┘
                       │
┌──────────────────────▼──────────────────────────────┐
│                  SQLite Database                     │
└─────────────────────────────────────────────────────┘
```

---

## 5. Database Design

### Entity Summary

| Table | Purpose |
|-------|---------|
| `users` | Affiliate user — owns balance and withdrawal history |
| `brands` | Merchant brand — source of sales |
| `sales` | Individual sale event — source of truth for earnings |
| `payouts` | Payment records (advance + final) |
| `withdrawals` | User withdrawal requests |
| `adjustment_ledger` | Carry-forward debit/credit entries |
| `audit_logs` | Immutable event trail |

### Why Each Table Exists

- **users**: Central entity. Row-level lock target for balance mutations.
- **brands**: Multi-tenancy support. Per-brand commission rates in future.
- **sales**: Core earning record. `advance_paid` flag is the idempotency guard.
- **payouts**: Separates payment events from sales. One ADVANCE + one FINAL per sale (enforced by unique index).
- **withdrawals**: Enforces 24h cooldown via `created_at` query. Separate from payouts for audit clarity.
- **adjustment_ledger**: Handles negative balances without allowing actual negative balance values. PENDING debits are consumed before future credits.
- **audit_logs**: Append-only compliance record. Never modified.

---

## 6. Entity Relationship Diagram

```mermaid
erDiagram
    USERS {
        string id PK
        string name
        string email UK
        float withdrawable_balance
        float carry_forward_adjustment
        datetime last_withdrawal_at
        int version_id
        datetime created_at
        datetime updated_at
    }

    BRANDS {
        string id PK
        string name UK
        string description
        bool is_active
        datetime created_at
        datetime updated_at
    }

    SALES {
        string id PK
        string user_id FK
        string brand_id FK
        string reference_id UK
        float earning
        string status
        bool advance_paid
        float advance_amount
        string notes
        datetime reconciled_at
        datetime deleted_at
        datetime created_at
        datetime updated_at
    }

    PAYOUTS {
        string id PK
        string user_id FK
        string sale_id FK
        string payout_type
        float amount
        string status
        string reference
        string failure_reason
        datetime processed_at
        datetime created_at
        datetime updated_at
    }

    WITHDRAWALS {
        string id PK
        string user_id FK
        float amount
        string status
        string bank_reference
        string failure_reason
        bool balance_restored
        datetime processed_at
        datetime created_at
        datetime updated_at
    }

    ADJUSTMENT_LEDGER {
        string id PK
        string user_id FK
        string sale_id FK
        string payout_id FK
        float amount
        string adj_type
        string status
        string description
        datetime created_at
        datetime updated_at
    }

    AUDIT_LOGS {
        string id PK
        string entity_type
        string entity_id
        string action
        string actor_id
        string actor_type
        json old_value
        json new_value
        string description
        string ip_address
        datetime created_at
    }

    USERS ||--o{ SALES : "earns"
    USERS ||--o{ PAYOUTS : "receives"
    USERS ||--o{ WITHDRAWALS : "requests"
    USERS ||--o{ ADJUSTMENT_LEDGER : "has"
    BRANDS ||--o{ SALES : "generates"
    SALES ||--o{ PAYOUTS : "triggers"
    SALES ||--o{ ADJUSTMENT_LEDGER : "creates"
```

---

## 7. Class Diagram

```mermaid
classDiagram
    class AdvancePayoutService {
        -SaleRepository _sale_repo
        -PayoutRepository _payout_repo
        -UserRepository _user_repo
        -AdjustmentLedgerRepository _adj_repo
        -AuditService _audit
        -float _advance_percent
        +run_batch() dict
        +process_single(sale_id) dict
        -_process_single_sale(sale) dict
        -_apply_pending_adjustments(user_id, amount, payout_id) float
    }

    class ReconciliationService {
        -SaleRepository _sale_repo
        -PayoutRepository _payout_repo
        -UserRepository _user_repo
        -AdjustmentLedgerRepository _adj_repo
        -AuditService _audit
        +reconcile(sale_id, new_status, notes, actor_id) dict
        -_approve(sale, notes) dict
        -_reject(sale, notes) dict
        -_consume_pending_debits(user_id, gross) float
    }

    class WithdrawalService {
        -UserRepository _user_repo
        -WithdrawalRepository _withdrawal_repo
        -AuditService _audit
        -int _cooldown_hours
        +create_withdrawal(user_id, amount) dict
        +update_withdrawal_status(withdrawal_id, new_status, ...) dict
        -_check_cooldown(user) None
        -_restore_balance(withdrawal, reason) None
    }

    class BalanceService {
        -UserRepository _user_repo
        -AdjustmentLedgerRepository _adj_repo
        +get_balance(user_id) dict
        +get_ledger(user_id, page, page_size) tuple
    }

    class AuditService {
        -AuditLogRepository _repo
        +log_sale_created(sale_id, data) None
        +log_sale_status_changed(...) None
        +log_advance_payout(...) None
        +log_final_payout(...) None
        +log_payout_status_changed(...) None
        +log_withdrawal_created(...) None
        +log_withdrawal_status_changed(...) None
        +log_balance_restored(...) None
        +get_all(...) tuple
    }

    AdvancePayoutService --> SaleRepository
    AdvancePayoutService --> PayoutRepository
    AdvancePayoutService --> UserRepository
    AdvancePayoutService --> AuditService
    ReconciliationService --> SaleRepository
    ReconciliationService --> AuditService
    WithdrawalService --> UserRepository
    WithdrawalService --> WithdrawalRepository
    WithdrawalService --> AuditService
```

---

## 8. Sequence Diagrams

### 8.1 Advance Payout Batch

```mermaid
sequenceDiagram
    participant Client
    participant Controller
    participant AdvancePayoutService
    participant SaleRepo
    participant PayoutRepo
    participant UserRepo
    participant DB

    Client->>Controller: POST /api/payouts/advance
    Controller->>AdvancePayoutService: run_batch()
    AdvancePayoutService->>SaleRepo: get_pending_unpaid_for_advance()
    SaleRepo->>DB: SELECT WHERE status=PENDING AND advance_paid=FALSE
    DB-->>SaleRepo: [Sale1, Sale2, ...]
    loop For each sale
        AdvancePayoutService->>AdvancePayoutService: Guard 1 - advance_paid flag check
        AdvancePayoutService->>PayoutRepo: get_advance_payout_for_sale(sale_id)
        Note right of AdvancePayoutService: Guard 2 - DB record check
        PayoutRepo->>DB: SELECT WHERE sale_id AND type=ADVANCE
        DB-->>PayoutRepo: None (not found)
        AdvancePayoutService->>PayoutRepo: create(ADVANCE, amount=10%)
        AdvancePayoutService->>SaleRepo: mark_advance_paid(sale)
        AdvancePayoutService->>UserRepo: credit_balance(user_id, net_amount)
        AdvancePayoutService->>AuditService: log_advance_payout(...)
    end
    AdvancePayoutService->>DB: COMMIT
    Controller-->>Client: 200 {processed: N, skipped: M}
```

### 8.2 Sale Reconciliation (Approved)

```mermaid
sequenceDiagram
    participant Admin
    participant Controller
    participant ReconciliationService
    participant SaleRepo
    participant PayoutRepo
    participant UserRepo
    participant DB

    Admin->>Controller: PUT /api/sales/{id}/status {status: "approved"}
    Controller->>ReconciliationService: reconcile(sale_id, "approved")
    ReconciliationService->>SaleRepo: get_by_id_for_update(sale_id)
    Note right of SaleRepo: SELECT FOR UPDATE - row lock
    SaleRepo->>DB: Lock row
    ReconciliationService->>ReconciliationService: Check status == PENDING
    ReconciliationService->>ReconciliationService: net_payout = earning - advance_amount
    ReconciliationService->>PayoutRepo: create(FINAL, net_payout)
    ReconciliationService->>UserRepo: credit_balance(user_id, net_payout)
    ReconciliationService->>SaleRepo: update_status(APPROVED)
    ReconciliationService->>AuditService: log_sale_status_changed(...)
    ReconciliationService->>DB: COMMIT
    Controller-->>Admin: 200 {action: approved, net_payout: 27}
```

### 8.3 Withdrawal with 24h Cooldown

```mermaid
sequenceDiagram
    participant User
    participant Controller
    participant WithdrawalService
    participant UserRepo
    participant WithdrawalRepo
    participant DB

    User->>Controller: POST /api/withdrawals {amount: 100}
    Controller->>WithdrawalService: create_withdrawal(user_id, 100)
    WithdrawalService->>UserRepo: get_by_id_for_update(user_id)
    Note right of UserRepo: Pessimistic lock - prevents race
    UserRepo->>DB: SELECT FOR UPDATE
    WithdrawalService->>WithdrawalService: Check last_withdrawal_at < 24h ago
    alt Cooldown violation
        WithdrawalService-->>Controller: WithdrawalCooldownError
        Controller-->>User: 429 {remaining_seconds: ...}
    else Balance insufficient
        WithdrawalService-->>Controller: InsufficientBalanceError
        Controller-->>User: 422 {available: ..., requested: ...}
    else All checks pass
        WithdrawalService->>UserRepo: debit_balance(user_id, 100)
        WithdrawalService->>WithdrawalRepo: create(user_id, 100)
        WithdrawalService->>DB: COMMIT
        Controller-->>User: 201 {withdrawal: {...}}
    end
```

---

## 9. State Machines

### Sale Status

```
PENDING ──approve──► APPROVED (terminal)
PENDING ──reject───► REJECTED (terminal)
```

### Payout Status

```
PENDING ──────────► PROCESSING ──► SUCCESS (terminal)
                               ──► FAILED (terminal) → credit_back()
PENDING ──────────────────────────► CANCELLED (terminal) → credit_back()
PENDING ──────────────────────────► REJECTED (terminal) → credit_back()
```

### Withdrawal Status

```
PENDING ──────────► PROCESSING ──► SUCCESS (terminal) → stamp last_withdrawal_at
                               ──► FAILED (terminal) → credit_back()
                               ──► CANCELLED (terminal) → credit_back()
PENDING ──────────────────────────► CANCELLED (terminal) → credit_back()
PENDING ──────────────────────────► REJECTED (terminal) → credit_back()
```

---

## 10. API Design

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/health` | Health check |
| POST | `/api/users` | Create user |
| GET | `/api/users` | List users |
| GET | `/api/users/{id}` | Get user |
| GET | `/api/users/{id}/balance` | Get balance breakdown |
| GET | `/api/users/{id}/ledger` | Get adjustment ledger |
| POST | `/api/brands` | Create brand |
| GET | `/api/brands` | List brands |
| POST | `/api/sales` | Create sale (PENDING) |
| GET | `/api/sales` | List sales |
| GET | `/api/sales/{id}` | Get sale |
| PUT | `/api/sales/{id}/status` | Reconcile sale |
| POST | `/api/payouts/advance` | Run advance payout batch |
| GET | `/api/payouts` | List payouts |
| GET | `/api/payouts/{id}` | Get payout |
| PUT | `/api/payouts/{id}/status` | Update payout status |
| POST | `/api/withdrawals` | Create withdrawal |
| GET | `/api/withdrawals` | List withdrawals |
| GET | `/api/withdrawals/{id}` | Get withdrawal |
| PUT | `/api/withdrawals/{id}/status` | Update withdrawal status |
| GET | `/api/audit` | Query audit logs |
| GET | `/api/audit/{type}/{id}` | Entity audit trail |

---

## 11. Failure Handling

| Scenario | Mitigation |
|----------|------------|
| Duplicate advance payout | `advance_paid` flag (Guard 1) + unique DB index on `(sale_id, payout_type)` (Guard 2) |
| Concurrent balance mutations | `SELECT FOR UPDATE` row-level lock on User + optimistic `version_id` |
| Double reconciliation | Status check — only `PENDING` sales can be reconciled |
| Admin reconciling same sale twice | `AlreadyReconciledError` with 409 response |
| Power failure during batch | Per-sale transaction; already-processed sales are skipped on retry |
| Network failure during payout | Gateway webhook updates status; failure status triggers credit-back |
| Negative balance from rejection | `AdjustmentLedger` DEBIT entries; never allow negative `withdrawable_balance` |
| Balance restoration double-credit | `balance_restored` flag on Withdrawal; checked before crediting |
| Duplicate withdrawal within 24h | `last_withdrawal_at` check; returns 429 with remaining seconds |
| Race condition on simultaneous withdrawals | Pessimistic lock on User row serialises writers |

---

## 12. Trade-offs

| Decision | Pro | Con |
|----------|-----|-----|
| SQLite | Zero-config, easy dev | No true row-level locks; limited concurrency |
| Float for currency | Simpler code | Rounding errors possible at scale |
| Synchronous payout | Simpler flow | Not production-realistic (real systems are async) |
| AdjustmentLedger over negative balance | No negative balance bugs | Extra table/query complexity |
| Per-sale advance isolation | Resilient batch | Slightly more DB round-trips |

---

## 13. Future Improvements

1. **PostgreSQL**: Replace SQLite for true row-level locking and concurrent writes.
2. **Decimal currency**: Use `DECIMAL(12,2)` to eliminate float rounding.
3. **Async payout gateway**: Celery/RQ tasks for real payment gateway integration.
4. **JWT Authentication**: Per-user token-based auth for all endpoints.
5. **Rate limiting**: Flask-Limiter per IP/user to prevent abuse.
6. **Redis caching**: Cache user balance reads to reduce DB load.
7. **Webhook verification**: HMAC signature verification for gateway callbacks.
8. **Multi-currency**: Currency field on Sale + FX conversion.
9. **Batch idempotency key**: Accept client-provided idempotency key per batch run.
10. **Real-time notifications**: WebSocket or SSE for payout/withdrawal status updates.

---

## 14. Security Considerations

1. **SQL Injection**: Prevented by SQLAlchemy ORM parameterised queries.
2. **Mass Assignment**: Pydantic schemas whitelist only allowed fields.
3. **Sensitive Data**: Email and financial data would be encrypted at rest in production.
4. **Rate Limiting**: Endpoint-level rate limiting via Flask-Limiter.
5. **Audit Trail**: Every state change is logged with actor information.
6. **Non-root Docker**: Container runs as `appuser` (not root).
