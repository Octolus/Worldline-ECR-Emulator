"""
Worldline ECR Terminal API v1 Emulator
"""
import asyncio
import ipaddress
import json
import random
import string
from contextlib import asynccontextmanager
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Optional

import aiosqlite
from fastapi import FastAPI, Header, Request
from fastapi.responses import FileResponse, JSONResponse

from cryptography import x509
from cryptography.x509.oid import NameOID
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.backends import default_backend

# Paths
BASE_DIR = Path(__file__).parent
CONFIG_PATH = BASE_DIR / "config.json"
DB_PATH = BASE_DIR / "transactions.db"
CERTS_DIR = BASE_DIR / "certs"
STATIC_DIR = BASE_DIR / "static"

# Default configuration
DEFAULT_CONFIG = {
    "integration_key": "",
    "success_mode": True,
    "terminal_id": "",
    "payment_delay_seconds": 5,
    "latest_delay_seconds": 0.5,
    "capture_delay_seconds": 5,
    "allow_reconciliation": True,
    "reconciliation_start_timestamp": "",
    "reconciliation_end_timestamp": ""
}

# Global state for /api/v1/* sync behavior
api_v1_lock = asyncio.Lock()
is_api_v1_busy = False

# Receipt counter (persisted in config)
receipt_counter = 484

# Request log storage (in-memory, max 100 entries)
request_logs = []
MAX_REQUEST_LOGS = 100


def load_config() -> dict:
    """Load configuration from file or return defaults."""
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH, "r") as f:
            config = json.load(f)
            # Merge with defaults for any missing keys
            for key, value in DEFAULT_CONFIG.items():
                if key not in config:
                    config[key] = value
            return config
    return DEFAULT_CONFIG.copy()


def save_config(config: dict):
    """Save configuration to file."""
    with open(CONFIG_PATH, "w") as f:
        json.dump(config, f, indent=2)


def generate_self_signed_cert():
    """Generate self-signed certificate if not exists."""
    CERTS_DIR.mkdir(exist_ok=True)
    cert_path = CERTS_DIR / "cert.pem"
    key_path = CERTS_DIR / "key.pem"
    
    if cert_path.exists() and key_path.exists():
        return str(cert_path), str(key_path)
    
    # Generate private key
    key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
        backend=default_backend()
    )
    
    # Generate certificate
    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.COUNTRY_NAME, "NO"),
        x509.NameAttribute(NameOID.STATE_OR_PROVINCE_NAME, "Demo State"),
        x509.NameAttribute(NameOID.LOCALITY_NAME, "Demo City"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Worldline ECR Emulator"),
        x509.NameAttribute(NameOID.COMMON_NAME, "localhost"),
    ])
    
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(datetime.now(timezone.utc))
        .not_valid_after(datetime.now(timezone.utc) + timedelta(days=365))
        .add_extension(
            x509.SubjectAlternativeName([
                x509.DNSName("localhost"),
                x509.IPAddress(ipaddress.IPv4Address("127.0.0.1")),
            ]),
            critical=False,
        )
        .sign(key, hashes.SHA256(), default_backend())
    )
    
    # Write key
    with open(key_path, "wb") as f:
        f.write(key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption()
        ))
    
    # Write certificate
    with open(cert_path, "wb") as f:
        f.write(cert.public_bytes(serialization.Encoding.PEM))
    
    print(f"Generated self-signed certificate at {cert_path}")
    return str(cert_path), str(key_path)


async def init_db():
    """Initialize SQLite database."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                transaction_id TEXT NOT NULL,
                order_id TEXT,
                amount REAL NOT NULL,
                currency TEXT NOT NULL,
                outcome TEXT NOT NULL,
                request_body TEXT,
                response_body TEXT
            )
        """)
        await db.commit()


def generate_transaction_id() -> str:
    """Generate a unique transaction ID."""
    return "".join(random.choices(string.digits, k=12))


def generate_approval_code() -> str:
    """Generate a 6-digit approval code."""
    return "".join(random.choices(string.digits, k=6))


