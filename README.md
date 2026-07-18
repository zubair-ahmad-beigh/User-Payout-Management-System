# User Payout Management System

![Python Version](https://img.shields.io/badge/python-3.11%2B-blue.svg)
![Flask](https://img.shields.io/badge/Flask-3.0-lightgrey)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.0-red)
![License](https://img.shields.io/badge/License-MIT-green.svg)

A production-ready RESTful API backend designed to automate and manage affiliate user payouts. Built with Flask and SQLAlchemy, this system enforces transactional integrity, robust state management, and strict audit logging. 

It handles the complete lifecycle of a sale, from issuing an advance payout to final reconciliation, while ensuring no financial data is lost during unexpected failures.

---

## 🌟 Core Features

- **Automated Advance Payouts**: Idempotent batch processing to issue a 10% advance payment on pending sales.
- **Reconciliation Engine**: Admin-controlled approval/rejection workflows. Approved sales credit the remaining 90%. Rejected sales trigger automated carry-forward adjustments.
- **Secure Withdrawals**: Atomic balance deductions with strict 24-hour cooldown enforcement.
- **Resilient Failure Recovery**: Automated balance restoration for failed, cancelled, or rejected payouts and withdrawals.
- **Immutable Audit Trail**: Comprehensive tracking of all state transitions and financial mutations.

---

## 🏗️ Architecture & Design

The application follows a **Clean Architecture** pattern to strictly separate concerns, ensuring scalability and maintainability:

```text
HTTP Routes → Controllers (Validation) → Services (Business Logic) → Repositories (Data Access) → Models
```

### Key Technical Decisions
- **Concurrency Control**: Pessimistic row-level locking (`SELECT FOR UPDATE`) prevents race conditions during user balance mutations.
- **Idempotency**: Dual-layer guards (application state flags + database unique constraints) ensure financial transactions (like advance payouts) execute exactly once.
- **Ledger Adjustments**: Instead of allowing a negative balance, the system uses an `AdjustmentLedger` to record carry-forward debits, deducting them from future payouts.

> For an in-depth technical dive, sequence diagrams, and ERD, refer to the [Low Level Design Document](docs/LLD.md).

---

## ⚙️ Business Rules

1. **Advance Payouts**: 10% of the earning is advanced for every PENDING sale. This batch job can be run multiple times safely.
2. **Reconciliation**: Only `PENDING` sales can be reconciled. 
   - **APPROVED**: The final payout is calculated as `earning - advance_paid`.
   - **REJECTED**: Creates a negative ledger adjustment (carry-forward) for the advanced amount.
3. **Withdrawals**: Users can only withdraw if they have sufficient balance and it has been at least 24 hours since their last SUCCESSFUL withdrawal.
4. **Failure Recovery**: If a withdrawal or payout is marked as `FAILED` (e.g., by a bank webhook), the exact amount is automatically credited back to the user's withdrawable balance.

---

## 🔌 API Quick Reference

Here are a few key endpoints. For a complete list, use the integrated Swagger UI after starting the application.

### 1. Create a Sale
```http
POST /api/sales
{
  "user_id": "usr-uuid",
  "brand_id": "brd-uuid",
  "earning": 50.00,
  "reference_id": "ORD-20240101-002"
}
```

### 2. Run Advance Payout Batch
```http
POST /api/payouts/advance
```
*(Returns the number of sales processed successfully).*

### 3. Reconcile a Sale
```http
PUT /api/sales/{sale_id}/status
{
  "status": "approved",
  "actor_id": "admin-uuid"
}
```

---

## 🚀 Getting Started

### Prerequisites
- Python 3.11+
- pip

### Local Setup

```bash
# 1. Clone the repository & enter the directory
git clone https://github.com/zubair-ahmad-beigh/User-Payout-Management-System.git
cd User-Payout-Management-System

# 2. Create and activate a virtual environment
python -m venv venv
# Windows:
venv\Scripts\activate
# macOS/Linux:
source venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Environment configuration
cp .env.example .env  # (Use `copy` on Windows)

# 5. Seed the database with sample data
python database/seed.py

# 6. Run the application
python app.py
```

The API will be available at `http://localhost:5000`.

### Docker Deployment

To spin up the service using Docker Compose with an attached SQLite volume:

```bash
docker-compose up --build
```

---

## 📚 API Documentation

Interactive OpenAPI (Swagger) documentation is automatically generated and available when the server is running:

👉 **[http://localhost:5000/docs/](http://localhost:5000/docs/)**

A complete Postman collection is also provided in the `postman/` directory for immediate API exploration.

---

## 🧪 Testing

The project includes a comprehensive test suite (56 tests) covering unit and integration scenarios. Tests utilize an isolated in-memory SQLite database for deterministic execution and speed.

```bash
# Run all tests with concise output
pytest tests/ -v --tb=short

# Generate coverage report
pytest tests/ --cov=. --cov-report=html
```

---

## 🛡️ License

This project is licensed under the MIT License.
