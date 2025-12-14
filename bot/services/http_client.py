"""Robust HTTP client with retry mechanism and SSL handling."""
import ssl
import asyncio
from typing import Optional, Dict, Any
from contextlib import asynccontextmanager

import aiohttp
from aiohttp import TCPConnector, ClientTimeout, ClientSession
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
    before_sleep_log,
)
from loguru import logger

from bot.config import settings


class NetworkError(Exception):
    """Custom exception for network-related errors."""
    pass


class APIError(Exception):
    """Custom exception for API errors with status code."""
    def __init__(self, status: int, message: str, retryable: bool = False):
        self.status = status
        self.message = message
        self.retryable = retryable
        super().__init__(f"API Error ({status}): {message}")


def create_ssl_context() -> ssl.SSLContext:
    """Create SSL context with fallback for problematic environments."""
    try:
        # Try standard SSL context first
        ctx = ssl.create_default_context()
        return ctx
    except Exception as e:
        logger.warning(f"Failed to create default SSL context: {e}")
        # Fallback: disable SSL verification (for local dev/problematic networks)
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        logger.warning("SSL verification disabled - use only in trusted environments")
        return ctx


def get_connector(ssl_context: Optional[ssl.SSLContext] = None) -> TCPConnector:
    """Create TCP connector with proper settings."""
    return TCPConnector(
        ssl=ssl_context or create_ssl_context(),
        limit=100,  # Connection pool limit
        limit_per_host=30,
        ttl_dns_cache=300,  # DNS cache TTL
        force_close=False,
        enable_cleanup_closed=True,
    )


class RobustHTTPClient:
    """
    Robust HTTP client with:
    - Automatic retries with exponential backoff
    - SSL error handling
    - Connection pooling
    - Timeout management
    """

    _instance: Optional['RobustHTTPClient'] = None
    _session: Optional[ClientSession] = None
    _lock = asyncio.Lock()

    def __init__(self):
        # Default timeout for regular requests
        self.timeout = ClientTimeout(
            total=settings.REQUEST_TIMEOUT,
            connect=30,
            sock_read=60,
        )
        # Fast timeout for streaming (fail-fast strategy)
        # 5 seconds to first byte, then 120 seconds for full response
        self.fast_timeout = ClientTimeout(
            total=120,
            connect=5,
            sock_connect=5,
            sock_read=5,  # Fast TTFB - if no data in 5s, fail immediately
        )
        self._ssl_context: Optional[ssl.SSLContext] = None
        self._ssl_disabled = False

    @classmethod
    async def get_instance(cls) -> 'RobustHTTPClient':
        """Get singleton instance."""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    async def _get_session(self) -> ClientSession:
        """Get or create aiohttp session with proper SSL handling."""
        async with self._lock:
            if self._session is None or self._session.closed:
                connector = get_connector(self._ssl_context)
                self._session = ClientSession(
                    connector=connector,
                    timeout=self.timeout,
                )
            return self._session

    async def _handle_ssl_error(self) -> None:
        """Handle SSL errors by disabling verification."""
        if not self._ssl_disabled:
            logger.warning("SSL error detected, retrying with verification disabled")
            self._ssl_disabled = True
            # Create context with disabled verification
            self._ssl_context = ssl.create_default_context()
            self._ssl_context.check_hostname = False
            self._ssl_context.verify_mode = ssl.CERT_NONE
            # Close old session to recreate with new SSL context
            if self._session and not self._session.closed:
                await self._session.close()
                self._session = None

    @retry(
        stop=stop_after_attempt(5),
        wait=wait_exponential(multiplier=1, min=1, max=30),
        retry=retry_if_exception_type((
            aiohttp.ClientConnectorError,
            aiohttp.ServerDisconnectedError,
            aiohttp.ServerTimeoutError,
            asyncio.TimeoutError,
            NetworkError,
        )),
        before_sleep=before_sleep_log(logger, "WARNING"),
        reraise=True,
    )
    async def request(
        self,
        method: str,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        json: Optional[Dict[str, Any]] = None,
        **kwargs
    ) -> aiohttp.ClientResponse:
        """
        Make HTTP request with automatic retries.

        Retries on:
        - Connection errors
        - Server disconnects
        - Timeouts
        - SSL errors (with fallback)
        """
        try:
            session = await self._get_session()
            response = await session.request(
                method,
                url,
                headers=headers,
                json=json,
                **kwargs
            )
            return response

        except aiohttp.ClientConnectorSSLError as e:
            logger.error(f"SSL error connecting to {url}: {e}")
            await self._handle_ssl_error()
            raise NetworkError(f"SSL connection error: {e}")

        except aiohttp.ClientConnectorError as e:
            logger.error(f"Connection error to {url}: {e}")
            raise NetworkError(f"Connection error: {e}")

        except asyncio.TimeoutError:
            logger.error(f"Timeout connecting to {url}")
            raise NetworkError("Connection timeout")

    async def post(
        self,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        json: Optional[Dict[str, Any]] = None,
        **kwargs
    ) -> aiohttp.ClientResponse:
        """POST request with retries."""
        return await self.request("POST", url, headers=headers, json=json, **kwargs)

    async def get(
        self,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        **kwargs
    ) -> aiohttp.ClientResponse:
        """GET request with retries."""
        return await self.request("GET", url, headers=headers, **kwargs)

    @asynccontextmanager
    async def stream_request(
        self,
        method: str,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        json: Optional[Dict[str, Any]] = None,
        fast_fail: bool = True,
        **kwargs
    ):
        """
        Context manager for streaming requests with fast-fail strategy.
        
        Args:
            fast_fail: If True, use aggressive 5-second TTFB timeout.
                       If model doesn't respond in 5s, triggers immediate fallback.
        """
        response = None
        try:
            session = await self._get_session()
            # Use fast timeout for streaming to trigger quick fallback
            timeout = self.fast_timeout if fast_fail else self.timeout
            response = await session.request(
                method, url, headers=headers, json=json, timeout=timeout, **kwargs
            )
            yield response
        except aiohttp.ClientConnectorError as e:
            raise NetworkError(f"Connection error: {e}")
        except asyncio.TimeoutError:
            raise NetworkError("Model response timeout (5s) - switching to fallback")
        finally:
            if response and not response.closed:
                response.close()

    async def close(self) -> None:
        """Close the HTTP session."""
        if self._session and not self._session.closed:
            await self._session.close()
            self._session = None
            logger.info("HTTP client session closed")


# Global instance getter
async def get_http_client() -> RobustHTTPClient:
    """Get the global HTTP client instance."""
    return await RobustHTTPClient.get_instance()