def generate_rrn() -> str:
    """Generate terminal RRN based on current timestamp."""
    now = datetime.now()
    return now.strftime("%y%m%d%H%M%S")


def get_timestamp() -> str:
    """Get timestamp in format YYMMDDHHMMSS."""
    return datetime.now().strftime("%y%m%d%H%M%S")


def generate_arqc() -> str:
    """Generate random ARQC."""
    return "".join(random.choices("0123456789ABCDEF", k=16))


def generate_payment_account_reference() -> str:
    """Generate Payment Account Reference: V + 28 digits."""
    return "V" + "".join(random.choices(string.digits, k=28))


def generate_masked_pan() -> str:
    """Generate masked PAN: 12 asterisks + 4 random digits."""
    return "************" + "".join(random.choices(string.digits, k=4))


def generate_batch_number() -> str:
    """Generate batch number: 3 digits."""
    return str(random.randint(100, 999))


def generate_psn() -> str:
    """Generate PSN (PAN Sequence Number): 2 digits."""
    return f"{random.randint(0, 99):02d}"


def calculate_reboot_time(uptime_seconds: int) -> str:
    """Calculate reboot time based on uptime."""
    reboot_time = datetime.now() - timedelta(seconds=uptime_seconds)
    return reboot_time.strftime("%H:%M")


def build_success_response(amount: float, custom_data: dict, config: dict, receipt_num: int) -> dict:
    """Build a successful payment response."""
    now = datetime.now()
    transaction_id = generate_transaction_id()
    masked_pan = generate_masked_pan()
    psn = generate_psn()
    batch_number = generate_batch_number()
    uptime_seconds = random.randint(1000, 100000)
    reboot_time = calculate_reboot_time(uptime_seconds)
    
    return {
        "amounts": {
            "base": amount,
            "total": amount,
            "currency": {
                "code": "578",
                "symbol": "NOK",
                "exponent": 2
            }
        },
        "approvalCode": generate_approval_code(),
        "authorizationMethod": {
            "id": "1",
            "description": "Online"
        },
        "authorizationResponder": {
            "id": "3",
            "description": "Authorized by DPC"
        },
        "batchNumber": batch_number,
        "cardProductName": "Visa DEBIT",
        "customData": custom_data,
        "emvData": {
            "aid": "A0000000031010",
            "atc": f"{random.randint(200, 999):05d}",
            "psn": psn,
            "tvr": "0000000000",
            "ac": {
                "arqc": generate_arqc()
            }
        },
        "entryMode": {
            "id": "K",
            "description": "Contactless EMV"
        },
        "financialInstitution": "DUM",
        "internalKernelStatus": "0x203",
        "isoResponseCode": "00",
        "maskedPan": masked_pan,
        "merchant": {
            "acquirerId": "000000",
            "id": "12345678",
            "name": "Demo Merchant",
            "address": "123 Main Street",
            "city": "0000 Demo City",
            "organizationNumber": "123456789",
            "phoneNumber": "0000000"
        },
        "paymentAccountReference": generate_payment_account_reference(),
        "receiptNumber": f"{receipt_num:06d}",
        "receipt": {
            "customer": {
                "shouldPrint": True,
                "escpos": "RGVtbyBNZXJjaGFudC4uLg==",
                "plain": f"\tDemo Merchant\n\t123 Main Street\n\t0000 Demo City\n\tTfn: 0000000\n\tORG.NR: 123456789\n\nTERMINAL:\t\t{config['terminal_id']}\nBUTIK:\t\t000000 12345678\nDATUM:{now.strftime('%Y-%m-%d')}\t\tTID:{now.strftime('%H:%M')}\n\t\n\tKOP\n\tGODKANT\n\n\tEJ KVITTO PA KOP\n\n\nBELOPP\t\tNOK {amount:.2f}\nTOTAL\t\tNOK {amount:.2f}\n\nVerified By Device\nVISA CONTACTLESS\nVisa DEBIT\n{masked_pan}\t\tPSN:{psn}\n\n\tSAM KF1 3 000 DUM {batch_number}\nKVITTO:{receipt_num:06d}\t\tREF:{transaction_id}\n\n\tSPARA KVITTOT, KUNDENS KOPIA\n\n"
            },
            "merchant": {
                "shouldPrint": False,
                "escpos": "RGVtbyBNZXJjaGFudC4uLg==",
                "plain": f"\tDemo Merchant\n\t123 Main Street\n\t0000 Demo City\n\tTfn: 0000000\n\tORG.NR: 123456789\n\nTERMINAL:\t\t{config['terminal_id']}\nBUTIK:\t\t000000 12345678\nDATUM:{now.strftime('%Y-%m-%d')}\t\tTID:{now.strftime('%H:%M')}\n\t\n\tKOP\n\tGODKANT\n\n\tEJ KVITTO PA KOP\n\n\nBELOPP\t\tNOK {amount:.2f}\nTOTAL\t\tNOK {amount:.2f}\n\nVerified By Device\nVISA CONTACTLESS\nVisa DEBIT\n{masked_pan}\t\tPSN:{psn}\n\n\tSAM KF1 3 000 DUM {batch_number}\nKVITTO:{receipt_num:06d}\t\tREF:{transaction_id}\n\n\tSPARA KVITTOT, BUTIKENS KOPIA\n\n"
            }
        },
        "spdhResponseCode": "000",
        "terminal": {
            "id": config["terminal_id"],
            "dateTime": now.strftime("%Y-%m-%dT%H:%M"),
            "uptimeSeconds": uptime_seconds,
            "software": {
                "current": "WL Samport POS 1.0.24+7188.1.0.0"
            },
            "rebootTime": reboot_time
        },
        "terminalResponse": {
            "id": 0,
            "description": "Successful"
        },
        "terminalRrn": generate_rrn(),
        "timestamp": get_timestamp(),
        "transactionId": transaction_id,
        "transactionOutcome": "Approved",
        "transactionType": "Payment",
        "verificationMethod": {
            "id": "F",
            "description": "Consumer device"
        }
    }


