"""Retry-aware synchronous API client for use from desktop workers."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

import httpx


class DesktopApiError(RuntimeError):
    title = "Request failed"


class OfflineError(DesktopApiError):
    title = "Cannot reach AMAVA"


class RequestTimeoutError(DesktopApiError):
    title = "Request timed out"


class AuthenticationError(DesktopApiError):
    title = "Sign in required"


class RequestCancelled(DesktopApiError):
    title = "Request cancelled"


class ResponseError(DesktopApiError):
    def __init__(self, message: str, *, status_code: int, payload: Any = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload


@dataclass(slots=True)
class ApiConfig:
    base_url: str
    timeout_seconds: float = 30.0
    retries: int = 2


class ApiClient:
    """HTTP client with bounded retries and human-readable failures."""

    RETRYABLE_STATUS = {429, 502, 503, 504}

    def __init__(
        self,
        config: ApiConfig,
        *,
        api_key: str = "",
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.config = config
        self.api_key = api_key
        self._transport = transport
        self._sleep = sleep

    def configure(self, config: ApiConfig) -> None:
        self.config = config

    def request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        params: dict[str, Any] | None = None,
        retry: bool | None = None,
        cancel_event: threading.Event | None = None,
        timeout: float | None = None,
    ) -> Any:
        method = method.upper()
        # GET is safe to replay. Mutating calls opt in where the endpoint is
        # idempotent; scraping deliberately does not retry automatically.
        retry = method == "GET" if retry is None else retry
        attempts = self.config.retries + 1 if retry else 1
        url = f"{self.config.base_url.rstrip('/')}/{path.lstrip('/')}"
        headers = {"Accept": "application/json"}
        if self.api_key:
            headers["X-API-Key"] = self.api_key

        last_error: Exception | None = None
        for attempt in range(attempts):
            if cancel_event and cancel_event.is_set():
                raise RequestCancelled("The operation was cancelled.")
            try:
                with httpx.Client(
                    timeout=timeout or self.config.timeout_seconds,
                    transport=self._transport,
                ) as client:
                    response = client.request(
                        method, url, json=json, params=params, headers=headers
                    )
            except httpx.TimeoutException as exc:
                last_error = RequestTimeoutError(
                    "The server did not respond in time. Check your connection and try again."
                )
                if attempt + 1 >= attempts:
                    raise last_error from exc
            except (httpx.ConnectError, httpx.NetworkError) as exc:
                last_error = OfflineError(
                    "The AMAVA backend is offline or the internet connection is unavailable."
                )
                if attempt + 1 >= attempts:
                    raise last_error from exc
            else:
                payload = self._decode(response)
                if response.status_code == 401:
                    raise AuthenticationError(
                        self._message(payload, "Your session is invalid. Please sign in again.")
                    )
                if 200 <= response.status_code < 300:
                    return payload
                error = ResponseError(
                    self._message(payload, response.reason_phrase or "Request failed"),
                    status_code=response.status_code,
                    payload=payload,
                )
                if not retry or response.status_code not in self.RETRYABLE_STATUS:
                    raise error
                last_error = error
                if attempt + 1 >= attempts:
                    raise error

            delay = min(0.5 * (2**attempt), 4.0)
            if cancel_event and cancel_event.wait(delay):
                raise RequestCancelled("The operation was cancelled.")
            if not cancel_event:
                self._sleep(delay)

        raise last_error or DesktopApiError("Request failed.")

    def health(self, **kwargs: Any) -> Any:
        return self.request("GET", "/health", **kwargs)

    @staticmethod
    def _decode(response: httpx.Response) -> Any:
        if not response.content:
            return {}
        try:
            return response.json()
        except ValueError:
            return {"message": response.text[:1000]}

    @staticmethod
    def _message(payload: Any, fallback: str) -> str:
        if isinstance(payload, dict):
            value = payload.get("message") or payload.get("error") or payload.get("detail")
            if isinstance(value, str) and value.strip():
                return value.strip()
        return fallback
