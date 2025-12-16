# Worldline ECR Terminal API v1 Emulator

A Python-based emulator for the Worldline ECR Terminal API v1, designed for development and testing purposes. This emulator provides a realistic simulation of payment terminal behavior with configurable success/failure modes.

## Features

- **HTTPS on port 443** with auto-generated self-signed certificates
- **Configurable payment modes** - Toggle between approved and declined transactions
- **Synchronous API behavior** - Mimics real terminal behavior (one request at a time)
- **Transaction logging** - SQLite database stores all transactions
- **Web-based configuration UI** - Easy settings management
- **Full API compatibility** - Matches Worldline ECR Terminal API v1 responses

## Quick Start

### Prerequisites

- Python 3.8+
- Administrator privileges (required for port 443)

### Installation

```bash
# Clone the repository
git clone https://github.com/Octolus/Worldline-ECR-Emulator.git
cd Worldline-ECR-Emulator

# Install dependencies
pip install -r requirements.txt

# Run the emulator (requires admin/root for port 443)
python main.py
```

### Access

- **Web UI**: https://localhost
- **API Base**: https://localhost/api/v1

> **Note**: Accept the self-signed certificate warning in your browser.

## API Endpoints

### Terminal API (requires Integration-Key header)

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/api/v1/Payments` | Process a payment |
| `GET` | `/api/v1/Payments/latest` | Get the latest transaction |
| `GET` | `/api/v1/DeviceInformation` | Get terminal information |

### Configuration API (no authentication)

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/settings` | Get current settings |
| `POST` | `/api/settings` | Update settings |
| `GET` | `/api/transactions` | Get transaction history |

## Usage Examples

### Process a Payment

```bash
curl -X POST https://localhost/api/v1/Payments \
  -H "Content-Type: application/json" \
  -H "Integration-Key: YOUR_INTEGRATION_KEY" \
  -d '{
    "amounts": {
      "currencySymbol": "NOK",
      "base": 198.00
    },
    "customData": {
      "OrderId": "123456789"
    }
  }' \
  --insecure
```

### Get Latest Transaction

```bash
curl https://localhost/api/v1/Payments/latest \
  -H "Integration-Key: YOUR_INTEGRATION_KEY" \
  --insecure
```

### Get Device Information

```bash
curl https://localhost/api/v1/DeviceInformation \
  -H "Integration-Key: YOUR_INTEGRATION_KEY" \
  --insecure
```

## Configuration

Settings can be configured via the web UI at https://localhost or by editing `config.json`:

```json
{
  "integration_key": "YOUR_INTEGRATION_KEY",
  "success_mode": true,
  "terminal_id": "YOUR_TERMINAL_ID",
  "payment_delay_seconds": 5,
  "latest_delay_seconds": 0.5
}
```

| Setting | Description | Default |
|---------|-------------|---------|
| `integration_key` | API authentication key | *(must be set)* |
| `success_mode` | `true` = Approved, `false` = Declined | `true` |
| `terminal_id` | Terminal identifier | *(must be set)* |
| `payment_delay_seconds` | Simulated payment processing time | `5` |
| `latest_delay_seconds` | Delay for /latest endpoint | `0.5` |

## API Behavior

### Synchronous Processing

The `/api/v1/*` endpoints emulate real terminal behavior:
- Only one request is processed at a time
- Concurrent requests receive `503 Service Unavailable`
- Payment requests have a configurable delay to simulate processing

### Authentication

All `/api/v1/*` endpoints require the `Integration-Key` header:

```
Integration-Key: YOUR_INTEGRATION_KEY
```

Invalid or missing keys return:
```json
{
  "description": "Integration-Key bad format"
}
```

### Response Format

#### Approved Payment
```json
{
  "transactionOutcome": "Approved",
  "isoResponseCode": "00",
  "spdhResponseCode": "000",
  ...
}
```

#### Declined Payment
```json
{
  "transactionOutcome": "Declined",
  "isoResponseCode": "05",
  "spdhResponseCode": "050",
  ...
}
```

## Project Structure

```
Worldline-ECR-Emulator/
├── main.py              # FastAPI application
├── requirements.txt     # Python dependencies
├── config.json          # Runtime configuration (auto-created)
├── transactions.db      # SQLite database (auto-created)
├── static/
│   └── index.html       # Web UI
└── certs/
    ├── cert.pem         # SSL certificate (auto-generated)
    └── key.pem          # SSL private key (auto-generated)
```

## Development

### Auto-restart on File Changes

```bash
uvicorn main:app --reload --host 0.0.0.0 --port 443 --ssl-keyfile certs/key.pem --ssl-certfile certs/cert.pem
```

### Port Conflicts

The emulator automatically kills any process using port 443 on startup (Windows only).

## License

MIT License

## Disclaimer

This is an emulator for development and testing purposes only. It is not affiliated with or endorsed by Worldline.