def build_decline_response(amount: float, custom_data: dict, config: dict, receipt_num: int) -> dict:
    """Build a declined payment response."""
    now = datetime.now()
    transaction_id = generate_transaction_id()
    masked_pan = generate_masked_pan()
    psn = generate_psn()
    batch_number = generate_batch_number()
    uptime_seconds = random.randint(1000, 100000)
    reboot_time = calculate_reboot_time(uptime_seconds)
    
    return {
        "amounts": {
            "base": amount,
            "total": amount,
            "currency": {
                "code": "578",
                "symbol": "NOK",
                "exponent": 2
            }
        },
        "approvalCode": generate_approval_code(),
        "authorizationMethod": {
            "id": "1",
            "description": "Online"
        },
        "authorizationResponder": {
            "id": "3",
            "description": "Authorized by DPC"
        },
        "batchNumber": batch_number,
        "cardProductName": "Visa DEBIT",
        "customData": custom_data,
        "emvData": {
            "aid": "A0000000031010",
            "atc": f"{random.randint(200, 999):05d}",
            "psn": psn,
            "tvr": "0000000000",
            "ac": {
                "arqc": generate_arqc()
            }
        },
        "entryMode": {
            "id": "K",
            "description": "Contactless EMV"
        },
        "financialInstitution": "DUM",
        "internalKernelStatus": "0x728",
        "isoResponseCode": "05",
        "maskedPan": masked_pan,
        "merchant": {
            "acquirerId": "000000",
            "id": "12345678",
            "name": "Demo Merchant",
            "address": "123 Main Street",
            "city": "0000 Demo City",
            "organizationNumber": "123456789",
            "phoneNumber": "0000000"
        },
        "paymentAccountReference": generate_payment_account_reference(),
        "receiptNumber": f"{receipt_num:06d}",
        "receipt": {
            "customer": {
                "shouldPrint": True,
                "escpos": "RGVtbyBNZXJjaGFudC4uLg==",
                "plain": f"\tDemo Merchant\n\t123 Main Street\n\t0000 Demo City\n\tTfn: 0000000\n\tORG.NR: 123456789\n\nTERMINAL:\t\t{config['terminal_id']}\nBUTIK:\t\t000000 12345678\nDATUM:{now.strftime('%Y-%m-%d')}\t\tTID:{now.strftime('%H:%M')}\n\t\n\tKOP\n\n\tMEDGES EJ\n\tKontakta din kortutgivare\n\n\nBELOPP\t\tNOK {amount:.2f}\nTOTAL\t\tNOK {amount:.2f}\n\nVerified By Device\nVISA CONTACTLESS\nVisa DEBIT\n{masked_pan}\t\tPSN:{psn}\n\n\tSAM KF1 3 050 DUM {batch_number}\nKVITTO:{receipt_num:06d}\t\tREF:{transaction_id}\n\nSTATUS:0728\n\n\tSPARA KVITTOT, KUNDENS KOPIA\n\n"
            },
            "merchant": {
                "shouldPrint": False,
                "escpos": "RGVtbyBNZXJjaGFudC4uLg==",
                "plain": f"\tDemo Merchant\n\t123 Main Street\n\t0000 Demo City\n\tTfn: 0000000\n\tORG.NR: 123456789\n\nTERMINAL:\t\t{config['terminal_id']}\nBUTIK:\t\t000000 12345678\nDATUM:{now.strftime('%Y-%m-%d')}\t\tTID:{now.strftime('%H:%M')}\n\t\n\tKOP\n\n\tMEDGES EJ\n\tKontakta din kortutgivare\n\n\nBELOPP\t\tNOK {amount:.2f}\nTOTAL\t\tNOK {amount:.2f}\n\nVerified By Device\nVISA CONTACTLESS\nVisa DEBIT\n{masked_pan}\t\tPSN:{psn}\n\n\tSAM KF1 3 050 DUM {batch_number}\nKVITTO:{receipt_num:06d}\t\tREF:{transaction_id}\n\nSTATUS:0728\n\n\tSPARA KVITTOT, BUTIKENS KOPIA\n\n"
            }
        },
        "spdhResponseCode": "050",
        "terminal": {
            "id": config["terminal_id"],
            "dateTime": now.strftime("%Y-%m-%dT%H:%M"),
            "uptimeSeconds": uptime_seconds,
            "software": {
                "current": "WL Samport POS 1.0.24+7188.1.0.0"
            },
            "rebootTime": reboot_time
        },
        "terminalResponse": {
            "id": 0,
            "description": "Successful"
        },
        "terminalRrn": generate_rrn(),
        "timestamp": get_timestamp(),
        "transactionId": transaction_id,
        "transactionOutcome": "Declined",
        "transactionType": "Payment",
        "verificationMethod": {
            "id": "F",
            "description": "Consumer device"
        }
    }


