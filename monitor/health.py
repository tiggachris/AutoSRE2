"""Health checkers for AutoSRE application and database services."""
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Optional
import psycopg2
import requests
from monitor.config import MonitorConfig


@dataclass
class ServiceStatus:
    """Status result of a service health check."""
    name: str
    healthy: bool
    status: str  # "healthy" or "unhealthy"
    latency_ms: Optional[float] = None
    error: Optional[str] = None
    details: Dict[str, Any] = field(default_factory=dict)


class ServiceHealthChecker:
    """Performs active HTTP and database health probes."""

    def __init__(self, config: Optional[MonitorConfig] = None):
        self.config = config or MonitorConfig()

    def check_flask_app(
        self,
        url: Optional[str] = None,
        timeout: Optional[float] = None,
    ) -> ServiceStatus:
        """Probe Flask application endpoint (default: /health)."""
        target_url = url or self.config.flask_url
        req_timeout = timeout or self.config.flask_timeout

        start = time.perf_counter()
        try:
            resp = requests.get(target_url, timeout=req_timeout)
            latency = round((time.perf_counter() - start) * 1000.0, 2)

            is_ok = resp.status_code == 200
            details = {"status_code": resp.status_code}
            error_msg = None

            try:
                data = resp.json()
                details["payload"] = data
                # If JSON response has status != healthy or reports degraded
                if data.get("status") and data.get("status") != "healthy":
                    is_ok = False
                    error_msg = f"App returned status '{data.get('status')}'"
            except Exception:
                details["text"] = resp.text[:100]

            if not is_ok and not error_msg:
                error_msg = f"HTTP {resp.status_code}"

            return ServiceStatus(
                name="flask_app",
                healthy=is_ok,
                status="healthy" if is_ok else "unhealthy",
                latency_ms=latency,
                error=error_msg,
                details=details,
            )
        except requests.exceptions.ConnectionError as e:
            return ServiceStatus(
                name="flask_app",
                healthy=False,
                status="unhealthy",
                error=f"Connection refused: {e.__class__.__name__}",
                details={"url": target_url},
            )
        except requests.exceptions.Timeout:
            return ServiceStatus(
                name="flask_app",
                healthy=False,
                status="unhealthy",
                error=f"Request timed out after {req_timeout}s",
                details={"url": target_url},
            )
        except Exception as e:
            return ServiceStatus(
                name="flask_app",
                healthy=False,
                status="unhealthy",
                error=str(e),
                details={"url": target_url},
            )

    def check_postgres(
        self,
        host: Optional[str] = None,
        port: Optional[int] = None,
        dbname: Optional[str] = None,
        user: Optional[str] = None,
        password: Optional[str] = None,
        timeout: Optional[float] = None,
    ) -> ServiceStatus:
        """Probe PostgreSQL database connectivity directly."""
        db_host = host or self.config.db_host
        db_port = port or self.config.db_port
        db_name = dbname or self.config.db_name
        db_user = user or self.config.db_user
        db_password = password or self.config.db_password
        connect_timeout = int(timeout or self.config.db_timeout)

        start = time.perf_counter()
        conn = None
        try:
            conn = psycopg2.connect(
                host=db_host,
                port=db_port,
                dbname=db_name,
                user=db_user,
                password=db_password,
                connect_timeout=connect_timeout,
            )
            with conn.cursor() as cur:
                cur.execute("SELECT 1;")
                cur.fetchone()

            latency = round((time.perf_counter() - start) * 1000.0, 2)
            return ServiceStatus(
                name="postgresql",
                healthy=True,
                status="healthy",
                latency_ms=latency,
                details={"host": db_host, "port": db_port, "database": db_name},
            )
        except psycopg2.OperationalError as e:
            return ServiceStatus(
                name="postgresql",
                healthy=False,
                status="unhealthy",
                error=f"Database connection failed: {str(e).strip()}",
                details={"host": db_host, "port": db_port, "database": db_name},
            )
        except Exception as e:
            return ServiceStatus(
                name="postgresql",
                healthy=False,
                status="unhealthy",
                error=f"Database error: {str(e).strip()}",
                details={"host": db_host, "port": db_port, "database": db_name},
            )
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    def check_all(self) -> Dict[str, ServiceStatus]:
        """Run all configured service checks."""
        return {
            "flask_app": self.check_flask_app(),
            "postgresql": self.check_postgres(),
        }