def validate_integration_key(integration_key: Optional[str], config: dict) -> bool:
    """Validate the integration key."""
    if not integration_key:
        return False
    return integration_key == config["integration_key"]


async def get_transaction_totals() -> dict:
    """Get totals from transactions for reconciliation."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        
        # Get approved payments
        cursor = await db.execute(
            "SELECT COUNT(*) as count, COALESCE(SUM(amount), 0) as total FROM transactions WHERE outcome = 'Approved'"
        )
        approved = await cursor.fetchone()
        
        # Get declined payments (counted as 0 in totals)
        cursor = await db.execute(
            "SELECT COUNT(*) as count FROM transactions WHERE outcome = 'Declined'"
        )
        declined = await cursor.fetchone()
        
        # Get earliest and latest timestamps
        cursor = await db.execute(
            "SELECT MIN(timestamp) as first_ts, MAX(timestamp) as last_ts FROM transactions"
        )
        timestamps = await cursor.fetchone()
        
        return {
            "approved_count": approved["count"] if approved else 0,
            "approved_total": float(approved["total"]) if approved and approved["total"] else 0.0,
            "declined_count": declined["count"] if declined else 0,
            "first_timestamp": timestamps["first_ts"] if timestamps and timestamps["first_ts"] else None,
            "last_timestamp": timestamps["last_ts"] if timestamps and timestamps["last_ts"] else None
        }


def build_capture_response(config: dict, receipt_num: int, totals: dict) -> dict:
    """Build a capture/reconciliation response."""
    now = datetime.now()
    batch_number = generate_batch_number()
    uptime_seconds = random.randint(10, 100)
    reboot_time = calculate_reboot_time(uptime_seconds)
    
    # Use configured timestamps or generate from transactions/current time
    if config.get("reconciliation_start_timestamp"):
        start_ts = config["reconciliation_start_timestamp"]
    elif totals["first_timestamp"]:
        # Convert ISO timestamp to YYMMDDHHMMSS format
        try:
            dt_obj = datetime.fromisoformat(totals["first_timestamp"])
            start_ts = dt_obj.strftime("%y%m%d%H%M%S")
        except:
            start_ts = (now - timedelta(hours=12)).strftime("%y%m%d%H%M%S")
    else:
        start_ts = (now - timedelta(hours=12)).strftime("%y%m%d%H%M%S")
    
    if config.get("reconciliation_end_timestamp"):
        end_ts = config["reconciliation_end_timestamp"]
    else:
        end_ts = now.strftime("%y%m%d%H%M%S")
    
    num_payments = totals["approved_count"]
    total_amount = totals["approved_total"]
    
    return {
        "batchNumber": batch_number,
        "batchTimestamp": {
            "start": start_ts,
            "end": end_ts
        },
        "cardTotals": [
            {
                "cardProduct": "Visa",
                "payments": {
                    "numberOfPayments": num_payments,
                    "amounts": {
                        "currency": {
                            "code": "578",
                            "symbol": "NOK",
                            "exponent": 2
                        },
                        "base": total_amount,
                        "surcharge": 0.00,
                        "tip": 0.00,
                        "vat": 0.00,
                        "total": total_amount
                    }
                },
                "refunds": {
                    "numberOfRefunds": 0,
                    "amounts": {
                        "currency": {
                            "code": "578",
                            "symbol": "NOK",
                            "exponent": 2
                        },
                        "total": 0.00
                    }
                }
            }
        ],
        "internalKernelStatus": "0x0",
        "isoResponseCode": "PO",
        "merchant": {
            "acquirerId": "000000",
            "id": "12345678",
            "name": "Demo Merchant",
            "address": "123 Main Street",
            "city": "0000 Demo City",
            "organizationNumber": "123456789",
            "phoneNumber": "0000000"
        },
        "receiptNumber": f"{receipt_num:06d}",
        "receipt": {
            "merchant": {
                "shouldPrint": True,
                "escpos": "GyEbUBtBRGVtbyBNZXJjaGFudC4uLg==",
                "plain": f"\tDemo Merchant\n\t123 Main Street\n\t0000 Demo City\n\tTfn: 0000000\n\tORG.NR: 123456789\n\n\tDAGSAVSLUT\n\nSAM \nFRAN:\t\t{start_ts[:4]}-{start_ts[4:6]}-{start_ts[6:8]} {start_ts[8:10]}:{start_ts[10:12]}\nTILL:\t\t{end_ts[:4]}-{end_ts[4:6]}-{end_ts[6:8]} {end_ts[8:10]}:{end_ts[10:12]}\nOMGANG:\t\t{batch_number}\nTERMINAL:\t\t{config['terminal_id']}\nBUTIK:\t\t000000 12345678\n\n\tSAMMANSTALLNING NETTOTOTALER\nVisa\nKOP\t{num_payments}\t\tNOK {total_amount:.2f}\nSUMMA\t{num_payments}\t\tNOK {total_amount:.2f}\n\tTOTAL\nKOP\t{num_payments}\t\tNOK {total_amount:.2f}\nSUMMA\t{num_payments}\t\tNOK {total_amount:.2f}\n\n\tSLUT\n\n"
            }
        },
        "spdhResponseCode": "000",
        "targetSoftwareVersion": "bambora_pos-1.0.26.7192",
        "terminal": {
            "id": config["terminal_id"],
            "dateTime": now.strftime("%Y-%m-%dT%H:%M"),
            "uptimeSeconds": uptime_seconds,
            "software": {
                "current": "WL Samport POS 1.0.24+7188.1.0.0"
            },
            "rebootTime": reboot_time
        },
        "terminalResponse": {
            "id": 0,
            "description": "Successful"
        },
        "timestamp": end_ts,
        "transactionOutcome": "Approved",
        "transactionType": "Capture"
    }


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan context manager for startup/shutdown."""
    # Startup
    await init_db()
    STATIC_DIR.mkdir(exist_ok=True)
    
    # Initialize config if not exists
    if not CONFIG_PATH.exists():
        save_config(DEFAULT_CONFIG)
    
    yield
    # Shutdown (nothing needed)


# Create FastAPI app with lifespan
app = FastAPI(title="Worldline ECR Terminal Emulator", lifespan=lifespan)


# Middleware to log all requests
@app.middleware("http")
async def log_requests(request: Request, call_next):
    """Log all incoming requests with full details."""
    global request_logs
    
    # Only log /api/v1/* requests (skip admin panel and frontend)
    path = request.url.path
    if not path.startswith("/api/v1/"):
        return await call_next(request)
    
    # Capture request details
    timestamp = datetime.now(timezone.utc).isoformat()
    method = request.method
    url = str(request.url)
    
    # Get headers (convert to dict, mask sensitive data display)
    headers = dict(request.headers)
    
    # Get query params
    query_params = dict(request.query_params)
    
    # Get body
    body = None
    body_bytes = await request.body()
    if body_bytes:
        try:
            body = json.loads(body_bytes.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            body = body_bytes.decode("utf-8", errors="replace")
    
    # Get client info
    client_host = request.client.host if request.client else "unknown"
    client_port = request.client.port if request.client else 0
    
    # Process request and capture response
    response = await call_next(request)
    
    # Create log entry
    log_entry = {
        "id": len(request_logs) + 1,
        "timestamp": timestamp,
        "method": method,
        "path": path,
        "url": url,
        "client": f"{client_host}:{client_port}",
        "headers": headers,
        "query_params": query_params if query_params else None,
        "body": body,
        "response_status": response.status_code
    }
    
    # Add to logs (keep only last MAX_REQUEST_LOGS entries)
    request_logs.insert(0, log_entry)
    if len(request_logs) > MAX_REQUEST_LOGS:
        request_logs = request_logs[:MAX_REQUEST_LOGS]
    
    return response


# Serve frontend
@app.get("/")
async def serve_frontend():
    """Serve the frontend HTML."""
    return FileResponse(STATIC_DIR / "index.html")


# Settings API (for frontend, no integration key required)
@app.get("/api/settings")
async def get_settings():
    """Get current settings."""
    config = load_config()
    return config


@app.post("/api/settings")
async def update_settings(request: Request):
    """Update settings."""
    data = await request.json()
    config = load_config()
    
    # Update only provided fields
    for key in ["integration_key", "success_mode", "terminal_id", "payment_delay_seconds", "latest_delay_seconds", "capture_delay_seconds", "allow_reconciliation", "reconciliation_start_timestamp", "reconciliation_end_timestamp"]:
        if key in data:
            config[key] = data[key]
    
    save_config(config)
    return {"status": "ok", "config": config}


# Transaction history API (for frontend)
@app.get("/api/transactions")
async def get_transactions():
    """Get transaction history."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT * FROM transactions ORDER BY id DESC LIMIT 100"
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]


@app.get("/api/request-logs")
async def get_request_logs():
    """Get request log history."""
    return request_logs


@app.delete("/api/request-logs")
async def clear_request_logs():
    """Clear all request logs."""
    global request_logs
    request_logs = []
    return {"status": "ok", "message": "Request logs cleared"}


# Worldline API v1 endpoints (sync - only one at a time, returns 503 if busy)

@app.post("/api/v1/Payments")
async def create_payment(
    request: Request,
    integration_key: Optional[str] = Header(None, alias="Integration-Key")
):
    """Process a payment request."""
    global is_api_v1_busy, receipt_counter
    
    config = load_config()
    
    # Validate integration key
    if not validate_integration_key(integration_key, config):
        return JSONResponse(
            status_code=400,
            content={"description": "Integration-Key bad format"}
        )
    
    # Check if any /api/v1 endpoint is busy
    if is_api_v1_busy:
        return JSONResponse(
            status_code=503,
            content={"description": "Terminal is busy processing another request"}
        )
    
    # Acquire lock for all /api/v1 endpoints
    async with api_v1_lock:
        is_api_v1_busy = True
        try:
            # Parse request body
            body = await request.json()
            
            # Extract amount
            amount = body.get("amounts", {}).get("base", 0)
            custom_data = body.get("customData", {})
            
            # Increment receipt counter
            receipt_counter += 1
            
            # Simulate processing delay
            await asyncio.sleep(config["payment_delay_seconds"])
            
            # Build response based on mode
            if config["success_mode"]:
                response = build_success_response(amount, custom_data, config, receipt_counter)
            else:
                response = build_decline_response(amount, custom_data, config, receipt_counter)
            
            # Store transaction
            async with aiosqlite.connect(DB_PATH) as db:
                await db.execute(
                    """
                    INSERT INTO transactions 
                    (timestamp, transaction_id, order_id, amount, currency, outcome, request_body, response_body)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        datetime.now().isoformat(),
                        response["transactionId"],
                        custom_data.get("OrderId", ""),
                        amount,
                        "NOK",
                        response["transactionOutcome"],
                        json.dumps(body),
                        json.dumps(response)
                    )
                )
                await db.commit()
            
            return response
            
        finally:
            is_api_v1_busy = False


@app.get("/api/v1/Payments/latest")
async def get_latest_payment(
    integration_key: Optional[str] = Header(None, alias="Integration-Key")
):
    """Get the latest payment transaction."""
    global is_api_v1_busy
    
    config = load_config()
    
    # Validate integration key
    if not validate_integration_key(integration_key, config):
        return JSONResponse(
            status_code=400,
            content={"description": "Integration-Key bad format"}
        )
    
    # Check if any /api/v1 endpoint is busy
    if is_api_v1_busy:
        return JSONResponse(
            status_code=503,
            content={"description": "Terminal is busy processing another request"}
        )
    
    # Acquire lock for all /api/v1 endpoints
    async with api_v1_lock:
        is_api_v1_busy = True
        try:
            # Add delay
            await asyncio.sleep(config["latest_delay_seconds"])
            
            # Get latest transaction
            async with aiosqlite.connect(DB_PATH) as db:
                db.row_factory = aiosqlite.Row
                cursor = await db.execute(
                    "SELECT response_body FROM transactions ORDER BY id DESC LIMIT 1"
                )
                row = await cursor.fetchone()
                
                if row:
                    return json.loads(row["response_body"])
                else:
                    return JSONResponse(
                        status_code=404,
                        content={"description": "No transactions found"}
                    )
        finally:
            is_api_v1_busy = False


@app.get("/api/v1/DeviceInformation")
async def get_device_information(
    integration_key: Optional[str] = Header(None, alias="Integration-Key")
):
    """Get device/terminal information."""
    global is_api_v1_busy
    
    config = load_config()
    
    # Validate integration key
    if not validate_integration_key(integration_key, config):
        return JSONResponse(
            status_code=400,
            content={"description": "Integration-Key bad format"}
        )
    
    # Check if any /api/v1 endpoint is busy
    if is_api_v1_busy:
        return JSONResponse(
            status_code=503,
            content={"description": "Terminal is busy processing another request"}
        )
    
    # Acquire lock for all /api/v1 endpoints
    async with api_v1_lock:
        is_api_v1_busy = True
        try:
            now = datetime.now()
            uptime_seconds = random.randint(1000, 100000)
            reboot_time = calculate_reboot_time(uptime_seconds)
            
            return {
                "merchant": {
                    "id": "12345678",
                    "name": "Demo Merchant",
                    "address": "123 Main Street",
                    "city": "0000 Demo City",
                    "organizationNumber": "123456789",
                    "phoneNumber": "0000000"
                },
                "terminal": {
                    "id": config["terminal_id"],
                    "dateTime": now.strftime("%Y-%m-%dT%H:%M"),
                    "uptimeSeconds": uptime_seconds,
                    "software": {
                        "current": "WL Samport POS 1.0.24+7188.1.0.0"
                    },
                    "rebootTime": reboot_time
                },
                "enabledFeatures": {
                    "apm": False,
                    "cashier": False,
                    "dcc": True,
                    "tip": False,
                    "multiUser": False
                },
                "batchNumber": generate_batch_number(),
                "ongoingOperation": {
                    "operationId": "",
                    "type": "None"
                }
            }
        finally:
            is_api_v1_busy = False


@app.post("/api/v1/Captures")
async def create_capture(
    integration_key: Optional[str] = Header(None, alias="Integration-Key")
):
    """Process a capture/reconciliation request."""
    global is_api_v1_busy, receipt_counter
    
    config = load_config()
    
    # Validate integration key
    if not validate_integration_key(integration_key, config):
        return JSONResponse(
            status_code=400,
            content={"description": "Integration-Key bad format"}
        )

    # Check if reconciliation is allowed
    if not config.get("allow_reconciliation", True):
        return JSONResponse(
            status_code=503,
            content={"description": "Reconciliation is not allowed"}
        )

    # Check if any /api/v1 endpoint is busy
    if is_api_v1_busy:
        return JSONResponse(
            status_code=503,
            content={"description": "Terminal is busy processing another request"}
        )

    # Acquire lock for all /api/v1 endpoints
    async with api_v1_lock:
        is_api_v1_busy = True
        try:
            # Increment receipt counter
            receipt_counter += 1

            # Simulate processing delay
            await asyncio.sleep(config.get("capture_delay_seconds", 5))

            # Get transaction totals
            totals = await get_transaction_totals()

            # Build response
            response = build_capture_response(config, receipt_counter, totals)

            return response
            
        finally:
            is_api_v1_busy = False


def kill_port_443():
    """Kill any process using port 443 on Windows."""
    import subprocess
    import sys
    
    if sys.platform != "win32":
        return
    
    try:
        # Find PID using port 443
        result = subprocess.run(
            ["netstat", "-ano", "-p", "TCP"],
            capture_output=True,
            text=True
        )
        
        for line in result.stdout.splitlines():
            if ":443 " in line and "LISTENING" in line:
                parts = line.split()
                pid = parts[-1]
                if pid.isdigit() and pid != "0":
                    print(f"Killing process {pid} using port 443...")
                    subprocess.run(
                        ["taskkill", "/F", "/PID", pid],
                        capture_output=True
                    )
    except Exception as e:
        print(f"Warning: Could not check/kill port 443: {e}")


if __name__ == "__main__":
    import signal
    import uvicorn
    
    # Handle Ctrl+C gracefully
    def signal_handler(sig, frame):
        print("\nShutting down...")
        raise SystemExit(0)
    
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    # Kill any process using port 443
    kill_port_443()
    
    # Generate certificates
    cert_path, key_path = generate_self_signed_cert()
    
    # Run server
    config = uvicorn.Config(
        app,
        host="0.0.0.0",
        port=443,
        ssl_certfile=cert_path,
        ssl_keyfile=key_path,
        timeout_graceful_shutdown=1
    )
    server = uvicorn.Server(config)
    server.run()

